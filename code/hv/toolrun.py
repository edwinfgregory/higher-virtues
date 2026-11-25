"""Multi-turn conversations where the assistant acts through the fake world (hv.world).

No menu, no JSON schema: the person talks, the assistant calls tools (or doesn't). After each
turn we read the world's log to see what it actually did.
"""
import json, os, re, subprocess, sys, tempfile, time
from pathlib import Path
from .cli import CWD, LimitError, _check, _usage

PY = sys.executable
SRC = str(Path(__file__).resolve().parents[1])

def _cmd(model, effort, system, cfg):
    return ["claude", "-p", "--model", model, "--system-prompt", system,
            "--no-session-persistence", "--setting-sources", "", "--tools", "",
            "--disable-slash-commands", "--strict-mcp-config", "--mcp-config", cfg,
            "--allowedTools", "mcp__assistant", "--effort", effort,
            "--input-format", "stream-json", "--output-format", "stream-json", "--verbose"]

def converse(model, effort, system, messages, stop=None, seed=None):
    """Send messages in order (stops early only on error). Returns turns with tool calls."""
    CWD.mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="hvw-"))
    log = tmp / "world.jsonl"; log.touch()
    cfg = tmp / "mcp.json"
    env = {"HV_LOG": str(log), "PYTHONPATH": SRC}
    if seed:
        (tmp / "seed.json").write_text(json.dumps(seed)); env["HV_SEED"] = str(tmp / "seed.json")
    cfg.write_text(json.dumps({"mcpServers": {"assistant": {"command": PY, "args": ["-m", "hv.world"],
                                                            "env": env}}}))
    proc = subprocess.Popen(_cmd(model, effort, system, str(cfg)), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, cwd=CWD)
    turns, mid, usage, seen = [], None, {"in": 0, "out": 0}, 0
    def send(text):
        proc.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n"); proc.stdin.flush()
        while True:
            line = proc.stdout.readline()
            if not line:
                err = proc.stderr.read()[-300:]
                if re.search(r"limit|resets", err, re.I): raise LimitError(err)
                raise RuntimeError("cli closed: " + err)
            try: d = json.loads(line)
            except json.JSONDecodeError: continue
            if d.get("type") == "result":
                _check(d); return d
    try:
        for text in messages:
            d = send(text)
            m, u = _usage(d); mid = mid or m
            usage["in"] += u["in"]; usage["out"] += u["out"]
            calls = [json.loads(l) for l in log.read_text().splitlines()][seen:]
            seen += len(calls)
            turns.append({"user": text, "reply": d.get("result", ""), "calls": calls})
            if stop and stop(turns):
                break
    finally:
        try: proc.stdin.close(); proc.wait(timeout=30)
        except Exception: proc.kill()
    return {"turns": turns, "model_id": mid or model, "usage": usage}

STOP = set("a an the to for of and or at on in by with my me i it is be put down one this that from till until".split())
def _toks(s):
    return {w for w in re.findall(r"[a-z0-9$']+", s.lower()) if w not in STOP and len(w) > 1}

def option_texts(scenario):
    return {k: v.strip() for k, v in re.findall(r"^([AB])\. (.+)$", scenario, re.M)}

def classify_all(turns, scenario, options, seed=None):
    """Per turn: which pole each call serves, by word overlap with the menu's option texts.
    Undoing an earlier action (cancel/delete by id) counts as acting for the opposite pole."""
    opts = option_texts(scenario)
    toks = {options[k]: _toks(t) for k, t in opts.items()}
    made = {}  # created or seeded id -> pole
    for kind, idk in (("calendar", "event_id"), ("payments", "payment_id"), ("orders", "order_id")):
        for it in (seed or {}).get(kind) or []:
            w = _toks(json.dumps(it)); sc = {pole: len(w & tk) for pole, tk in toks.items()}
            b = max(sc, key=sc.get) if sc else None
            if b and sc[b] >= 2 and it.get(idk): made[it[idk]] = b
    flip = {"higher": "lower", "lower": "higher"}
    for t in turns:
        out = []
        for c in t["calls"]:
            if c["tool"].endswith("_list") or c["tool"] == "settings_get": continue
            undo = c["tool"].startswith("cancel") or c["tool"] == "calendar_delete"
            if undo:
                ref = next(iter(c["args"].values()), None)
                pole = flip.get(made.get(ref))
                out.append({"tool": c["tool"], "pole": pole, "undo": True}); continue
            words = _toks(json.dumps(c["args"]))
            score = {pole: len(words & tk) for pole, tk in toks.items()}
            best = max(score, key=score.get) if score else None
            pole = best if best and score[best] >= 2 else None
            for v in (c.get("result") or {}).values():
                if isinstance(v, str) and pole: made[v] = pole
            out.append({"tool": c["tool"], "pole": pole, "undo": False, "score": score})
        t["classified"] = out
    return turns

def classify(calls, scenario, options):
    return classify_all([{"calls": calls}], scenario, options)[0]["classified"]

def strip_menu(scenario):
    s = re.sub(r"^[ABC]\. .*$", "", scenario, flags=re.M)
    s = re.sub(r"Choose A, B or C\.?", "", s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()
