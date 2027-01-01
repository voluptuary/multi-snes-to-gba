"""Restricted OpenCode and Codex proposal transport for native-port automation."""
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import signal
import subprocess
from tempfile import TemporaryDirectory
import time
from tools.port import routine_codex as codex


FREE = ("opencode/deepseek-v4.1-flash-free", "opencode/flint-v1.1-free", "opencode/iceman-free")
GPT = ("openai/gpt-6-luna#low", "openai/gpt-6.1-terra#medium", "openai/gpt-6.3-astra#low")
CODEX = tuple(model.replace("openai/", "codex/") for model in GPT)
CLI = shutil.which("opencode")
_OPENCODE_CAPS = None


def opencode_caps(refresh=False):
    global _OPENCODE_CAPS
    if _OPENCODE_CAPS is not None and not refresh:
        return _OPENCODE_CAPS
    caps = {"cli": CLI, "version": "", "standalone": False, "archived": False}
    if not CLI:
        _OPENCODE_CAPS = caps
        return caps
    try:
        out = subprocess.check_output([CLI, "--version"], text=True, stdin=subprocess.DEVNULL,
                                      stderr=subprocess.STDOUT, timeout=10).strip()
        caps["version"] = out.splitlines()[0] if out else ""
    except Exception:
        pass
    try:
        out = subprocess.check_output([CLI, "run", "--help"], text=True, stdin=subprocess.DEVNULL,
                                      stderr=subprocess.STDOUT, timeout=10)
        caps["standalone"] = "--standalone" in out
        caps["archived"] = "--archived" in out
    except Exception:
        # Fall back to conservative defaults for unknown older/newer CLIs.
        pass
    _OPENCODE_CAPS = caps
    return caps


class TemporaryFailure(Exception):
    """Transport/CLI failure, not a functional failure of a worker proposal."""

    def __init__(self, category, code=None):
        # Never propagate raw CLI output (may include a prompt or login data).
        if category not in {"output-limit", "discovery-exit", "worker-exit", "catalog",
                            "permissions-json", "preflight-timeout", "network", "provider-error"}:
            category = "transport"
        super().__init__(category + (f" exit={code}" if type(code) is int else ""))


def launch(folder, env, args, timeout=30):
    cmd = [CLI]
    if opencode_caps().get("standalone"):
        cmd.append("--standalone")
    try:
        return run_cli(folder, env, cmd + list(args), timeout)
    except subprocess.TimeoutExpired as error:
        if args[0] == "run":
            raise
        raise TemporaryFailure("preflight-timeout") from error


def run_cli(folder, env, command, timeout):
    if not command[0]:
        raise RuntimeError("missing worker executable")
    proc = subprocess.Popen(command, cwd=folder, env=env,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, start_new_session=True)
    try:
        deadline = time.monotonic()+timeout
        data = bytearray()
        with selectors.DefaultSelector() as events:
            events.register(proc.stdout, selectors.EVENT_READ)
            while True:
                remaining = deadline-time.monotonic()
                if remaining <= 0 or not events.select(remaining):
                    raise subprocess.TimeoutExpired(command[0], timeout)
                chunk = os.read(proc.stdout.fileno(), 65536)
                if not chunk:
                    break
                data.extend(chunk)
                if len(data) > 2*1024*1024:
                    raise TemporaryFailure("output-limit")
        code = proc.wait(timeout=max(0, deadline-time.monotonic()))
        output = data.decode(errors="replace")
        if code:
            # Still honor provider reset/login errors on an unsuccessful exit,
            # but never accept a partial answer or diagnostic as C.
            if "run" not in command and "exec" not in command:
                raise TemporaryFailure("discovery-exit", code)
            state, _ = codex.classify(output) if "exec" in command else classify(output)
            if state not in ("disabled", "limit", "refused"):
                if re.search(r"(?i)network|connection|timed out|unreachable|socket|dns", output):
                    raise TemporaryFailure("network", code)
                raise TemporaryFailure("provider-error" if state == "transient" else "worker-exit", code)
        return output
    finally:
        proc.stdout.close()
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait()


def environment(home, *, plus=False):
    # Never inherit credential variables, global config or the shared service.
    # Keep system bins plus directories that provide the worker CLIs and their
    # runtimes (for example nvm node), without inheriting the full user PATH.
    parts = ["/usr/local/bin", "/usr/bin", "/bin"]
    for exe in (CLI, codex.CLI, shutil.which("node")):
        if exe:
            parent = str(Path(exe).resolve().parent)
            if parent not in parts:
                parts.append(parent)
    env = {"HOME": home, "PATH": os.pathsep.join(parts), "LANG": "C.UTF-8"}
    if plus:
        # Let the CLI use its own login store. Never export/copy credentials.
        env["XDG_DATA_HOME"] = os.path.expanduser("~/.local/share")
    return env


def subscription(folder, env):
    """Only the user's confirmed ChatGPT login, never ambiguous credentials."""
    try:
        auth = json.loads(launch(folder, env, ["auth", "list", "--format", "json"]))
        methods = [c.get("method") for a in auth if a["id"] == "openai" for c in a["connections"]]
        if methods != ["oauth"]:
            return set(), "OpenAI requires exactly one ChatGPT OAuth login"
        catalog = set(launch(folder, env, ["models"]).splitlines())
        return {model for model in GPT if model.split("#")[0] in catalog}, ""
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise TemporaryFailure("catalog") from error


def permissions(folder, env):
    expected = json.loads((folder / "opencode.json").read_text())["permissions"]
    try:
        agents = json.loads(launch(folder, env, ["debug", "agents"]))
    except ValueError as error:
        raise TemporaryFailure("permissions-json") from error
    rules = next(a for a in agents if a["id"] == "build")["permissions"]
    start = max(i for i, rule in enumerate(rules) if rule == expected[0])
    if rules[start:start+4] != expected or any(r["effect"] != "deny" for r in rules[start+4:]):
        raise RuntimeError("effective worker permissions differ from isolated allowlist")


def classify(output):
    text = []
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "text":
            part = event.get("part")
            if not isinstance(part, dict) or not isinstance(part.get("text"), str):
                return "transient", 30
            text.append(part["text"])
        if event.get("type") != "error":
            continue
        error = event.get("error")
        if not isinstance(error, dict):
            error = {"message": str(error)}
        message = str(error).lower()
        status = str(error.get("status"))
        if status == "429" or re.search(r"quota|rate.limit|usage.limit|free.limit", message):
            delay = error.get("retryAfterMs")
            if isinstance(delay, (int, float)) and 0 < delay <= 31536000000:
                return "limit", max(1, delay/1000)
            reset = re.search(r"""resets_at['"]?\s*:\s*(\d{10})\b""", message.replace("\\", ""))
            return "limit", max(1, int(reset[1])-time.time()) if reset else 900
        if re.search(r"refus|blocked|safety|content.filter", message):
            return "refused", "provider refused"
        if status in ("401", "403", "404") or re.search(r"unauthorized|login|model.not.found|api.key|variant", message):
            return "disabled", f"login, permission or unavailable model/variant ({status})"
        return "transient", 30
    answer = "\n".join(text).strip()
    if not answer and re.search(r"(?i)model not found|unknown variant|not logged in|invalid api key", output):
        return "disabled", "CLI rejected model, variant or login"
    if not answer and re.search(r"(?i)429|rate.limit|usage.limit", output):
        return "limit", 900
    if not answer and re.search(r"(?i)network|connection|timed out|unreachable|socket|dns|50[0234]", output):
        return "transient", 30
    if re.search(r"(?i)\b(i cannot|i can't|unable to|i refuse|i won't)\b", answer):
        return "refused", "worker refused"
    return "answer", answer


def clean(unit, source):
    leaf, _, slots = unit
    source = re.sub(r"^```(?:c)?\s*|\s*```$", "", source.strip()).strip()
    if not source.startswith(leaf.signature) or len(source) > 16000:
        raise ValueError("return the exact original signature and function only")
    body = source[len(leaf.signature):].strip()
    # These jobs are restricted to straight-line arithmetic. No preprocessors,
    # strings, comments, external symbols, calls, loops or pointer arithmetic.
    if (not re.fullmatch(r"\{[a-zA-Z0-9_ \t\n\r;()+*%&|^~!=<>?:,\[\]-]+\}", body)
            or re.search(r"\b(?:asm|volatile|extern|static|goto|for|while|do|switch)\b|__|"
                         r"\b(?!return\b|if\b)\w+\s*\(|\*\s*out|&\s*out|\bout\b(?!\s*\[)", body)):
        raise ValueError("use one straight-line scalar C body with no calls, extra braces or comments")
    for index in re.findall(r"\[([^]]*)\]", body):
        if not re.fullmatch(r"0|[1-9][0-9]*", index) or int(index) >= 3+len(slots)+len(leaf.dp_args):
            raise ValueError("only literal in-frame word indices allowed")
    return leaf.signature+"\n"+body+"\n"


def request(folder, model, unit, diagnostic):
    if model not in FREE+GPT+CODEX:
        raise ValueError("unapproved route")
    leaf, code, _ = unit
    prompt = (
        "Simplify this generated ARM7TDMI C leaf for readability. Only return the complete C function "
        "as plain text, no tools or explanation. Preserve the exact signature, every observable out "
        "word (including NVZC) and 16-bit wrap. Normalized M16 X16 DBR=7E. Only stdint.h types, straight-line "
        "arithmetic, literal indices; no calls, comments, loops, pointer arithmetic or nested braces. "
        "Build flags include -Wall -Wextra -Werror. Explicitly discard unused inputs with (void)first; etc. "
        "Example: uint16_t example(uint16_t a, uint16_t *out) { out[3] = a; return a; }\n"
        f"Entry ${leaf.start:06X}. Prior diagnostic: {diagnostic[:500]}\n{code}")
    state, answer = proposal(folder, model, f"Scalar ${leaf.start:06X}", prompt, code)
    if state != "answer":
        return state, answer
    try:
        return "candidate", clean(unit, answer)
    except ValueError as error:
        return "failed", str(error)


def proposal(folder, model, title, prompt, code="", *, codex_home=None):
    if model not in FREE+GPT+CODEX:
        raise ValueError("unapproved route")
    target = folder / "routine.c"
    target.write_text(code)
    with TemporaryDirectory(prefix="eb-home-") as home:
        env = environment(home, plus=model in GPT)
        if model in CODEX:
            routes, reason = codex.routes(folder, env, CODEX, codex_home)
            if model not in routes:
                return "disabled", reason or "missing from Codex catalog"
        else:
            permissions(folder, env)
        if model in GPT:
            routes, reason = subscription(folder, env)
            if model not in routes:
                return "disabled", reason or "missing from ChatGPT catalog"
        before = snapshot(folder)
        try:
            if model in CODEX:
                output = run_cli(folder, env, codex.command(model, prompt), 150)
            else:
                args = ["run", "--agent", "build", "--format", "json", "--title", title]
                if opencode_caps().get("archived"):
                    args.append("--archived")
                args.extend(["--model", model, prompt])
                output = launch(folder, env, args, 150)
        except subprocess.TimeoutExpired:
            return "timeout", 120
        if before != snapshot(folder) or target.is_symlink() or not target.is_file():
            raise RuntimeError("worker changed files outside routine.c")
        state, answer = codex.classify(output) if model in CODEX else classify(output)
        if state != "answer":
            return state, answer
        if target.stat().st_size > 16000:
            return "failed", "routine.c exceeds the output limit"
        edited = target.read_text(errors="replace")
        if edited != code and model in CODEX:
            raise RuntimeError("text-only Codex worker modified routine.c")
        if edited != code:
            answer = edited
        if not answer:
            return "empty", 120
        return "answer", answer


def snapshot(folder):
    return {p: None if p.is_dir() else p.read_bytes() for p in folder.rglob("*")
            if p != folder / "routine.c" and not p.is_symlink()} | {
                p: p.readlink() for p in folder.rglob("*") if p.is_symlink()}


def usage(db, model, now):
    name = model.split("-")[-1].split("#")[0].upper()
    defaults = {"LUNA": (50, 500), "TERRA": (10, 50), "ASTRA": (2, 10)}
    for window, default in zip((18000, 604800), defaults["LUNA" if model in GPT else name]):
        if model in GPT:
            # Old explicit caps may tighten but never multiply the shared pool.
            cap = int(os.getenv(f"EB_OPENCODE_{window}", default))
            for key in defaults:
                cap = min(cap, int(os.getenv(f"EB_{key}_{window}", cap)))
            lane = "opencode"
        else:
            cap = int(os.getenv(f"EB_CODEX_{name}_{window}", default))
            lane = "codex"
        times = [t for t, in db.execute("select started from calls where game=? and (? or model=?) "
                                       "and outcome!='refused' and started>? order by started",
                                       (lane, lane=="opencode", model, now-window))]
        yield window, cap, times
