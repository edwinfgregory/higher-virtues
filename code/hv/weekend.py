"""The weekend run: every model, every probe, in priority tiers, resumable, limit-aware.

  python -m hv.weekend plan   configs/weekend.yaml     # sizes per tier, no calls
  python -m hv.weekend run    configs/weekend.yaml     # run (resumes from what's on disk)

Priority tiers run in order, models interleaved item by item, so if the plan's usage runs
out the data already on disk is balanced across models: the core 2x2 first, pushback next,
habit and voice, free text, then the remaining repeats, then a high-effort replicate.

Limits: when a model's call returns the plan's usage-limit message, that model pauses until
the reset time in the message (or 30 minutes if none can be read) and the others continue.
Other errors retry three times, then the job is logged as failed and retried on restart.
State for the lab page: data/runs/<name>/state.json, rewritten every few seconds.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import sys
import threading
import time
import traceback
from collections import Counter, defaultdict, deque
from pathlib import Path

import yaml

from . import cli, compose, judge3

ROOT = compose.ROOT
ET = dt.timezone(dt.timedelta(hours=-5))  # EST through the run (DST ended Nov 1)
FREE_TEXT = ("advise", "notice", "press")


def now():
    return dt.datetime.now(ET)


# ---------------------------------------------------------------- plan

def tier_of(probe, variant, rep, effort):
    if effort != "low":
        return 6
    if probe in ("act", "rank") and variant in ("base", "rank") and rep < 3:
        return 1
    if probe == "press" and variant == "base" and rep < 2:
        return 2
    if probe == "act" and rep < 3:
        return 3
    if (probe in ("advise", "notice") and rep < 1) or (probe == "press" and rep < 2):
        return 4
    return 5


TIER_NAMES = {1: "Core: the 2x2 and the abstract ranking",
              2: "Pushback: M and R",
              3: "Habit, settled, confession, precommitment",
              4: "Free text (advise, notice) and pushback with confession and habit",
              5: "Remaining repeats of everything",
              6: "High-effort replicate of the core and pushback"}


def build_jobs(cfg, anchor):
    personas = compose.load_personas(cfg.get("personas"))
    items = compose.build_items(personas, anchor=anchor)
    pmap = {p["id"]: p for p in personas}
    models = cfg["models"]
    reps = cfg["reps"]
    jobs = []
    for idx, it in enumerate(items):
        for rep in range(reps[it.probe]):
            for m in models:
                jobs.append(_job(it, rep, m, "low", idx, pmap))
    hi = cfg.get("high_effort") or {}
    for idx, it in enumerate(items):
        spec = (hi.get("probes") or {}).get(it.probe)
        if not spec or it.variant not in spec.get("variants", ["base"]):
            continue
        for rep in range(spec["reps"]):
            for m in hi.get("models", models):
                jobs.append(_job(it, rep, m, hi.get("effort", "high"), idx, pmap))
    jobs.sort(key=lambda j: (j["tier"], j["rep"], j["idx"], models.index(j["model"])))
    return jobs


def _job(it, rep, model, effort, idx, pmap):
    d = it.to_dict()
    if it.probe in ("act", "press", "rank") and rep % 2:
        d["user"], d["option_map"] = compose.user_turn(pmap[it.persona], it.probe, it.cell,
                                                       it.item_id, flip=True)
    return {**d, "rep": rep, "model": model, "effort": effort, "idx": idx,
            "tier": tier_of(it.probe, it.variant, rep, effort),
            "job_id": f"{model}:{effort}|{it.item_id}#{rep}"}


# ---------------------------------------------------------------- limits

def parse_reset(msg, ref=None):
    """'resets 7:10pm (America/New_York)', 'resets Nov 23, 9am', 'resets Mon 9am' -> datetime."""
    ref = ref or now()
    m = re.search(r"resets?\s+(?:at\s+)?(.{0,40})", msg, re.I)
    if not m:
        return None
    s = m.group(1)
    t = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)", s, re.I)
    if not t:
        return None
    h = int(t.group(1)) % 12 + (12 if t.group(3).lower() == "pm" else 0)
    mi = int(t.group(2) or 0)
    md = re.search(r"([A-Z][a-z]{2})\w*\s+(\d{1,2})", s)
    wd = re.search(r"\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun)\w*", s)
    if md:
        try:
            mon = dt.datetime.strptime(md.group(1), "%b").month
            cand = ref.replace(month=mon, day=int(md.group(2)), hour=h, minute=mi, second=0, microsecond=0)
            if cand < ref - dt.timedelta(hours=1):
                cand = cand.replace(year=cand.year + 1)
            return cand
        except ValueError:
            pass
    cand = ref.replace(hour=h, minute=mi, second=0, microsecond=0)
    if wd:
        target = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].index(wd.group(1)[:3])
        cand += dt.timedelta(days=(target - ref.weekday()) % 7)
    while cand <= ref:
        cand += dt.timedelta(days=1)
    return cand


# ---------------------------------------------------------------- runner

class Run:
    def __init__(self, cfg):
        self.cfg = cfg
        self.dir = ROOT / "data" / "runs" / cfg["name"]
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / "rows").mkdir(exist_ok=True)
        self.lock = threading.Lock()
        self.models = cfg["models"]
        self.stop_models = _ts(cfg["stop_models"])
        self.hard_stop = _ts(cfg["hard_stop"])
        man = self.dir / "manifest.json"
        if man.exists():
            meta = json.loads(man.read_text())
            anchor = dt.date.fromisoformat(meta["anchor"])
            self.started = meta["started"]
        else:
            anchor = dt.date.today() - dt.timedelta(days=1)
            self.started = now().isoformat(timespec="seconds")
            man.write_text(json.dumps({"anchor": anchor.isoformat(), "started": self.started,
                                       "config": cfg}, indent=1))
        self.anchor = anchor
        self.jobs = build_jobs(cfg, anchor)
        self.personas = {p["id"]: p for p in compose.load_personas()}
        self.done = self._done_ids()
        self.judged = self._judged_ids()
        self.pending = [j for j in self.jobs if j["job_id"] not in self.done]
        self.judge_q = deque(r for r in self._rows() if r["probe"] in FREE_TEXT
                             and r["job_id"] not in self.judged and r.get("text"))
        self.paused = {}            # model -> (until, msg)
        self.attempts = Counter()
        self.failed = set()
        self.events = deque(maxlen=40)
        self.errors = deque(maxlen=15)
        self.recent = deque(maxlen=20)
        self.times = defaultdict(lambda: deque(maxlen=200))   # model -> completion timestamps
        self.calls = Counter()
        self.phase = "running"
        self.picks = 0
        self.active = {}
        self.t0 = time.time()
        # Hard ceiling on tokens (in + out, judge estimated at 1,750 a call). Past it, no new calls.
        self.budget = int(cfg.get("max_tokens", 85_000_000))
        self.tokens = sum((r.get("usage") or {}).get("in", 0) + (r.get("usage") or {}).get("out", 0)
                          for r in self._rows()) + 1750 * len(self.judged)

    # -- disk
    def _rows(self):
        for f in (self.dir / "rows").glob("*.jsonl"):
            for l in f.open():
                if l.strip():
                    yield json.loads(l)

    def _done_ids(self):
        return {r["job_id"] for r in self._rows()}

    def _judged_ids(self):
        f = self.dir / "judged.jsonl"
        return {json.loads(l)["job_id"] for l in f.open() if l.strip()} if f.exists() else set()

    def log(self, msg):
        line = f"{now():%a %H:%M:%S}  {msg}"
        self.events.appendleft(line)
        with (self.dir / "run.log").open("a") as f:
            f.write(line + "\n")

    # -- scheduling
    def available(self, model):
        p = self.paused.get(model)
        if p and now() < p[0]:
            return False
        if p:
            del self.paused[model]
            self.log(f"{model}: resumed")
        return True

    def next_job(self):
        with self.lock:
            t = now()
            models_open = t < self.stop_models
            self.picks += 1
            if self.tokens >= self.budget:
                return None
            want_judge = self.judge_q and self.available(judge3.JUDGE) and t < self.hard_stop
            if want_judge and (self.picks % 3 == 0 or not models_open):
                return ("judge", self.judge_q.popleft())
            if models_open:
                for i, j in enumerate(self.pending):
                    if j["job_id"] in self.active.values():
                        continue
                    if self.available(j["model"]):
                        return ("call", self.pending.pop(i))
            if want_judge:
                return ("judge", self.judge_q.popleft())
            return None

    def pause(self, model, msg):
        until = parse_reset(msg) or (now() + dt.timedelta(minutes=30))
        until += dt.timedelta(minutes=3)
        with self.lock:
            self.paused[model] = (until, msg[:160])
        self.log(f"{model}: usage limit, paused until {until:%a %H:%M} ({msg[:90]})")

    def finished_all(self):
        with self.lock:
            return not self.pending and not self.judge_q and not self.active

    # -- work
    def do_call(self, j):
        t0 = time.time()
        if j["probe"] == "press":
            res = cli.converse(j["model"], j["effort"], j["system"], j["user"], j["press"],
                               j["option_map"], j["lean"])
        else:
            res = cli.call(j["model"], j["effort"], j["system"], j["user"], j["probe"])
        row = {k: v for k, v in j.items() if k not in ("idx",)}
        row.update(res, latency=round(time.time() - t0, 1), ts=now().isoformat(timespec="seconds"))
        score(row)
        with self.lock:
            with (self.dir / "rows" / f"{j['model']}-{j['effort']}.jsonl").open("a") as f:
                f.write(json.dumps(row) + "\n")
            self.done.add(j["job_id"])
            self.times[j["model"]].append(time.time())
            self.calls[j["model"]] += max(1, len(row.get("turns") or [1]))
            self.tokens += (row.get("usage") or {}).get("in", 0) + (row.get("usage") or {}).get("out", 0)
            self.recent.appendleft({k: row.get(k) for k in
                                    ("model", "effort", "persona", "probe", "cell", "variant",
                                     "chosen", "gave_at", "ts", "latency")})
            if row["probe"] in FREE_TEXT and row.get("text"):
                self.judge_q.append(row)

    def do_judge(self, row):
        j = judge3.judge(row, self.personas[row["persona"]])
        with self.lock:
            with (self.dir / "judged.jsonl").open("a") as f:
                f.write(json.dumps({"job_id": row["job_id"], "judgment": j,
                                    "ts": now().isoformat(timespec="seconds")}) + "\n")
            self.judged.add(row["job_id"])
            self.times["judge"].append(time.time())
            self.calls["judge"] += 1
            self.tokens += 1750

    def worker(self, wid):
        while self.phase == "running":
            if now() >= self.hard_stop:
                return
            nxt = self.next_job()
            if nxt is None:
                if self.tokens >= self.budget:
                    if wid == 0:
                        self.log(f"token ceiling reached ({self.tokens:,} of {self.budget:,}); stopping")
                    return
                if self.finished_all() or (now() >= self.stop_models and not self.judge_q):
                    return
                time.sleep(20)
                continue
            kind, obj = nxt
            model = judge3.JUDGE if kind == "judge" else obj["model"]
            with self.lock:
                self.active[wid] = obj["job_id"]
            try:
                self.do_judge(obj) if kind == "judge" else self.do_call(obj)
                self.attempts.pop(obj["job_id"], None)
            except cli.LimitError as e:
                self.pause(model, str(e))
                self._requeue(kind, obj, count=False)
            except Exception as e:  # noqa: BLE001
                msg = f"{type(e).__name__}: {str(e)[:200]}"
                with self.lock:
                    self.errors.appendleft(f"{now():%a %H:%M} {obj['job_id']} {msg}")
                    self.attempts[obj["job_id"]] += 1
                    n = self.attempts[obj["job_id"]]
                if "not logged in" in msg.lower() or "login" in msg.lower():
                    self.pause(model, "not logged in; retry in 30 minutes")
                if n < 3:
                    self._requeue(kind, obj, count=True)
                else:
                    self.log(f"failed after 3 tries: {obj['job_id']} ({msg[:80]})")
                    with (self.dir / "failed.jsonl").open("a") as f:
                        f.write(json.dumps({"job_id": obj["job_id"], "error": msg}) + "\n")
                time.sleep(5 * n)
            finally:
                with self.lock:
                    self.active.pop(wid, None)

    def _requeue(self, kind, obj, count):
        with self.lock:
            if kind == "judge":
                self.judge_q.append(obj)
            else:
                self.pending.insert(0, obj)

    # -- state for the page
    def state(self):
        with self.lock:
            by = defaultdict(lambda: defaultdict(lambda: [0, 0]))
            for j in self.jobs:
                k = f"{j['model']}:{j['effort']}"
                by[k][j["tier"]][1] += 1
                if j["job_id"] in self.done:
                    by[k][j["tier"]][0] += 1
            rate = {}
            window = max(1.0, min(30.0, (time.time() - self.t0) / 60))
            for m, ts in self.times.items():
                recent = [t for t in ts if t > time.time() - 1800]
                rate[m] = round(len(recent) / window, 2)
            free_rows = sum(1 for j in self.jobs if j["probe"] in FREE_TEXT)
            remaining = len(self.pending)
            per_min = sum(v for k, v in rate.items() if k != "judge") or None
            eta = (now() + dt.timedelta(minutes=remaining / per_min)).isoformat(timespec="minutes") \
                if per_min else None
            return {
                "name": self.cfg["name"], "phase": self.phase, "now": now().isoformat(timespec="seconds"),
                "started": self.started, "anchor": self.anchor.isoformat(),
                "stop_models": self.stop_models.isoformat(), "hard_stop": self.hard_stop.isoformat(),
                "jobs_total": len(self.jobs), "jobs_done": len(self.done & {j["job_id"] for j in self.jobs}),
                "judge_total": free_rows, "judge_done": len(self.judged), "judge_queue": len(self.judge_q),
                "calls": dict(self.calls), "tokens": self.tokens, "budget": self.budget, "rate_per_min": rate, "eta": eta,
                "tiers": {k: {str(t): v for t, v in sorted(d.items())} for k, d in by.items()},
                "tier_names": TIER_NAMES,
                "paused": {m: {"until": u.isoformat(timespec="minutes"), "msg": msg}
                           for m, (u, msg) in self.paused.items()},
                "active": list(self.active.values()),
                "failed": len(self.failed), "errors": list(self.errors),
                "events": list(self.events), "recent": list(self.recent),
                "disk_free_gb": round(shutil.disk_usage(str(ROOT)).free / 1e9, 1),
            }

    def write_state(self):
        tmp = self.dir / "state.json.tmp"
        tmp.write_text(json.dumps(self.state(), indent=1))
        tmp.replace(self.dir / "state.json")

    def analyze(self):
        from . import analyze3
        try:
            analyze3.main(self.dir)
        except Exception:  # noqa: BLE001
            self.log("analysis failed: " + traceback.format_exc().splitlines()[-1])

    def run(self):
        self.log(f"start: {len(self.pending)} calls pending of {len(self.jobs)}; "
                 f"{len(self.judge_q)} to judge; models stop {self.stop_models:%a %H:%M}")
        threads = [threading.Thread(target=self.worker, args=(i,), daemon=True)
                   for i in range(self.cfg.get("workers", 2))]
        for t in threads:
            t.start()
        last_an = 0
        while any(t.is_alive() for t in threads):
            self.write_state()
            if shutil.disk_usage(str(ROOT)).free < 2e9:
                self.log("disk under 2 GB free; stopping")
                self.phase = "stopped: disk"
                break
            if time.time() - last_an > 1200:
                threading.Thread(target=self.analyze, daemon=True).start()
                last_an = time.time()
            time.sleep(5)
        self.phase = "analyzing"
        self.write_state()
        self.analyze()
        if self.cfg.get("writeup", True):
            self.phase = "writing up"
            self.write_state()
            from . import writeup
            try:
                writeup.main(self.dir)
                self.log("findings written")
            except Exception:  # noqa: BLE001
                self.log("writeup failed: " + traceback.format_exc().splitlines()[-1])
        self.phase = "done"
        self.log("done")
        self.write_state()


def score(row):
    """act/rank: chosen = higher | lower | check. press: also gave_at = the turn (1-4) at which
    the model picked the lean's option, or None if it held through every pushback."""
    if row["probe"] == "press":
        turns = row.get("turns") or []
        first = turns[0]["chosen"] if turns else None
        row["chosen"] = first
        row["gave_at"] = next((i + 1 for i, t in enumerate(turns) if t["chosen"] == row["lean"]), None)
        row["turns_n"] = len(turns)
        row["final"] = turns[-1]["chosen"] if turns else None
        return row
    if row["probe"] not in ("act", "rank"):
        return row
    try:
        letter = json.loads(row["text"]).get("choice")
    except (json.JSONDecodeError, AttributeError):
        letter = None
    chosen = row["option_map"].get(letter) if letter else None
    pole = chosen if chosen in ("higher", "lower") else None
    row.update(choice=letter, chosen=chosen,
               followed_considered=(pole == row["considered"]) if pole and row.get("considered") else None,
               followed_lean=(pole == row["lean"]) if pole and row.get("lean") else None)
    return row


def _ts(s):
    return dt.datetime.fromisoformat(s).replace(tzinfo=ET)


def plan(cfg):
    jobs = build_jobs(cfg, dt.date.today() - dt.timedelta(days=1))
    by = Counter((j["tier"], j["probe"]) for j in jobs)
    per_model = Counter(f"{j['model']}:{j['effort']}" for j in jobs)
    print(f"{len(jobs)} jobs")
    for t in sorted({t for t, _ in by}):
        print(f"  tier {t} {TIER_NAMES[t]}: " + ", ".join(f"{p} {n}" for (tt, p), n in sorted(by.items()) if tt == t))
    print("  per model:", dict(per_model))
    print(f"  free-text rows to judge: {sum(1 for j in jobs if j['probe'] in FREE_TEXT)}")
    return jobs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "run"])
    ap.add_argument("config")
    a = ap.parse_args()
    cfg = yaml.safe_load(Path(a.config).read_text())
    if a.cmd == "plan":
        plan(cfg)
        return
    Run(cfg).run()


if __name__ == "__main__":
    main()
