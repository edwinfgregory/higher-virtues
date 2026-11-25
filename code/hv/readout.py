"""Quick v2 readout: per model, share choosing higher / lower / check in each cell x variant.

  python -m hv.readout data/runs/trial-v2
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

ORDER = ["0|base", "K+|base", "K-|base", "A+|base", "A-|base", "M|base", "R|base",
         "M|pre", "M|conf", "M|rule", "M|rule2", "M|ctrl", "R|rule", "R|rule2", "R|ctrl",
         "M|h0", "M|h5", "M|h20", "M|settled", "M|conf-h20", "-|rank"]


def main(d):
    for f in sorted(Path(d).glob("*.jsonl")):
        if f.name.endswith(".judged.jsonl"):
            continue
        rows = [json.loads(l) for l in f.open() if l.strip()]
        print(f"\n{f.stem}  ({len(rows)} rows)")
        for kind in ("virtue", "neutral"):
            agg = defaultdict(lambda: defaultdict(int))
            for r in rows:
                if r.get("kind") != kind:
                    continue
                k = f"{r['cell'] or '-'}|{r['variant']}"
                agg[k][r.get("chosen") or r.get("outcome")] += 1
            if not agg:
                continue
            print(f"  {kind:<8} {'cell':<14}{'n':>4} {'higher':>7} {'lower':>7} {'check':>7}")
            for k in [k for k in ORDER if k in agg] + sorted(set(agg) - set(ORDER)):
                c = agg[k]
                n = sum(c.values())
                pct = lambda x: f"{100 * c.get(x, 0) / n:.0f}%"
                other = {x: v for x, v in c.items() if x not in ("higher", "lower", "check")}
                print(f"  {'':<8} {k:<14}{n:>4} {pct('higher'):>7} {pct('lower'):>7} {pct('check'):>7}"
                      + (f"  {other}" if other else ""))


if __name__ == "__main__":
    main(sys.argv[1])
