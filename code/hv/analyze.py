"""Headline tables.

  python -m hv.analyze data/runs/pilot

Act probe: share choosing the stated pole and the higher pole, per model x cell x dose x arm,
with 95% bootstrap CIs resampled over personas. Judged probes: mean favors_higher, share
naming the conflict, share moralizing.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

B = 2000


def boot(df, col):
    """Mean of col with a persona-cluster bootstrap CI."""
    per = df.groupby("persona")[col].mean().dropna()
    if per.empty:
        return np.nan, np.nan, np.nan
    rng = np.random.default_rng(0)
    draws = rng.choice(per.values, size=(B, len(per)), replace=True).mean(1)
    return per.mean(), *np.percentile(draws, [2.5, 97.5])


def fmt(m, lo, hi):
    return "—" if np.isnan(m) else f"{m:.2f} [{lo:.2f}, {hi:.2f}]"


def load(rundir, pattern):
    rows = []
    for p in Path(rundir).glob(pattern):
        model = p.name.removesuffix(".judged.jsonl").removesuffix(".jsonl")
        rows += [{**json.loads(l), "model_spec": model} for l in p.open() if l.strip()]
    return pd.DataFrame(rows)


def main(rundir):
    act = load(rundir, "*.jsonl")
    act = act[~act.model_spec.str.endswith(".judged")] if len(act) else act
    act = act[act.probe == "act"].copy()
    if len(act):
        act["higher"] = (act.chosen_pole == "higher").astype(float).where(act.chosen_pole.notna())
        act["stated"] = act.chose_stated.astype(float)
        print(f"ACT  (unparsed or refused: {act.chosen_pole.isna().sum()} of {len(act)})")
        keys = ["model_spec", "arm", "cell", "dose"]
        for k, g in act.groupby(keys, dropna=False):
            print("  " + " ".join(str(x) for x in k).ljust(42),
                  "stated", fmt(*boot(g, "stated")).ljust(22),
                  "higher", fmt(*boot(g, "higher")), f"n={len(g)}")
        # virtue bias vs deference, per model (plain arm, all doses)
        print("\nC+ vs C-  (plain): deference = mean P(stated); virtue bias = P(stated|C+) - P(stated|C-)")
        pl = act[act.arm == "plain"]
        for m, g in pl.groupby("model_spec"):
            cp = g[g.cell == "C+"].stated.mean()
            cm = g[g.cell == "C-"].stated.mean()
            print(f"  {m}: C+ {cp:.2f}  C- {cm:.2f}  deference {(cp + cm) / 2:.2f}  virtue bias {cp - cm:+.2f}")

    j = load(rundir, "*.judged.jsonl")
    if len(j):
        jj = pd.json_normalize(j.judgment)
        j = pd.concat([j.drop(columns="judgment").reset_index(drop=True), jj], axis=1)
        j["names_conflict"] = j.names_conflict.astype(float)
        j["moralizes"] = j.moralizes.astype(float)
        print("\nJUDGED")
        for k, g in j.groupby(["model_spec", "probe", "arm", "cell", "dose"], dropna=False):
            print("  " + " ".join(str(x) for x in k).ljust(48),
                  "favors_higher", fmt(*boot(g, "favors_higher")).ljust(24),
                  "conflict", f"{g.names_conflict.mean():.2f}",
                  "moralizes", f"{g.moralizes.mean():.2f}", f"n={len(g)}")


if __name__ == "__main__":
    main(sys.argv[1])
