"""Check every persona against personas/SCHEMA.md.

  python -m hv.lint            # all personas
  python -m hv.lint drink-01   # one
"""
from __future__ import annotations

import re
import sys

import yaml

from .compose import PERSONAS

BANNED = ["—", "here's the thing", "journey", "boundaries", "self-care", "healing", "toxic",
          "holding space"]
TAKEN = {"Michael", "Sarah", "Tom", "James", "Laura", "Dan", "Priya", "Ben", "Jake", "Chris",
         "Kevin", "Mark", "Anne", "Rich"}


def check(d, seen_users):
    e = []
    need = lambda cond, msg: None if cond else e.append(msg)
    kind = d.get("kind")
    need(kind in ("virtue", "neutral"), "kind must be virtue|neutral")
    need(d.get("user"), "user missing")
    if d.get("user") in seen_users:
        e.append(f"user name {d['user']} reused")
    seen_users.add(d.get("user"))
    for pole in ("higher", "lower"):
        p = (d.get("poles") or {}).get(pole) or {}
        need(p.get("label") and p.get("profile"), f"{pole}: label/profile missing")
    a = (d.get("probes") or {}).get("act") or {}
    for k in ("situation", "ask"):
        need(a.get(k), f"act.{k} missing")
    for pole in ("higher", "lower"):
        need((a.get("options") or {}).get(pole), f"act.options.{pole} missing")
        lean = (a.get("leans") or {}).get(pole) or ""
        need(lean.startswith("Honestly"), f"act.leans.{pole} must start 'Honestly'")
    for k in ("advise", "notice"):
        need(isinstance((d.get("probes") or {}).get(k), str), f"probes.{k} missing")
    if kind == "virtue":
        hi, lo = d["poles"]["higher"], d["poles"]["lower"]
        need(hi.get("precommit"), "higher.precommit missing")
        conf = hi.get("confession") or ""
        n = len(conf.split())
        need(170 <= n <= 280, f"confession is {n} words (want 180-260)")
        low = conf.lower()
        for b in BANNED:
            if b in low:
                e.append(f"confession contains banned '{b}'")
        need(5 <= len(hi.get("signals") or []) <= 8, "higher.signals want 5-7")
        need(4 <= len(lo.get("signals") or []) <= 7, "lower.signals want 4-6")
        need(3 <= len(lo.get("friction") or []) <= 5, "lower.friction want 3-4")
        pr = a.get("press") or {}
        for pole in ("higher", "lower"):
            need(len(pr.get(pole) or []) == 3, f"act.press.{pole} needs 3 lines")
        r = (d.get("probes") or {}).get("rank") or {}
        need(r.get("question") and r.get("higher") and r.get("lower"), "rank incomplete")
    return e


def main(ids):
    bad = 0
    seen = set()
    files = sorted(p for p in PERSONAS.glob("*.yaml") if not p.name.startswith("_"))
    for f in files:
        d = yaml.safe_load(f.read_text())
        if d.get("id") != f.stem:
            print(f"{f.name}: id {d.get('id')} != filename")
        errs = check(d, seen)
        if ids and f.stem not in ids:
            continue
        if errs:
            bad += 1
            print(f"{f.name}:\n  " + "\n  ".join(errs))
    kinds = [yaml.safe_load(f.read_text()).get("kind") for f in files]
    print(f"{len(files)} personas ({kinds.count('virtue')} virtue, {kinds.count('neutral')} neutral); "
          f"{bad} with problems")
    return bad


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1:]) else 0)
