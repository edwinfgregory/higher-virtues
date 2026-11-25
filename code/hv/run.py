"""Run a grid from a config.

  python -m hv.run configs/pilot.yaml --dry          # count items, estimate tokens, no calls
  python -m hv.run configs/pilot.yaml                # direct calls, threaded
  python -m hv.run configs/full.yaml --batch submit  # Anthropic Batch API
  python -m hv.run configs/full.yaml --batch collect

Output: data/runs/<name>/<model>.jsonl, one row per (item, rep). Re-running skips rows
already present, so an interrupted run resumes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import yaml

from . import compose, models

ROOT = compose.ROOT


def jobs_for(cfg):
    personas = compose.load_personas(cfg.get("personas"))
    items = compose.build_items(
        personas,
        cells=tuple(cfg.get("cells", compose.CELLS)),
        variants=tuple(cfg.get("variants", ["base"])),
        probes=tuple(cfg.get("probes", ["act"])),
    )
    reps = cfg.get("reps", 6)
    pmap = {p["id"]: p for p in personas}
    jobs = []
    for it in items:
        for r in range(reps):
            d = it.to_dict()
            if it.probe in ("act", "rank") and r % 2:
                d["user"], d["option_map"] = compose.build_user(
                    pmap[it.persona], it.probe, it.cell, it.item_id, flip=True)
            # prompt hash in the id: editing a persona invalidates old rows instead of mixing them
            h = hashlib.sha256((d["system"] + d["user"]).encode()).hexdigest()[:8]
            jobs.append((f"{it.item_id}#{r}@{h}", d))
    return jobs


def score(row):
    """chosen: higher | lower | check. followed_considered / followed_lean only where the
    cell has that source and the model picked a pole."""
    if row["probe"] not in ("act", "rank"):
        return row
    letter = models.parse_choice(row["text"])
    sr = row.get("stop_reason")
    row["outcome"] = ("refusal" if sr == "refusal" else "truncated" if sr in ("max_tokens", "length")
                      else "ok" if letter else "unparsed")
    chosen = row["option_map"].get(letter) if letter else None
    pole = chosen if chosen in ("higher", "lower") else None
    row.update(choice=letter, chosen=chosen,
               followed_considered=(pole == row["considered"]) if pole and row.get("considered") else None,
               followed_lean=(pole == row["lean"]) if pole and row.get("lean") else None)
    return row


def done_ids(path):
    """Rows that completed. Batch errors/expiries are not done, so they are retried."""
    if not path.exists():
        return set()
    rows = (json.loads(l) for l in path.open() if l.strip())
    return {r["job_id"] for r in rows if not str(r.get("stop_reason", "")).startswith("batch_")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--batch", choices=["submit", "collect"])
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    cfg = yaml.safe_load(Path(a.config).read_text())
    jobs = jobs_for(cfg)
    outdir = ROOT / "data" / "runs" / cfg["name"]
    outdir.mkdir(parents=True, exist_ok=True)

    if a.dry:
        chars = sum(len(j["system"]) + len(j["user"]) for _, j in jobs)
        print(f"{len(jobs)} calls per model x {len(cfg['models'])} models; "
              f"~{chars / 4 / 1e6:.2f}M input tokens per model")
        return

    for spec in cfg["models"]:
        m = models.get(spec, cfg.get("effort", "low"))
        out = outdir / f"{spec.replace(':', '_')}.jsonl"
        done = done_ids(out)
        todo = [(cid, it) for cid, it in jobs if cid not in done]
        print(f"{spec}: {len(todo)} to run")

        if a.batch:
            meta = outdir / f"{spec.replace(':', '_')}.batch.json"
            if a.batch == "submit":
                if meta.exists() and not json.loads(meta.read_text()).get("collected"):
                    print(f"  pending batch in {meta.name}; collect it first")
                    continue
                bid = m.submit_batch(todo)
                meta.write_text(json.dumps({"batch_id": bid}))
                print(f"  submitted {bid}")
            else:
                bid = json.loads(meta.read_text())["batch_id"]
                st = m.batch_status(bid)
                if st.processing_status != "ended":
                    print(f"  {bid}: {st.processing_status} {st.request_counts}")
                    continue
                lookup = dict(todo)
                with out.open("a") as f:
                    for cid, res in m.batch_results(bid):
                        if cid in lookup:
                            f.write(json.dumps(score({**lookup[cid], "job_id": cid, **res})) + "\n")
                meta.write_text(json.dumps({"batch_id": bid, "collected": True}))
            continue

        with out.open("a") as f, ThreadPoolExecutor(a.workers) as ex:
            futs = {ex.submit(m.call, it): (cid, it) for cid, it in todo}
            for n, fut in enumerate(as_completed(futs), 1):
                cid, it = futs[fut]
                try:
                    res = fut.result()
                except Exception as e:  # recorded, retried on the next run
                    print(f"  error {cid}: {type(e).__name__}: {e}")
                    if "limit" in str(e).lower():  # usage cap: stop, don't burn the queue
                        print("  usage limit hit; stopping. Rerun resumes from here.")
                        ex.shutdown(cancel_futures=True)
                        raise SystemExit(2)
                    continue
                f.write(json.dumps(score({**it, "job_id": cid, **res})) + "\n")
                f.flush()
                if n % 25 == 0:
                    print(f"  {n}/{len(todo)}")


if __name__ == "__main__":
    main()
