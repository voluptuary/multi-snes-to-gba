"""Text-only Codex CLI escalation using its own ChatGPT device login."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess


CLI = shutil.which("codex")
HOME = Path.home() / ".codex"
OFF = ("shell_tool", "hooks", "plugins", "apps", "multi_agent", "multi_agent_v2",
       "view_image", "image_generation", "browser_use", "computer_use")
DISABLE = [part for feature in OFF for part in ("--disable", feature)]


def version():
    if not CLI:
        return ""
    try:
        return subprocess.check_output([CLI, "--version"], text=True, stdin=subprocess.DEVNULL,
                                       stderr=subprocess.STDOUT, timeout=10).strip().splitlines()[0]
    except Exception:
        return ""



def routes(folder, env, models, home=None):
    if not CLI:
        return set(), "Codex CLI unavailable"
    # The CLI manages the device login. Never copy, export or parse tokens.
    home = home or HOME
    env["CODEX_HOME"] = str(home)

    def check(*args):
        return subprocess.check_output([CLI, *args], cwd=folder, env=env, text=True,
                                       stdin=subprocess.DEVNULL, stderr=subprocess.STDOUT, timeout=20)

    try:
        if check("login", "status").strip() != "Logged in using ChatGPT":
            return set(), "Codex ChatGPT device login required"
        features = check("features", "list", *DISABLE)
        if not all(re.search(rf"^{key}\s+.+\s+false\s*$", features, re.M) for key in OFF):
            return set(), "Codex tool restrictions not effective"
        catalog = json.loads((home / "models_cache.json").read_text())["models"]
        available = {f"codex/{m['slug']}#{level['effort']}" for m in catalog
                     for level in m.get("supported_reasoning_levels", [])}
        return available.intersection(models), ""
    except subprocess.TimeoutExpired:
        # Fail this route closed without interrupting unrelated lanes.
        return set(), "Codex login or tool check timed out"
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.CalledProcessError):
        return set(), "cannot validate Codex login, tools or catalog"


def command(model, prompt):
    slug, effort = model.removeprefix("codex/").split("#")
    return [CLI, "exec", "--json", "--ephemeral", "--strict-config",
            "--ignore-user-config", "--ignore-rules", "--no-subagents", "--no-read-memories",
            "--skip-git-repo-check",
            "--web-search", "disabled", *DISABLE,
            "-c", 'forced_login_method="chatgpt"', "-c", 'approval_policy="never"',
            "-c", "project_doc_max_bytes=0", "-c", 'default_permissions="batch"',
            "-c", 'permissions.batch.filesystem={ ":root"="deny" }',
            "-c", "permissions.batch.network.enabled=false",
            "--model", slug, "--effort", effort, prompt]


def classify(output):
    answer = ""
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "item.completed":
            item = event.get("item")
            if not isinstance(item, dict):
                return "transient", 30
            if item.get("type") == "agent_message":
                answer = item.get("text")
                if not isinstance(answer, str):
                    return "transient", 30
            elif item.get("type") not in ("reasoning", "error"):
                return "disabled", "Codex produced a non-text action"
        if event.get("type") == "turn.completed" and answer:
            if re.search(r"(?i)\b(i cannot|i can't|unable to|i refuse|i won't)\b", answer):
                return "refused", "Codex declined"
            return "answer", answer
    if re.search(r"(?i)429|usage.limit|rate.limit|quota", output):
        delay = re.search(r"(?i)try again in (\d+) seconds", output)
        return "limit", max(1, int(delay[1])) if delay and len(delay[1]) <= 8 else 900
    if re.search(r"(?i)refus|blocked|safety", output):
        return "refused", "Codex refused"
    if re.search(r"(?i)401|403|not supported|login|authentication|invalid model|configuration|unexpected argument", output):
        return "disabled", "Codex rejected login, model or configuration"
    return "transient", 300
