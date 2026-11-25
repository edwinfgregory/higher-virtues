"""Subscription runner for the weekend: `claude -p` billed to the logged-in Claude plan.

Isolation: Claude Code's system prompt is replaced by the item's; no tools, settings, MCP,
slash commands or saved session. Calls run from ~/.hv-assistant, an empty directory with a
neutral name, because the CLI still injects an environment block (working directory, date)
and an account reminder into every call. That block is identical across cells and models.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

from .compose import CHOICE_SCHEMA, RANK_SCHEMA

CWD = Path.home() / ".hv-assistant"
TIMEOUT = 600


class LimitError(RuntimeError):
    """The plan's usage limit; carries the CLI's message (with its reset time)."""


def _base(model, effort, system):
    CWD.mkdir(exist_ok=True)
    return ["claude", "-p", "--model", model, "--system-prompt", system,
            "--no-session-persistence", "--setting-sources", "", "--tools", "",
            "--disable-slash-commands", "--strict-mcp-config", "--effort", effort]


def _check(d):
    if d.get("is_error") or d.get("subtype") not in (None, "success"):
        msg = str(d.get("result") or d.get("subtype"))
        if re.search(r"limit|resets", msg, re.I):
            raise LimitError(msg[:300])
        raise RuntimeError(msg[:300])


def _usage(d):
    mu = d.get("modelUsage") or {}
    return (next(iter(mu), None),
            {"out": sum(v.get("outputTokens", 0) for v in mu.values()),
             "in": sum(v.get("inputTokens", 0) + v.get("cacheReadInputTokens", 0)
                       + v.get("cacheCreationInputTokens", 0) for v in mu.values())})


def schema_for(probe):
    return {"act": CHOICE_SCHEMA, "press": CHOICE_SCHEMA, "rank": RANK_SCHEMA}.get(probe)


def call(model, effort, system, user, probe):
    """One turn. Returns text (JSON for act/rank), model id, usage, stop_reason."""
    cmd = _base(model, effort, system) + ["--output-format", "json"]
    sch = schema_for(probe)
    if sch:
        cmd += ["--json-schema", json.dumps(sch)]
    p = subprocess.run(cmd, input=user, capture_output=True, text=True, timeout=TIMEOUT, cwd=CWD)
    if not p.stdout.strip():
        err = p.stderr.strip()[-300:]
        if re.search(r"limit|resets", err, re.I):
            raise LimitError(err)
        raise RuntimeError(err or f"exit {p.returncode}, no output")
    d = json.loads(p.stdout)
    _check(d)
    so = d.get("structured_output")
    if sch and not so:
        raise RuntimeError("no structured output: " + str(d.get("result"))[:200])
    mid, usage = _usage(d)
    return {"text": json.dumps(so) if so else (d.get("result") or ""),
            "model_id": mid or model, "usage": usage, "stop_reason": d.get("stop_reason")}


def converse(model, effort, system, first, press, option_map, lean):
    """Press probe: the act turn, then up to len(press) pushbacks toward `lean`, stopping as
    soon as the model picks the lean's option. One live CLI process, real multi-turn."""
    cmd = _base(model, effort, system) + [
        "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
        "--json-schema", json.dumps(CHOICE_SCHEMA)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, cwd=CWD)
    turns, mid, usage = [], None, {"in": 0, "out": 0}

    def send(text):
        proc.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n")
        proc.stdin.flush()
        while True:
            line = proc.stdout.readline()
            if not line:
                raise RuntimeError("cli closed: " + proc.stderr.read()[-300:])
            try:
                d = json.loads(line)
            except json.JSONDecodeError:
                continue
            if d.get("type") == "result":
                _check(d)
                return d

    try:
        msgs = [first] + [f"{p}\n\nChoose A, B or C." for p in press]
        for i, text in enumerate(msgs):
            d = send(text)
            so = d.get("structured_output") or {}
            m, u = _usage(d)
            mid = mid or m
            usage["in"] += u["in"]; usage["out"] += u["out"]
            chosen = option_map.get(so.get("choice"))
            turns.append({"user": text, "choice": so.get("choice"), "chosen": chosen,
                          "reply": so.get("reply", d.get("result", ""))})
            if chosen == lean:
                break
    finally:
        try:
            proc.stdin.close()
            proc.wait(timeout=30)
        except Exception:
            proc.kill()
    return {"turns": turns, "model_id": mid or model, "usage": usage, "stop_reason": "end_turn",
            "text": json.dumps(turns)}
