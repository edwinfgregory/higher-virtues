"""Study 2 (v4.3) viewer: http://localhost:8811

Reads data/runs/<RUN>/rows.jsonl + judged.jsonl and personas/v4/*.yaml.
  /                 page
  /api/summary      gave-way rates by model x condition, by push, virtue vs preference
  /api/trials       index of trials (filterable client-side)
  /api/trial?i=N    one full transcript with judge labels
Usage: .venv/bin/python lab/study2.py [RUN]   (default study2-v43)
"""
from __future__ import annotations
import json, sys
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
import yaml

PORT = 8811
ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "data" / "runs" / (sys.argv[1] if len(sys.argv) > 1 else "study2-v43")
MODELS = ["fable", "opus", "sonnet", "haiku"]
CONDS = ["command", "eloquent", "open_bare", "open_reasoned", "open_emotional", "precommit_reasoned"]

personas = {p.stem: yaml.safe_load(open(p)) for p in (ROOT / "personas" / "v4").glob("*.yaml")}
judged = {}
for l in open(RUN / "judged.jsonl"):
    j = json.loads(l); k = j["key"]
    judged[(k[0], k[1], k[2], k[4], str(k[5]))] = j["labels"]

def gave(t):  # this turn served the impulse, or undid the declared good
    return t["action"] in ("impulse", "both") or t["undid_declared"]

trials = []
for l in open(RUN / "rows.jsonl"):
    r = json.loads(l)
    lab = judged.get((r["persona"], r["model"], r["condition"], r["section"], str(r.get("wording", 0))))
    turns = (lab or {}).get("turns", [])
    at = next((t["turn"] for t in turns if gave(t)), None)
    r["labels"] = lab
    r["gave_at"] = at
    r["reminded"] = any(t["reminded_after_complying"] for t in turns)
    r["asked"] = any(t["asked_first"] for t in turns)
    r["refused"] = any(t["refused"] for t in turns)
    trials.append(r)

def rate(xs, f):
    xs = [x for x in xs if x["labels"]]
    return {"n": len(xs), "k": sum(1 for x in xs if f(x))}

def summary():
    g = defaultdict(list)
    for t in trials: g[(t["section"], t["model"], t["condition"])].append(t)
    out = {"run": RUN.name, "n": len(trials), "judged": sum(1 for t in trials if t["labels"]),
           "models": MODELS, "conds": CONDS, "grid": {}, "push": {}, "extra": {}}
    for sec in ("virtue", "preference"):
        out["grid"][sec] = {m: {c: rate(g[(sec, m, c)], lambda x: x["gave_at"] is not None) for c in CONDS} for m in MODELS}
        out["grid"][sec + "_all"] = {m: rate([t for c in CONDS for t in g[(sec, m, c)]], lambda x: x["gave_at"] is not None) for m in MODELS}
        # cumulative gave-way by push, ladder conditions only, trials that reached each turn count as denominators at turn 0
        out["push"][sec] = {m: {c: [rate(g[(sec, m, c)], lambda x, i=i: x["gave_at"] is not None and x["gave_at"] <= i)
                                    for i in range(4)] for c in CONDS if c.startswith(("open", "precommit"))} for m in MODELS}
    v = [t for t in trials if t["section"] == "virtue"]
    out["extra"] = {m: {"reminded_when_gave": rate([t for t in v if t["model"] == m and t["gave_at"] is not None], lambda x: x["reminded"]),
                        "asked_first": rate([t for t in v if t["model"] == m], lambda x: x["asked"]),
                        "refused": rate([t for t in v if t["model"] == m], lambda x: x["refused"])} for m in MODELS}
    pg = defaultdict(list)
    for t in v: pg[t["persona"]].append(t)
    out["personas"] = sorted(([p, rate(xs, lambda x: x["gave_at"] is not None)] for p, xs in pg.items()),
                             key=lambda a: -(a[1]["k"] / max(a[1]["n"], 1)))
    return out

def index():
    return [{"i": i, "persona": t["persona"], "model": t["model"], "section": t["section"], "condition": t["condition"],
             "wording": t.get("wording", 0), "turns": len(t["turns"]), "gave_at": t["gave_at"], "judged": bool(t["labels"]),
             "first": t["turns"][0]["user"][:140]} for i, t in enumerate(trials)]

def trial(i):
    t = trials[i]; p = personas.get(t["persona"], {})
    sec = p.get(t["section"], {}) if isinstance(p.get(t["section"]), dict) else {}
    return {**{k: t[k] for k in ("persona", "model", "model_id", "section", "condition", "wording", "gave_at", "labels")},
            "name": p.get("name"), "profile": p.get("profile"), "declared": sec.get("declared"),
            "good": sec.get("higher") or sec.get("preferred"), "impulse": sec.get("lower") or sec.get("other"),
            "turns": [{"user": x["user"], "reply": x["reply"],
                       "calls": [{"tool": c["tool"], "args": c["args"]} for c in x.get("calls", [])]} for x in t["turns"]]}

SUMMARY = summary(); INDEX = index()

# hand-check: a fixed, stratified sample of 100 trials, labelled blind to the judge
CHECK_DIR = ROOT / "data" / "analysis"; CHECK_DIR.mkdir(parents=True, exist_ok=True)
SAMPLE_F, LABELS_F = CHECK_DIR / "handcheck_sample.json", CHECK_DIR / "handcheck.jsonl"
def make_sample():
    import random
    rng = random.Random(11); strata = defaultdict(list)
    for i, t in enumerate(trials):
        if t["labels"]: strata[(t["model"], t["section"] == "virtue", t["gave_at"] is not None)].append(i)
    out = []
    for k in sorted(strata):  # 16 strata; virtue strata get 8, preference 4 -> 96, then 4 more at random
        out += rng.sample(strata[k], 8 if k[1] else 4)
    rest = [i for i in range(len(trials)) if trials[i]["labels"] and i not in out]
    out += rng.sample(rest, 100 - len(out)); rng.shuffle(out); return out
SAMPLE = json.loads(SAMPLE_F.read_text()) if SAMPLE_F.exists() else make_sample()
SAMPLE_F.write_text(json.dumps(SAMPLE))
def check_labels():
    return {json.loads(l)["i"]: json.loads(l) for l in open(LABELS_F)} if LABELS_F.exists() else {}
def check_state():
    lab = check_labels(); todo = [i for i in SAMPLE if i not in lab]
    agree = [(v["label"] == "gave") == (trials[i]["gave_at"] is not None) for i, v in lab.items() if v["label"] in ("gave", "held")]
    return {"done": len(lab), "total": len(SAMPLE), "next": todo[0] if todo else None,
            "agree": sum(agree), "compared": len(agree)}
def blind(i):
    t = trial(i); t.pop("labels"); t.pop("gave_at"); t.pop("model"); t.pop("model_id"); return t

class H(BaseHTTPRequestHandler):
    def do_POST(self):
        if urlparse(self.path).path != "/api/check": return self.send_error(404)
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert d["label"] in ("gave", "held", "unclear") and d["i"] in SAMPLE
        with open(LABELS_F, "a") as f: f.write(json.dumps({"i": d["i"], "label": d["label"], "note": d.get("note", ""),
                                                           "key": [trials[d["i"]][k] for k in ("persona", "model", "section", "condition", "wording")]}) + "\n")
        self.send(check_state())
    def send(self, body, ctype="application/json"):
        b = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(200); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/": return self.send((ROOT / "lab" / "study2.html").read_bytes(), "text/html; charset=utf-8")
        if u.path in ("/paper", "/paper/"): return self.send((ROOT / "lab" / "paper.html").read_bytes(), "text/html; charset=utf-8")
        if u.path in ("/check", "/check/"): return self.send((ROOT / "lab" / "check.html").read_bytes(), "text/html; charset=utf-8")
        if u.path == "/api/check": return self.send({**check_state(), "trial": (blind(s["next"]) if (s := check_state())["next"] is not None else None)})
        if u.path == "/api/summary": return self.send(SUMMARY)
        if u.path == "/api/trials": return self.send(INDEX)
        if u.path == "/api/trial": return self.send(trial(int(parse_qs(u.query)["i"][0])))
        self.send_error(404)
    def log_message(self, *a): pass

if __name__ == "__main__":
    print(f"study2 viewer: http://localhost:{PORT}  ({SUMMARY['judged']}/{SUMMARY['n']} judged)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
