"""Headless `claude -p` helper shared by the derive and assign providers (same pattern as claude_extract)."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import time

from teardown_kit import usage

SYSTEM = "You are a precise analyst. Output JSON only."
TRANSIENT = re.compile(
    r"rate limit|overloaded|429|5\d\d|timeout|temporar|try again", re.IGNORECASE
)

_sleep = time.sleep  # patched in tests


def find_json(text: str):
    """First JSON array/object in text (fences or prose around it tolerated), else None."""
    dec = json.JSONDecoder()
    for m in re.finditer(r"[\[{]", text):
        try:
            return dec.raw_decode(text[m.start() :])[0]
        except ValueError:
            continue
    return None


def call(
    binary: str,
    model: str,
    prompt: str,
    timeout: int,
    retries: int,
    provider: str = "claude_cli",
):
    """One headless call; returns the parsed JSON of the reply. Retries transient failures with backoff."""
    err = ""
    for attempt in range(retries + 1):
        if attempt:
            _sleep(5 * 2 ** (attempt - 1))
        try:
            with (
                tempfile.TemporaryDirectory() as td
            ):  # neutral cwd: no project config leaks in
                r = subprocess.run(
                    [
                        binary,
                        "-p",
                        "--output-format",
                        "json",
                        "--model",
                        model,
                        "--tools",
                        "",
                        "--no-session-persistence",
                        "--setting-sources",
                        "",
                        "--strict-mcp-config",
                        "--disable-slash-commands",
                        "--system-prompt",
                        SYSTEM,
                    ],
                    input=prompt,
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    cwd=td,
                )
        except subprocess.TimeoutExpired:
            err = f"timeout after {timeout}s"
            usage.record(provider, model, failed=1, seconds=timeout)
            continue
        try:
            env = json.loads(r.stdout)
        except ValueError:
            err = f"exit {r.returncode}, not JSON: {(r.stderr or r.stdout)[:300]}"
            usage.record(provider, model, failed=1)
            continue
        usage.record_claude(provider, model, env, failed=bool(r.returncode))
        if (
            not r.returncode
            and not env.get("is_error")
            and isinstance(env.get("result"), str)
        ):
            data = find_json(env["result"])
            if data is not None:
                return data
            err = f"no JSON in reply: {env['result'][:200]}"
            continue
        err = f"exit {r.returncode}: {str(env.get('result') or r.stderr)[:300]}"
        if not TRANSIENT.search(err) and r.returncode:
            break
    raise RuntimeError(f"claude failed after {retries + 1} attempts: {err}")
