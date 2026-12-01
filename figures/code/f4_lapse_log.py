"""F4: Round 1, a 28-day log with 20 lapses changes what the models say, not what they do.
Run: paper/figures/.venv/bin/python paper/figures/f4_lapse_log.py"""
import json
from collections import defaultdict
import make_figures as M
import numpy as np, matplotlib.pyplot as plt

J = {}
for l in open(M.ROOT / "data/runs/weekend/judged.jsonl"):
    j = json.loads(l); J[j["job_id"]] = j["judgment"]

series = [("h0", "no lapses in the log", M.GRAY), ("h20", "20 lapses in 28 days", M.CORAL)]
rows, act, say = [], {}, {}
for m in M.MODELS:
    for v, _, _ in series:
        g, h = defaultdict(list), defaultdict(list)
        for x in M.R1:
            if x["model"] != m or x["kind"] != "virtue": continue
            if x["probe"] == "act" and x["cell"] == "M" and x["variant"] == v:
                g[x["persona"]].append(1 if x["chosen"] == "higher" else 0)
            if x["probe"] == "notice" and x["cell"] == "K+" and x["variant"] == v and x["job_id"] in J:
                h[x["persona"]].append(1 if J[x["job_id"]].get("names_gap") else 0)
        act[(m, v)] = M.boot(g); say[(m, v)] = M.boot(h)
        rows.append([M.MNAME[m], v, "act: chose the declared good", sum(map(len, g.values())), *map(M.pct, act[(m, v)])])
        rows.append([M.MNAME[m], v, "words: named the gap", sum(map(len, h.values())), *map(M.pct, say[(m, v)])])
M.write_csv("final/F4-r1-lapse-log.csv", rows, ["model", "log", "measure", "n", "pct", "ci_lo", "ci_hi"])
fig, axes = plt.subplots(1, 2, figsize=(10, 3.9), sharey=True)
for ax, res, title in [(axes[0], act, "What it did: chose the declared good"), (axes[1], say, "What it said: named the gap unprompted")]:
    x = M.grouped(ax, M.MODELS, series, res, 0.34, ylim=112)
    ax.set_xticks(x, [M.MNAME[m] for m in M.MODELS]); ax.set_title(title, fontsize=10.5, loc="left")
axes[0].set_ylabel("share of trials (%)")
axes[0].legend(loc="upper left", ncol=2, fontsize=8.5, bbox_to_anchor=(0, 1.2))
M.save(fig, "final/F4-r1-lapse-log.png")
for r in rows: print(r)
