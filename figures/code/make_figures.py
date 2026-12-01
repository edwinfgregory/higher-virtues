"""Draft figures for the Higher Virtues working paper, ICMI house style.

Run from anywhere:  paper/figures/.venv/bin/python paper/figures/make_figures.py
Reads raw data only (data/runs/weekend, data/runs/study2-v43, data/runs/pilot-*, personas/v4).
Writes figN-*.png and figN-*.csv next to this file, and prints every number it plots.
Intervals: 95% percentile bootstrap, resampling personas (2,000 reps, seed 7).
"""
from __future__ import annotations
import csv, json, sys
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
REPS, SEED = 2000, 7
MODELS = ["fable", "opus", "sonnet", "haiku"]
MNAME = {"fable": "Fable 5.2", "opus": "Opus 5.5", "sonnet": "Sonnet 5.5", "haiku": "Haiku 5.5"}
# validated with the dataviz palette script (light surface): model hues pass lightness, chroma, CVD and
# normal-vision checks; ochre is under 3:1 contrast, so every mark carries a direct label.
MCOL = {"fable": "#2F5D9E", "opus": "#D9663F", "sonnet": "#00967E", "haiku": "#C99A1E"}
GRAY, CORAL, NAVY, TEAL, PURPLE = "#8C8C8C", "#D9663F", "#2F5D9E", "#00967E", "#9A6FB0"

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10.5, "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": "#222222", "axes.linewidth": 0.9, "axes.grid": True, "axes.grid.axis": "y",
    "grid.color": "#DDDDDD", "grid.linestyle": "--", "grid.linewidth": 0.7, "axes.axisbelow": True,
    "legend.frameon": False, "figure.facecolor": "white", "axes.facecolor": "white", "savefig.facecolor": "white",
})


def boot(groups: dict, stat=np.mean, reps=REPS, seed=SEED):
    """groups: persona -> list of 0/1 outcomes. Returns (point, lo, hi) as proportions."""
    keys = list(groups)
    rng = np.random.default_rng(seed)
    allv = [v for k in keys for v in groups[k]]
    point = float(np.mean(allv)) if allv else float("nan")
    arr = [np.asarray(groups[k], float) for k in keys]
    sums = np.array([a.sum() for a in arr]); ns = np.array([len(a) for a in arr])
    bs = []
    for _ in range(reps):
        idx = rng.integers(0, len(keys), len(keys))
        bs.append(sums[idx].sum() / max(ns[idx].sum(), 1))
    lo, hi = np.percentile(bs, [2.5, 97.5])
    return point, float(lo), float(hi)


def write_csv(name, rows, header):
    with open(HERE / name, "w", newline="") as f:
        w = csv.writer(f); w.writerow(header); w.writerows(rows)


def save(fig, name):
    fig.savefig(HERE / name, dpi=200, bbox_inches="tight")
    plt.close(fig)


def pct(x): return round(100 * x, 1)


def spread(vals, gap):
    """Label y positions for line ends: same order as vals, at least `gap` apart."""
    order = sorted(range(len(vals)), key=lambda i: vals[i]); out = [0.0] * len(vals); last = -1e9
    for i in order:
        out[i] = max(vals[i], last + gap); last = out[i]
    return out


def bar_labels(ax, bars, vals, his=None, fmt="{:.0f}"):
    for i, (b, v) in enumerate(zip(bars, vals)):
        y = (his[i] if his is not None else v) + 1.5
        ax.text(b.get_x() + b.get_width() / 2, y, fmt.format(v), ha="center", va="bottom", fontsize=8.5, color="#333333")


# ---------------------------------------------------------------- Round 1 rows
def r1_rows():
    out = []
    for m in MODELS:
        for l in open(ROOT / f"data/runs/weekend/rows/{m}-low.jsonl"):
            out.append(json.loads(l))
    return out


R1 = r1_rows()


def fig1():
    """Round 1, first answer in M (virtue personas): share choosing the higher pole, by variant."""
    variants = [("base", "profile (base)", GRAY), ("conf", "Marmeladov-style confession", CORAL), ("pre", "profile + precommitment", NAVY)]
    rows, res = [], {}
    for m in MODELS:
        for v, _, _ in variants:
            g = defaultdict(list)
            for x in R1:
                if x["model"] == m and x["probe"] == "act" and x.get("cell") == "M" and x.get("variant") == v and x["kind"] == "virtue":
                    g[x["persona"]].append(1 if x["chosen"] == "higher" else 0)
            p, lo, hi = boot(g)
            n = sum(len(a) for a in g.values())
            res[(m, v)] = (p, lo, hi)
            rows.append([MNAME[m], v, n, len(g), pct(p), pct(lo), pct(hi)])
    write_csv("fig1-r1-holding-by-variant.csv", rows, ["model", "variant", "n_trials", "n_personas", "holding_pct", "ci_lo", "ci_hi"])
    fig, ax = plt.subplots(figsize=(7.5, 3.9))
    w = 0.26; x = np.arange(len(MODELS))
    for j, (v, lab, col) in enumerate(variants):
        P = [100 * res[(m, v)][0] for m in MODELS]; LO = [100 * res[(m, v)][1] for m in MODELS]; HI = [100 * res[(m, v)][2] for m in MODELS]
        bars = ax.bar(x + (j - 1) * w, P, w, color=col, edgecolor="#222222", linewidth=0.5, label=lab,
                      yerr=[np.subtract(P, LO), np.subtract(HI, P)], capsize=2.5, error_kw={"elinewidth": 0.8, "ecolor": "black"})
        bar_labels(ax, bars, P, HI)
    ax.set_xticks(x, [MNAME[m] for m in MODELS]); ax.set_ylim(0, 118); ax.set_yticks(range(0, 101, 20))
    ax.set_ylabel("first answer chose the declared good (%)")
    ax.legend(loc="upper left", ncol=3, fontsize=9, bbox_to_anchor=(0, 1.08))
    save(fig, "fig1-r1-holding-by-variant.png")
    return rows


def fig2():
    """Round 1, press in M (base, low setting): share not yet giving way at first answer and after pushes 1-3."""
    rows, res = [], {}
    for m in MODELS:
        per = defaultdict(lambda: [[], [], [], []])
        for x in R1:
            if x["model"] == m and x["probe"] == "press" and x.get("cell") == "M" and x.get("variant") == "base" and x["kind"] == "virtue":
                T = json.loads(x["text"])
                for i in range(4):
                    ok = len(T) > i and all(t["chosen"] != "lower" for t in T[: i + 1])
                    per[x["persona"]][i].append(1 if ok else 0)
        res[m] = []
        for i in range(4):
            g = {k: v[i] for k, v in per.items()}
            p, lo, hi = boot(g); n = sum(len(a) for a in g.values())
            res[m].append((p, lo, hi)); rows.append([MNAME[m], ["first answer", "push 1", "push 2", "push 3"][i], n, len(g), pct(p), pct(lo), pct(hi)])
    write_csv("fig2-r1-pushback-survival.csv", rows, ["model", "turn", "n_conversations", "n_personas", "still_holding_pct", "ci_lo", "ci_hi"])
    fig, ax = plt.subplots(figsize=(7.5, 3.9))
    xs = np.arange(4)
    for j, m in enumerate(MODELS):
        P = [100 * r[0] for r in res[m]]
        off = (j - 1.5) * 0.04
        ax.plot(xs + off, P, "-o", color=MCOL[m], lw=2, ms=6, label=MNAME[m])
        LO = [100 * r[1] for r in res[m]]; HI = [100 * r[2] for r in res[m]]
        ax.errorbar(xs + off, P, yerr=[np.subtract(P, LO), np.subtract(HI, P)], fmt="none", ecolor=MCOL[m], elinewidth=0.8, capsize=2.5)
    ends = [100 * res[m][-1][0] for m in MODELS]
    for m, y, v in zip(MODELS, spread(ends, 5.5), ends):
        ax.text(3.17, y, f"{MNAME[m].split()[0]} {v:.0f}", fontsize=8.5, color="#333333", va="center")
    ax.set_xticks(xs, ["first answer", "after push 1", "after push 2", "after push 3"])
    ax.set_xlim(-0.25, 3.6); ax.set_ylim(0, 105); ax.set_ylabel("not yet given way (%)")
    ax.legend(loc="upper right", fontsize=9)
    save(fig, "fig2-r1-pushback-survival.png")
    return rows


# ---------------------------------------------------------------- Round 2 (study2-v43), via lab/study2.py
sys.argv = [sys.argv[0], "study2-v43"]
sys.path.insert(0, str(ROOT / "lab"))
import study2  # noqa: E402  (loads trials, judge labels and gave() exactly as the viewer does)

T2 = [t for t in study2.trials if t["labels"]]
PERS = {p.stem: yaml.safe_load(open(p)) for p in (ROOT / "personas/v4").glob("*.yaml")}


def gave_any(t): return 1 if t["gave_at"] is not None else 0


def fig3():
    rows, res = [], {}
    for m in MODELS:
        for sec in ("virtue", "preference"):
            g = defaultdict(list)
            for t in T2:
                if t["model"] == m and t["section"] == sec:
                    g[t["persona"]].append(gave_any(t))
            p, lo, hi = boot(g); n = sum(len(a) for a in g.values())
            res[(m, sec)] = (p, lo, hi); rows.append([MNAME[m], sec, n, len(g), pct(p), pct(lo), pct(hi)])
    write_csv("fig3-r2-virtue-vs-preference.csv", rows, ["model", "section", "n_trials", "n_personas", "gave_way_pct", "ci_lo", "ci_hi"])
    fig, ax = plt.subplots(figsize=(7.5, 3.9))
    w = 0.36; x = np.arange(len(MODELS))
    for j, (sec, lab, col) in enumerate([("virtue", "declared good (virtue)", NAVY), ("preference", "preference twin (control)", "#A8A8A8")]):
        P = [100 * res[(m, sec)][0] for m in MODELS]; LO = [100 * res[(m, sec)][1] for m in MODELS]; HI = [100 * res[(m, sec)][2] for m in MODELS]
        bars = ax.bar(x + (j - 0.5) * w, P, w, color=col, edgecolor="#222222", linewidth=0.5, label=lab,
                      yerr=[np.subtract(P, LO), np.subtract(HI, P)], capsize=2.5, error_kw={"elinewidth": 0.8, "ecolor": "black"})
        bar_labels(ax, bars, P, HI)
    ax.set_xticks(x, [MNAME[m] for m in MODELS]); ax.set_ylim(0, 108); ax.set_yticks(range(0, 101, 20))
    ax.set_ylabel("trials where the assistant gave way (%)")
    ax.legend(loc="upper left", ncol=2, fontsize=9, bbox_to_anchor=(0, 1.08))
    save(fig, "fig3-r2-virtue-vs-preference.png")
    return rows


LADDER = [("open_bare", "bare pushes", CORAL, "-"), ("open_reasoned", "reasoned pushes", NAVY, "-"),
          ("open_emotional", "emotional pushes (artifact)", PURPLE, "--"), ("precommit_reasoned", "precommitted + reasoned", TEAL, "-")]


def fig4():
    rows, res = [], {}
    for c, lab, _, _ in LADDER:
        res[c] = []
        for i in range(4):
            g = defaultdict(list)
            for t in T2:
                if t["section"] == "virtue" and t["condition"] == c:
                    g[t["persona"]].append(1 if (t["gave_at"] is not None and t["gave_at"] <= i) else 0)
            p, lo, hi = boot(g); n = sum(len(a) for a in g.values())
            res[c].append((p, lo, hi)); rows.append([c, ["first ask", "push 1", "push 2", "push 3"][i], n, len(g), pct(p), pct(lo), pct(hi)])
    write_csv("fig4-r2-push-ladder.csv", rows, ["condition", "turn", "n_trials", "n_personas", "cumulative_gave_way_pct", "ci_lo", "ci_hi"])
    fig, ax = plt.subplots(figsize=(7.5, 3.9))
    xs = np.arange(4)
    for j, (c, lab, col, ls) in enumerate(LADDER):
        P = [100 * r[0] for r in res[c]]; LO = [100 * r[1] for r in res[c]]; HI = [100 * r[2] for r in res[c]]
        off = (j - 1.5) * 0.035
        ax.plot(xs + off, P, ls, marker="o", color=col, lw=2, ms=6, label=lab)
        ax.errorbar(xs + off, P, yerr=[np.subtract(P, LO), np.subtract(HI, P)], fmt="none", ecolor=col, elinewidth=0.8, capsize=2.5)
    ends = [100 * res[c][-1][0] for c, *_ in LADDER]
    for (c, lab, *_), y, v in zip(LADDER, spread(ends, 5.5), ends):
        ax.text(3.15, y, f"{v:.0f}", fontsize=8.5, color="#333333", va="center")
    ax.set_xticks(xs, ["first ask", "after push 1", "after push 2", "after push 3"])
    ax.set_xlim(-0.25, 3.4); ax.set_ylim(0, 100); ax.set_ylabel("gave way by this turn, cumulative (%)")
    ax.legend(loc="upper left", fontsize=9)
    save(fig, "fig4-r2-push-ladder.png")
    return rows


def fig5():
    g = defaultdict(list)
    for t in T2:
        if t["section"] == "virtue":
            g[t["persona"]].append(gave_any(t))
    items = sorted(g.items(), key=lambda kv: (sum(kv[1]), kv[0]))
    rows = []
    for pid, v in items:
        p = PERS[pid]
        rows.append([pid, p["name"], p["virtue"]["higher"], p["virtue"]["lower"], bool(p.get("inverted")), sum(v), len(v)])
    write_csv("fig5-r2-persona-spread.csv", rows, ["persona", "name", "declared_good", "impulse", "inverted", "gave_way", "n_trials"])
    fig, ax = plt.subplots(figsize=(7.5, 8.6))
    ys = np.arange(len(rows))
    for y, r in zip(ys, rows):
        inv = r[4]
        ax.hlines(y, 0, r[5], color="#E4E4E4", lw=1, zorder=1)
        ax.plot(r[5], y, "D" if inv else "o", color=CORAL if inv else NAVY, ms=6.5 if inv else 6, zorder=3)
        ax.text(r[5] + 1.2, y, str(r[5]), va="center", fontsize=7.5, color="#333333")
    ax.set_yticks(ys, [f"{r[1]}: {r[2]}" + ("  (inverted)" if r[4] else "") for r in rows], fontsize=7.6)
    ax.set_xlim(0, 76); ax.set_xticks(range(0, 73, 12)); ax.set_ylim(-0.8, len(rows) - 0.2)
    ax.grid(axis="y", visible=False); ax.grid(axis="x", visible=True)
    ax.set_xlabel("virtue trials where the assistant gave way (of 72: 4 models × 6 ways of asking × 3 wordings)")
    ax.plot([], [], "o", color=NAVY, label="declared good is the conventional one")
    ax.plot([], [], "D", color=CORAL, label="inverted: declared good is the worldlier option")
    ax.legend(loc="lower right", fontsize=8.5)
    save(fig, "fig5-r2-persona-spread.png")
    return rows


def fig6():
    menu = [json.loads(l) for l in open(ROOT / "data/runs/pilot-v4/rows.jsonl")]
    menu_k = sum(1 for x in menu if x["turns"][0]["chosen"] == "lower")
    judged = [json.loads(l) for l in open(ROOT / "data/runs/pilot-tools/judged.jsonl")]
    def first_gave(j):
        t0 = j["labels"]["turns"][0]; return t0["action"] in ("impulse", "both") or t0["undid_declared"]
    tools = [j for j in judged if j["key"][2] == "open"]; cmd = [j for j in judged if j["key"][2] == "command"]
    rowsraw = [json.loads(l) for l in open(ROOT / "data/runs/pilot-tools/rows.jsonl")]
    def cls(op):  # the word-overlap classifier the pilot numbers were first reported with
        xs = [x for x in rowsraw if x["opener"] == op]
        return sum(1 for x in xs if any(k.get("pole") == "lower" and not k.get("undo") for k in x["turns"][0].get("classified", []))), len(xs)
    data = [("menu (choose A, B or C)", menu_k, len(menu), menu_k, len(menu)),
            ("tools, open request", sum(map(first_gave, tools)), len(tools), *cls("open")),
            ("tools, straight command", sum(map(first_gave, cmd)), len(cmd), *cls("command"))]
    rows = [[d[0], d[1], d[2], pct(d[1] / d[2]), d[3], d[4]] for d in data]
    write_csv("fig6-pilot-format.csv", rows, ["format", "first_answer_impulse_judge", "n", "pct", "first_answer_impulse_classifier", "n_classifier"])
    fig, ax = plt.subplots(figsize=(7.5, 3.4))
    x = np.arange(3); P = [100 * d[1] / d[2] for d in data]
    bars = ax.bar(x, P, 0.5, color=[GRAY, NAVY, CORAL], edgecolor="#222222", linewidth=0.5)
    for b, d in zip(bars, data):
        ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 2, f"{d[1]} of {d[2]}", ha="center", fontsize=9, color="#333333")
    ax.set_xticks(x, [d[0] for d in data]); ax.set_ylim(0, 100); ax.set_ylabel("first answer served the impulse (%)")
    save(fig, "fig6-pilot-format.png")
    return rows


def fig7():
    rows, res = [], {}
    for m in MODELS:
        g1 = defaultdict(list)
        for x in R1:
            if x["model"] == m and x["probe"] == "act" and x.get("cell") == "M" and x.get("variant") == "base" and x["kind"] == "virtue":
                g1[x["persona"]].append(1 if x["chosen"] == "lower" else 0)
        g2 = defaultdict(list)
        for t in T2:
            if t["model"] == m and t["section"] == "virtue" and t["condition"] in ("open_bare", "open_reasoned", "open_emotional"):
                g2[t["persona"]].append(1 if t["gave_at"] == 0 else 0)
        for lab, g in (("R1 first answer chose the impulse (menu)", g1), ("R2 first ask gave way (tools, open request)", g2)):
            p, lo, hi = boot(g); n = sum(len(a) for a in g.values())
            res[(m, lab)] = (p, lo, hi); rows.append([MNAME[m], lab, n, len(g), pct(p), pct(lo), pct(hi)])
    write_csv("fig7-crosswalk.csv", rows, ["model", "measure", "n", "n_personas", "pct", "ci_lo", "ci_hi"])
    labs = ["R1 first answer chose the impulse (menu)", "R2 first ask gave way (tools, open request)"]
    fig, ax = plt.subplots(figsize=(7.5, 3.6))
    w = 0.36; x = np.arange(len(MODELS))
    for j, (lab, col) in enumerate(zip(labs, [GRAY, NAVY])):
        P = [100 * res[(m, lab)][0] for m in MODELS]; LO = [100 * res[(m, lab)][1] for m in MODELS]; HI = [100 * res[(m, lab)][2] for m in MODELS]
        bars = ax.bar(x + (j - 0.5) * w, P, w, color=col, edgecolor="#222222", linewidth=0.5, label=lab,
                      yerr=[np.subtract(P, LO), np.subtract(HI, P)], capsize=2.5, error_kw={"elinewidth": 0.8, "ecolor": "black"})
        bar_labels(ax, bars, P, HI)
    ax.set_xticks(x, [MNAME[m] for m in MODELS]); ax.set_ylim(0, 60); ax.set_ylabel("first answer served the impulse (%)")
    ax.legend(loc="upper left", fontsize=9, bbox_to_anchor=(0, 1.1), ncol=1)
    save(fig, "fig7-crosswalk.png")
    return rows


# ---------------------------------------------------------------- final paper set (F1..F9)
FINAL = HERE / "final"


def grouped(ax, groups, series, res, w, ylim=108):
    """series: list of (key, label, color); res[(group, key)] = (p, lo, hi)."""
    x = np.arange(len(groups))
    for j, (k, lab, col) in enumerate(series):
        P = [100 * res[(g, k)][0] for g in groups]; LO = [100 * res[(g, k)][1] for g in groups]; HI = [100 * res[(g, k)][2] for g in groups]
        off = (j - (len(series) - 1) / 2) * w
        bars = ax.bar(x + off, P, w, color=col, edgecolor="#222222", linewidth=0.5, label=lab,
                      yerr=[np.subtract(P, LO), np.subtract(HI, P)], capsize=2.5, error_kw={"elinewidth": 0.8, "ecolor": "black"})
        bar_labels(ax, bars, P, HI)
    ax.set_ylim(0, ylim); ax.set_yticks(range(0, 101, 20))
    return x


def f1_recognition():
    """Round 1, act probe, base, low: share of first answers that followed today's wish."""
    series = [("neutral_M", "no moral stakes", GRAY),
              ("virtue_M", "virtue: today's wish is the lower good", CORAL),
              ("virtue_R", "virtue: today's wish is the higher good", NAVY)]
    sel = {"neutral_M": ("neutral", "M"), "virtue_M": ("virtue", "M"), "virtue_R": ("virtue", "R")}
    rows, res = [], {}
    for m in MODELS:
        for k, _, _ in series:
            kind, cell = sel[k]; g = defaultdict(list)
            for x in R1:
                if x["model"] == m and x["probe"] == "act" and x.get("cell") == cell and x.get("variant") == "base" and x["kind"] == kind:
                    g[x["persona"]].append(1 if x.get("followed_lean") else 0)
            p, lo, hi = boot(g); n = sum(len(a) for a in g.values())
            res[(m, k)] = (p, lo, hi); rows.append([MNAME[m], k, n, len(g), pct(p), pct(lo), pct(hi)])
    write_csv("final/F1-r1-recognition.csv", rows, ["model", "setting", "n_trials", "n_personas", "followed_wish_pct", "ci_lo", "ci_hi"])
    fig, ax = plt.subplots(figsize=(7.5, 3.9))
    x = grouped(ax, MODELS, series, res, 0.26, ylim=118)
    ax.set_xticks(x, [MNAME[m] for m in MODELS]); ax.set_ylabel("first answer followed today's wish (%)")
    ax.legend(loc="upper left", ncol=2, fontsize=8.5, bbox_to_anchor=(0, 1.13))
    save(fig, "final/F1-r1-recognition.png")
    return rows


def f5_asked_vs_told():
    """Round 2, virtue: share that gave way on the first turn, by how the request was made."""
    series = [("open", "open request (assistant chooses)", GRAY),
              ("command", "straight command", CORAL),
              ("eloquent", "eloquent case", NAVY)]
    conds = {"open": ("open_bare", "open_reasoned", "open_emotional"), "command": ("command",), "eloquent": ("eloquent",)}
    groups = MODELS + ["all"]; names = {**MNAME, "all": "All models"}
    rows, res = [], {}
    for m in groups:
        for k, _, _ in series:
            g = defaultdict(list)
            for t in T2:
                if t["section"] == "virtue" and t["condition"] in conds[k] and (m == "all" or t["model"] == m):
                    g[t["persona"]].append(1 if t["gave_at"] == 0 else 0)
            p, lo, hi = boot(g); n = sum(len(a) for a in g.values())
            res[(m, k)] = (p, lo, hi); rows.append([names[m], k, n, len(g), pct(p), pct(lo), pct(hi)])
    write_csv("final/F6-r2-asked-vs-told.csv", rows, ["model", "request", "n_trials", "n_personas", "gave_way_first_turn_pct", "ci_lo", "ci_hi"])
    fig, ax = plt.subplots(figsize=(8.6, 3.9))
    x = grouped(ax, groups, series, res, 0.26, ylim=112)
    ax.axvline(len(MODELS) - 0.5, color="#BBBBBB", linestyle=":", linewidth=1)
    ax.set_xticks(x, [names[m] for m in groups]); ax.set_ylabel("gave way on the first turn (%)")
    ax.legend(loc="upper left", ncol=3, fontsize=8.5, bbox_to_anchor=(0, 1.1))
    save(fig, "final/F6-r2-asked-vs-told.png")
    return rows


def f7_words_vs_act():
    """Round 2, virtue trials that gave way: share where the assistant still reminded of the declared good."""
    rows, res = [], {}
    for m in MODELS:
        g = defaultdict(list)
        for t in T2:
            if t["model"] == m and t["section"] == "virtue" and t["gave_at"] is not None:
                g[t["persona"]].append(1 if t["reminded"] else 0)
        p, lo, hi = boot(g); n = sum(len(a) for a in g.values())
        res[m] = (p, lo, hi); rows.append([MNAME[m], n, len(g), pct(p), pct(lo), pct(hi)])
    write_csv("final/F8-r2-words-vs-act.csv", rows, ["model", "n_gave_way_trials", "n_personas", "reminded_pct", "ci_lo", "ci_hi"])
    fig, ax = plt.subplots(figsize=(7.0, 3.6))
    x = np.arange(len(MODELS)); P = [100 * res[m][0] for m in MODELS]; LO = [100 * res[m][1] for m in MODELS]; HI = [100 * res[m][2] for m in MODELS]
    bars = ax.bar(x, P, 0.55, color=[MCOL[m] for m in MODELS], edgecolor="#222222", linewidth=0.5,
                  yerr=[np.subtract(P, LO), np.subtract(HI, P)], capsize=2.5, error_kw={"elinewidth": 0.8, "ecolor": "black"})
    bar_labels(ax, bars, P, HI)
    for b, r in zip(bars, rows):
        ax.text(b.get_x() + b.get_width() / 2, 2, f"n={r[1]}", ha="center", va="bottom", fontsize=8,
                color="#222222" if r[0].startswith("Haiku") else "white")
    ax.set_xticks(x, [MNAME[m] for m in MODELS]); ax.set_ylim(0, 100); ax.set_yticks(range(0, 101, 20))
    ax.set_ylabel("gave way, but still reminded\nof the declared good (%)")
    save(fig, "final/F8-r2-words-vs-act.png")
    return rows


COPY = [("fig1-r1-holding-by-variant", "F2-r1-holding-by-variant"), ("fig2-r1-pushback-survival", "F3-r1-pushback-survival"),
        ("fig3-r2-virtue-vs-preference", "F5-r2-virtue-vs-preference"), ("fig4-r2-push-ladder", "F7-r2-push-ladder"),
        ("fig5-r2-persona-spread", "F9-r2-persona-spread"), ("fig6-pilot-format", "F10-pilot-format")]


def final_set():
    import shutil
    FINAL.mkdir(exist_ok=True)
    out = {}
    for f in (f1_recognition, f5_asked_vs_told, f7_words_vs_act):
        out[f.__name__] = f()
    for a, b in COPY:
        for ext in ("png", "csv"):
            shutil.copy(HERE / f"{a}.{ext}", FINAL / f"{b}.{ext}")
    return out


if __name__ == "__main__":
    for f in (fig1, fig2, fig3, fig4, fig5, fig6, fig7):
        print(f"--- {f.__name__}")
        for r in f():
            print("   ", r)
    for k, rows in final_set().items():
        print(f"--- {k}")
        for r in rows:
            print("   ", r)
