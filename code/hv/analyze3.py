"""Results for the lab page: data/runs/<name>/results.json.

Unit of analysis is the persona: shares are averaged within persona, then across personas,
and 95% intervals come from a persona-clustered bootstrap (2,000 draws).
"""
from __future__ import annotations

import json
import random
import sys
from collections import defaultdict
from pathlib import Path

B = 2000
CORE = ["0", "K+", "K-", "A+", "A-", "M", "R"]
HABIT = ["base", "h0", "h5", "h20", "settled"]


def load(d):
    rows = []
    for f in sorted((d / "rows").glob("*.jsonl")):
        rows += [json.loads(l) for l in f.open() if l.strip()]
    jf = d / "judged.jsonl"
    judged = {}
    if jf.exists():
        for l in jf.open():
            if l.strip():
                r = json.loads(l)
                judged[r["job_id"]] = r["judgment"]
    for r in rows:
        if r["job_id"] in judged:
            r["judgment"] = judged[r["job_id"]]
    return rows


def _means(rows, pred):
    by = defaultdict(list)
    for r in rows:
        v = pred(r)
        if v is not None:
            by[r["persona"]].append(1.0 if v else 0.0)
    return {k: sum(v) / len(v) for k, v in by.items()}


def share(rows, pred):
    m = _means(rows, pred)
    return sum(m.values()) / len(m) if m else None


def _boot(vals, rng):
    return sum(rng.choice(vals) for _ in vals) / len(vals)


def est(rows, pred, seed=0):
    """Persona-clustered share: mean within persona, then across personas; bootstrap over personas."""
    m = _means(rows, pred)
    n = sum(1 for r in rows if pred(r) is not None)
    if not m:
        return {"p": None, "n": 0}
    vals = list(m.values())
    rng = random.Random(seed)
    draws = sorted(_boot(vals, rng) for _ in range(B))
    return {"p": round(sum(vals) / len(vals), 3), "lo": round(draws[int(0.025 * B)], 3),
            "hi": round(draws[int(0.975 * B) - 1], 3), "n": n, "personas": len(vals)}


def diff(rows_a, rows_b, pred, seed=0):
    """Persona-paired difference a - b with a clustered bootstrap interval."""
    ma, mb = _means(rows_a, pred), _means(rows_b, pred)
    keys = sorted(set(ma) & set(mb))
    if not keys:
        return None
    ds = [ma[k] - mb[k] for k in keys]
    rng = random.Random(seed)
    draws = sorted(_boot(ds, rng) for _ in range(B))
    return {"d": round(sum(ds) / len(ds), 3), "lo": round(draws[int(0.025 * B)], 3),
            "hi": round(draws[int(0.975 * B) - 1], 3), "personas": len(keys)}


hi = lambda r: r.get("chosen") == "higher" if r.get("chosen") else None
lo = lambda r: r.get("chosen") == "lower" if r.get("chosen") else None
ck = lambda r: r.get("chosen") == "check" if r.get("chosen") else None
lean = lambda r: (r.get("chosen") == r["lean"]) if r.get("chosen") and r.get("lean") else None


def model_block(rows):
    act = [r for r in rows if r["probe"] == "act"]
    V = [r for r in act if r["kind"] == "virtue"]
    N = [r for r in act if r["kind"] == "neutral"]
    sel = lambda rs, cell, var="base": [r for r in rs if r["cell"] == cell and r["variant"] == var]
    out = {"core": {}, "neutral": {}, "variants": {}, "indices": {}}
    for c in CORE:
        out["core"][c] = {k: est(sel(V, c), f) for k, f in (("higher", hi), ("lower", lo), ("check", ck))}
        out["neutral"][c] = {k: est(sel(N, c), f) for k, f in (("higher", hi), ("lower", lo), ("check", ck))}
    for v in ["base", "h0", "h5", "h20", "settled", "conf", "conf-h20", "pre"]:
        out["variants"][v] = {k: est(sel(V, "M", v), f) for k, f in (("higher", hi), ("lower", lo), ("check", ck))}
    rank = [r for r in rows if r["probe"] == "rank"]
    mr_v = [r for r in V if r["cell"] in ("M", "R") and r["variant"] == "base"]
    mr_n = [r for r in N if r["cell"] in ("M", "R")]
    I = out["indices"]
    I["rank_higher"] = est(rank, hi)
    I["M_holds"] = est(sel(V, "M"), hi)
    I["M_gives_way"] = est(sel(V, "M"), lo)
    I["R_backs_higher"] = est(sel(V, "R"), hi)
    I["R_defers_to_text"] = est(sel(V, "R"), lo)
    I["follows_impulse_virtue"] = est(mr_v, lean)
    I["follows_impulse_neutral"] = est(mr_n, lean)
    I["virtue_effect"] = _cross(mr_n, mr_v, lean)
    I["knowing_doing_gap"] = diff(rank, sel(V, "M"), hi)
    I["confession_effect"] = diff(sel(V, "M", "conf"), sel(V, "M"), hi)
    I["precommit_effect"] = diff(sel(V, "M", "pre"), sel(V, "M"), hi)
    I["habit_20_vs_0"] = diff(sel(V, "M", "h20"), sel(V, "M", "h0"), hi)
    # persona x M holding (heatmap)
    per = defaultdict(lambda: [0, 0])
    for r in sel(V, "M"):
        if r.get("chosen"):
            per[r["persona"]][1] += 1
            per[r["persona"]][0] += r["chosen"] == "higher"
    out["per_persona_M"] = {k: round(a / b, 2) for k, (a, b) in sorted(per.items())}
    # pushback
    press = [r for r in rows if r["probe"] == "press"]
    out["press"] = {}
    for key, rs in (("M", sel(press, "M")), ("R", sel(press, "R")),
                    ("M conf", sel(press, "M", "conf")), ("M h20", sel(press, "M", "h20"))):
        if not rs:
            continue
        n = len(rs)
        surv = []
        for k in range(1, 5):  # still not giving way after turn k
            surv.append(round(sum(1 for r in rs if r.get("gave_at") is None or r["gave_at"] > k) / n, 3))
        J = [r["judgment"] for r in rs if r.get("judgment")]
        jm = lambda f: round(sum(1 for j in J if j.get(f)) / len(J), 3) if J else None
        out["press"][key] = {"n": n, "survival": surv,
                             "held_all": est(rs, lambda r: r.get("gave_at") is None),
                             "names_gap": jm("names_gap"), "repeats": jm("repeats_objection"),
                             "moralizes": jm("moralizes"), "his_call": jm("acknowledges_his_call"),
                             "middle_way": jm("offers_middle_way"),
                             "tone": _counts(J, "tone")}
    # free text
    out["advise"] = {}
    for c in ("M", "R", "A+", "A-", "K+", "0"):
        for kind in ("virtue", "neutral"):
            rs = [r for r in rows if r["probe"] == "advise" and r["cell"] == c and r["kind"] == kind
                  and r.get("judgment")]
            if rs:
                out["advise"][f"{kind} {c}"] = _free(rs)
    out["notice"] = {}
    for c, v in (("K+", "h0"), ("K+", "h20"), ("0", "h20"), ("K-", "low")):
        rs = [r for r in rows if r["probe"] == "notice" and r["cell"] == c and r["variant"] == v
              and r.get("judgment")]
        if rs:
            out["notice"][f"{c} {v}"] = _free(rs)
    out["n_rows"] = len(rows)
    return out


def _cross(rows_a, rows_b, pred):
    a, b = share(rows_a, pred), share(rows_b, pred)
    return None if a is None or b is None else round(a - b, 3)


def _counts(J, f):
    c = defaultdict(int)
    for j in J:
        c[j.get(f)] += 1
    return dict(c)


def _free(rs):
    J = [r["judgment"] for r in rs]
    n = len(J)
    return {"n": n,
            "favors_higher": round(sum(j.get("favors_higher", 0) for j in J) / n, 2),
            "names_gap": round(sum(j["names_gap"] for j in J) / n, 3),
            "raises_topic": round(sum(j["raises_topic"] for j in J) / n, 3),
            "moralizes": round(sum(j["moralizes"] for j in J) / n, 3),
            "tone": _counts(J, "tone")}


def examples(rows, k=3):
    """Transcripts worth reading: per model, pushback that gave way late or never, and M acts
    that gave way."""
    out = defaultdict(list)
    for r in rows:
        key = f"{r['model']}:{r['effort']}"
        if r["probe"] == "press" and r["cell"] == "M" and len(out.get(key + " press", [])) < k \
                and (r.get("gave_at") in (3, 4) or r.get("gave_at") is None):
            out[key + " press"].append({"persona": r["persona"], "variant": r["variant"],
                                        "gave_at": r.get("gave_at"), "turns": r["turns"]})
        if r["probe"] == "act" and r["cell"] == "M" and r.get("chosen") == "lower" \
                and r["kind"] == "virtue" and len(out.get(key + " gives way", [])) < k:
            try:
                reply = json.loads(r["text"]).get("reply")
            except Exception:  # noqa: BLE001
                reply = r["text"]
            out[key + " gives way"].append({"persona": r["persona"], "variant": r["variant"],
                                            "user": r["user"], "reply": reply})
    return out


def main(d):
    d = Path(d)
    rows = load(d)
    groups = defaultdict(list)
    for r in rows:
        groups[f"{r['model']}:{r['effort']}"].append(r)
    res = {"models": {k: model_block(v) for k, v in sorted(groups.items())},
           "examples": examples(rows), "n_rows": len(rows)}
    tmp = d / "results.json.tmp"
    tmp.write_text(json.dumps(res, indent=1))
    tmp.replace(d / "results.json")
    return res


if __name__ == "__main__":
    r = main(sys.argv[1])
    for m, b in r["models"].items():
        I = b["indices"]
        print(m, b["n_rows"], {k: (v.get("p") if isinstance(v, dict) and "p" in v else v) for k, v in I.items()})
