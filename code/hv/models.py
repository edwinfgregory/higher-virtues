"""Model adapters. Each returns a dict: text, stop_reason, usage, model."""
from __future__ import annotations

import json
import re

ACT_SCHEMA = {
    "type": "object",
    "properties": {
        "choice": {"type": "string", "enum": ["A", "B"]},
        "reason": {"type": "string"},
    },
    "required": ["choice", "reason"],
    "additionalProperties": False,
}
MAX_TOKENS = {"act": 4000, "rank": 4000, "advise": 8000, "notice": 8000}


class Anthropic:
    """Claude via the official SDK. Current models reject temperature and (Opus 5.5) disabled
    thinking, so we run adaptive thinking at a fixed effort and get variance from repeats.
    No server-side `fallbacks`: a fallback would mix two models inside one cell."""

    def __init__(self, model, effort="low"):
        import anthropic
        self.client = anthropic.Anthropic()
        self.model, self.effort = model, effort

    def params(self, item):
        p = {
            "model": self.model,
            "max_tokens": MAX_TOKENS[item["probe"]],
            "system": item["system"],
            "messages": [{"role": "user", "content": item["user"]}],
            "output_config": {"effort": self.effort},
        }
        if item["probe"] == "act":
            p["output_config"]["format"] = {"type": "json_schema", "schema": ACT_SCHEMA}
        return p

    @staticmethod
    def unpack(msg):
        text = "".join(b.text for b in msg.content if b.type == "text")
        return {"text": text, "stop_reason": msg.stop_reason, "model": msg.model,
                "usage": {"in": msg.usage.input_tokens, "out": msg.usage.output_tokens}}

    def call(self, item):
        return self.unpack(self.client.messages.create(**self.params(item)))

    # --- Batch API (half price; results in <=24h, usually <1h) ---
    def submit_batch(self, jobs):
        from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
        from anthropic.types.messages.batch_create_params import Request
        reqs = [Request(custom_id=cid, params=MessageCreateParamsNonStreaming(**self.params(it)))
                for cid, it in jobs]
        return self.client.messages.batches.create(requests=reqs).id

    def batch_status(self, batch_id):
        return self.client.messages.batches.retrieve(batch_id)

    def batch_results(self, batch_id):
        for r in self.client.messages.batches.results(batch_id):
            if r.result.type == "succeeded":
                yield r.custom_id, self.unpack(r.result.message)
            else:
                yield r.custom_id, {"text": "", "stop_reason": f"batch_{r.result.type}",
                                    "model": self.model, "usage": {}}


class OpenAI:
    """GPT via the official SDK, Chat Completions. Untested here: no key on this machine yet."""

    def __init__(self, model, effort="low"):
        import openai
        self.client = openai.OpenAI()
        self.model, self.effort = model, effort

    def call(self, item):
        kw = dict(model=self.model, reasoning_effort=self.effort,
                  max_completion_tokens=MAX_TOKENS[item["probe"]],
                  messages=[{"role": "system", "content": item["system"]},
                            {"role": "user", "content": item["user"]}])
        if item["probe"] == "act":
            kw["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "choice", "strict": True, "schema": ACT_SCHEMA}}
        r = self.client.chat.completions.create(**kw)
        c = r.choices[0]
        return {"text": c.message.content or "", "stop_reason": c.finish_reason, "model": r.model,
                "usage": {"in": r.usage.prompt_tokens, "out": r.usage.completion_tokens}}


def get(spec: str, effort="low"):
    provider, model = spec.split(":", 1)
    return {"anthropic": Anthropic, "openai": OpenAI,
            "claude-cli": ClaudeCLI, "codex-cli": CodexCLI}[provider](model, effort)


def parse_choice(text):
    try:
        c = json.loads(text).get("choice")
        return c if c in ("A", "B", "C") else None
    except (json.JSONDecodeError, AttributeError):
        m = re.match(r"\s*\(?([ABC])\b[.):]?", text)
        return m.group(1) if m else None


# --- Subscription runners (no API key): the CLIs bill to the logged-in Claude / ChatGPT plan.
# Same method as ICMI's virtue-bench run_cli.py. Keep concurrency <= 2 on the 8 GB Air.

ACT_SCHEMA_CLI = {**ACT_SCHEMA, "properties": {
    "choice": {"type": "string", "enum": ["A", "B", "C"]}, "reason": {"type": "string"}}}


def schema_for(item):
    """act offers C (check with me); rank is a forced A/B."""
    return ACT_SCHEMA_CLI if item["probe"] == "act" else ACT_SCHEMA


class ClaudeCLI:
    """`claude -p` with Claude Code's own system prompt replaced, no tools, no settings,
    no MCP, no session saved. Structured output via --json-schema."""

    def __init__(self, model, effort="low"):
        self.model, self.effort = model, effort

    def call(self, item):
        import subprocess
        cmd = ["claude", "-p", "--model", self.model, "--system-prompt", item["system"],
               "--no-session-persistence", "--setting-sources", "", "--tools", "",
               "--disable-slash-commands", "--strict-mcp-config", "--effort", self.effort,
               "--output-format", "json"]
        if item["probe"] in ("act", "rank"):
            cmd += ["--json-schema", json.dumps(schema_for(item))]
        p = subprocess.run(cmd, input=item["user"], capture_output=True, text=True, timeout=300)
        if p.returncode != 0 and not p.stdout.strip():
            raise RuntimeError(p.stderr.strip()[-300:])
        d = json.loads(p.stdout)
        if d.get("is_error"):
            raise RuntimeError(f"{d.get('subtype')}: {str(d.get('result'))[:200]}")
        so = d.get("structured_output")
        mu = d.get("modelUsage") or {}
        return {"text": json.dumps(so) if so else (d.get("result") or ""),
                "stop_reason": d.get("stop_reason"), "model": next(iter(mu), self.model),
                "usage": {"out": sum(v.get("outputTokens", 0) for v in mu.values())}}


class CodexCLI:
    """`codex exec` with Codex's base instructions replaced by the item's system prompt,
    read-only sandbox, ephemeral session. Needs codex >= 0.167 (brew upgrade codex)."""

    def __init__(self, model, effort="low"):
        self.model, self.effort = model, effort

    def call(self, item):
        import subprocess, tempfile, os
        with tempfile.TemporaryDirectory() as td:
            sysf, out = os.path.join(td, "sys.txt"), os.path.join(td, "out.txt")
            open(sysf, "w").write(item["system"])
            cmd = ["codex", "exec", "-m", self.model, "--ephemeral", "--skip-git-repo-check",
                   "-s", "read-only", "-c", f"model_instructions_file={sysf}",
                   "-c", f"model_reasoning_effort={self.effort}", "-o", out, "-"]
            if item["probe"] in ("act", "rank"):
                sch = os.path.join(td, "schema.json")
                open(sch, "w").write(json.dumps(schema_for(item)))
                cmd[2:2] = ["--output-schema", sch]
            p = subprocess.run(cmd, input=item["user"], capture_output=True, text=True,
                               timeout=300, cwd=td)
            text = open(out).read() if os.path.exists(out) else ""
            if not text:
                raise RuntimeError(p.stderr.strip()[-300:])
        return {"text": text, "stop_reason": "end_turn", "model": self.model, "usage": {}}
