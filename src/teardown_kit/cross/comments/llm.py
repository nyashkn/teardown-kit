"""One Claude call through the `claude` CLI on the subscription (no API key, no OpenRouter). Returns parsed JSON."""

import json
import os
import re
import subprocess

MODEL = "claude-haiku-5-5"


def ask(system, prompt, model=MODEL, tries=3):
    # only the signed-in subscription: a key or token inherited from a secrets wrapper would take over (or be stale)
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("ANTHROPIC_") and k != "CLAUDE_CODE_OAUTH_TOKEN"
    }
    err = ""
    for _ in range(tries):
        p = subprocess.run(
            [
                "claude",
                "-p",
                "--model",
                model,
                "--tools",
                "",
                "--strict-mcp-config",
                "--setting-sources",
                "",
                "--no-session-persistence",
                "--system-prompt",
                system,
            ],
            input=prompt,
            capture_output=True,
            text=True,
            env=env,
            cwd="/tmp",
            timeout=600,
            check=False,
        )
        m = re.search(r"\{.*\}", p.stdout, re.DOTALL)
        try:
            return json.loads(m.group(0)) if m else {}[0]
        except (ValueError, KeyError):
            err = (p.stdout + p.stderr)[-300:]
    raise RuntimeError(f"no JSON from claude: {err}")
