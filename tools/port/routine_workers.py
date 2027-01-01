"""Persistent OpenCode dispatch for bounded scalar leaf simplification."""
import json
from hashlib import sha256
import math
import os
from pathlib import Path
import re
import selectors
import shutil
import signal
import subprocess
from tempfile import TemporaryDirectory
import time
from tools.port import routine_codex as codex, routine_limits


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


def launch(folder, env, args, timeout=30):
    cmd = [CLI]
    if opencode_caps().get("standalone"):
        cmd.append("--standalone")
    return run_cli(folder, env, cmd + list(args), timeout)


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
                    raise TemporaryFailure("excessive CLI output")
        code = proc.wait(timeout=max(0, deadline-time.monotonic()))
        output = data.decode(errors="replace")
        if code:
            # Still honor provider reset/login errors on an unsuccessful exit,
            # but never accept a partial answer or diagnostic as C.
            if "run" not in command and "exec" not in command:
                detail = output.strip().splitlines()[-1] if output.strip() else f"exit {code}"
                raise TemporaryFailure(f"CLI discovery failed: {detail[:500]}")
            state, _ = codex.classify(output) if "exec" in command else classify(output)
            if state not in ("disabled", "limit", "refused"):
                detail = output.strip().splitlines()[-1] if output.strip() else f"exit {code}"
                raise TemporaryFailure(f"worker process failed: {detail[:500]}")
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
        raise TemporaryFailure("cannot read OpenAI login or catalog") from error


def permissions(folder, env):
    expected = json.loads((folder / "opencode.json").read_text())["permissions"]
    try:
        agents = json.loads(launch(folder, env, ["debug", "agents"]))
    except ValueError as error:
        raise TemporaryFailure("malformed permissions response") from error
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
            return "timeout", 120
        return "answer", answer


def snapshot(folder):
    return {p: None if p.is_dir() else p.read_bytes() for p in folder.rglob("*")
            if p != folder / "routine.c" and not p.is_symlink()} | {
                p: p.readlink() for p in folder.rglob("*") if p.is_symlink()}


def setup(db, worktree):
    db.executescript("""
        create table if not exists models(model text primary key, until real default 0, disabled text default '');
        create table if not exists calls(model text, game text, address integer, started real, outcome text);
        create table if not exists jobs(game text,address integer,status text default 'pending',
            diagnostic text default '',primary key(game,address));
        create table if not exists simplified(source text primary key, body text not null);
    """)
    with db:
        db.execute("update calls set outcome='interrupted' where outcome='running'")
        for route in (GPT[-1], CODEX[-1]):
            old = route.replace("#low", "#medium")
            db.execute("update calls set model=? where model=?", (route, old))
            db.execute("insert into models(model,until,disabled) select ?,until,disabled from models "
                       "where model=? on conflict(model) do update set until=max(until,excluded.until)",
                       (route, old))
            db.execute("delete from models where model=?", (old,))
    discover_routes(db, worktree)


def discover_routes(db, worktree):
    with worktree("HEAD") as folder, TemporaryDirectory() as home:
        def discover(group):
            env = environment(home, plus=group == GPT)
            if group == CODEX:
                routes, error = codex.routes(folder, env, CODEX)
                if routes:
                    db.execute("create temp table if not exists live_limits(enabled integer)")
                return routes, error
            permissions(folder, env)
            if group == GPT:
                return subscription(folder, env)
            available = launch(folder, env, ["models"]).splitlines()
            if not any("/" in line for line in available):
                raise TemporaryFailure("empty catalog")
            return available, ""

        for group in (CODEX, FREE, GPT):
            for attempt in range(2):
                try:
                    available, reason = discover(group)
                    break
                except (TemporaryFailure, subprocess.SubprocessError, OSError, RuntimeError,
                        LookupError, ValueError, TypeError, StopIteration) as exc:
                    available, reason = (), f"discovery failed ({type(exc).__name__})"
            with db:
                for model in group:
                    disabled = "" if model in available else reason or "missing from catalog"
                    db.execute("insert into models(model,disabled) values(?,?) on conflict(model) "
                               "do update set disabled=excluded.disabled", (model, disabled))


def eligible(unit):
    leaf, code, _ = unit
    return (not leaf.callees and "rom_" not in code and code.count("{") == 1
            and "goto" not in code and len(code) <= 5000)


def usage(db, model, now):
    name = model.split("-")[-1].split("#")[0].upper()
    prefix = "EB_CODEX_" if model in CODEX else "EB_"
    defaults = {"LUNA": (50, 500), "TERRA": (10, 50), "ASTRA": (2, 10)}
    for window, default in zip((18000, 604800), defaults[name]):
        cap = int(os.getenv(f"{prefix}{name}_{window}", default))
        times = [t for t, in db.execute("select started from calls where model=? and outcome!='refused' and started>? "
                                       "order by started", (model, now-window))]
        yield window, cap, times


def budget(db, model, now):
    """Account for all call reservations, including interrupted calls."""
    ready = 0
    for window, cap, times in usage(db, model, now):
        if cap <= 0:
            return None
        if len(times) >= cap:
            ready = max(ready, times[-cap]+window)
    if model in CODEX and db.execute(
            "select 1 from sqlite_temp_master where name='live_limits'").fetchone():
        due = routine_limits.live(codex.CLI, codex.HOME, now)
        if due is not None:
            return due
    return ready


def choose(db, game, addr, now):
    history = db.execute("select model,outcome from calls where game=? and address=? order by rowid",
                         (game, addr)).fetchall()
    attempts = [m for m, s in history if s in ("failed", "refused")]
    routes = {m: until for m, until in db.execute("select model,until from models where disabled=''")}
    free = [m for m in FREE if m in routes]
    if not attempts:
        free.sort(key=lambda m: db.execute("select count(*) from calls where model=?", (m,)).fetchone()[0])
    elif any(m in GPT+CODEX for m in attempts) or len(set(attempts)) >= 2:
        free = []
    else:
        first = attempts[0]
        free = [m for m in free if m != first]
        if len(attempts) == 1 and first in routes and (first, "failed") in history:
            free.insert(0, first)
    # Fall back within a tier, not after exhausting higher-cost tiers.
    # A functional failure/refusal consumes the tier on both accounts.
    # Quota and transport errors only affect route availability.
    options = list(free)
    if not options or game in ("compiler", "hardware"):
        # Engineering has two explicitly authorized account lanes. A provider
        # cooldown may make every free route ineligible; do not bill a failed
        # attempt for that. Always try an available free worker first.
        for primary, alternate in zip(GPT, CODEX):
            if primary in attempts or alternate in attempts:
                continue
            tier = sorted((primary, alternate), key=lambda m: db.execute(
                "select count(*) from calls where model=? and started>?", (m, now-604800)).fetchone()[0])
            options.extend(m for m in tier if m in routes)
    wake = []
    for model in options:
        if model in GPT+CODEX:
            due = budget(db, model, now)
            if due is None:
                continue
            routes[model] = max(routes[model], due)
        if routes[model] <= now:
            return model, 0
        wake.append(routes[model])
    return None, min(wake, default=0)


def self_test_routes():
    """One small real call per route; returns rows (route, ok, detail)."""
    rows = []
    caps = opencode_caps(refresh=True)
    rows.append(("opencode-cli", bool(caps["cli"]),
                 f"cli={caps['cli'] or 'NOT FOUND'} version={caps['version'] or 'unknown'} "
                 f"standalone={caps['standalone']} archived={caps['archived']}"))
    rows.append(("codex-cli", bool(codex.CLI), codex.CLI or "NOT FOUND"))
    rows.append(("codex-version", bool(codex.version()), codex.version() or "unknown"))

    def record(name, fn):
        try:
            detail = fn()
            if detail != "answer":
                raise RuntimeError(f"unexpected self-test result ({detail})")
            rows.append((name, True, detail))
        except Exception as exc:
            rows.append((name, False, str(exc) if type(exc) is RuntimeError else type(exc).__name__))

    def opencode_call(model):
        with TemporaryDirectory(prefix="eb-selftest-") as home, TemporaryDirectory(prefix="eb-selftest-") as work:
            folder = Path(work)
            (folder / "opencode.json").write_text(json.dumps({
                "$schema": "https://opencode.ai/config.json",
                "permissions": [
                    {"action": "*", "resource": "*", "effect": "deny"},
                    {"action": "read", "resource": "context/*", "effect": "allow"},
                    {"action": "read", "resource": "routine.c", "effect": "allow"},
                    {"action": "edit", "resource": "routine.c", "effect": "allow"},
                ],
            }) + "\n")
            (folder / "context").mkdir()
            (folder / "routine.c").write_text("// test\n")
            env = environment(home, plus=model in GPT)
            args = ["run", "--agent", "build", "--format", "json", "--title", "self-test"]
            if caps.get("archived"):
                args.append("--archived")
            args.extend(["--model", model, "Reply with only: OK"])
            permissions(folder, env)
            if model in GPT and model not in subscription(folder, env)[0]:
                raise RuntimeError("OAuth model unavailable")
            out = launch(folder, env, args, 60)
            state, answer = classify(out)
            return state if state != "answer" or answer.strip() == "OK" else "invalid reply"

    def codex_call(model):
        with TemporaryDirectory(prefix="eb-selftest-") as home, TemporaryDirectory(prefix="eb-selftest-") as work:
            folder = Path(work)
            env = environment(home)
            routes, reason = codex.routes(folder, env, (model,))
            if model not in routes:
                raise RuntimeError(reason or f"{model} unavailable")
            out = run_cli(folder, env, codex.command(model, "Reply with only: OK"), 60)
            state, answer = codex.classify(out)
            return state if state != "answer" or answer.strip() == "OK" else "invalid reply"

    record(f"opencode-free:{FREE[0]}", lambda: opencode_call(FREE[0]))
    record(f"opencode-oauth:{GPT[0]}", lambda: opencode_call(GPT[0]))
    record(f"codex-device:{CODEX[0]}", lambda: codex_call(CODEX[0]))
    return rows


def cooldown(db, model, state, seconds):
    # A subscription quota applies to the account; a hung CLI is route-local.
    if state in ("transient", "timeout"):
        failures = 0
        for outcome, in db.execute("select outcome from calls where model=? order by rowid desc limit 7",
                                   (model,)):
            if outcome not in ("transient", "timeout"):
                break
            failures += 1
        seconds = min(1800, seconds*2**max(0, failures-1))
    if not math.isfinite(seconds) or seconds <= 0:
        seconds = 900
    until = time.time()+seconds
    affected = (model,)
    if state == "limit" and model in GPT+CODEX:
        affected = CODEX if model in CODEX else GPT
    db.executemany("update models set until=max(until,?) where model=?",
                   [(until, route) for route in affected])


def stats(db):
    if not db.execute("select 1 from sqlite_master where name='models'").fetchone():
        return []
    lines = ["", "## Agent simplification (separate from compiler probes)", ""]
    lines.append("Simplify " + ("enabled" if os.getenv("EB_SIMPLIFY") == "1" else "off"))
    now = time.time()
    for status, count in db.execute("select status,count(*) from jobs group by status"):
        lines.append(f"- {status}: {count}")
    for model, until, disabled in db.execute("select * from models"):
        if model in GPT+CODEX:
            due = budget(db, model, time.time())
            if due is None:
                disabled = "disabled by cap"
            else:
                until = max(until, due)
        passed, total = db.execute("select count(*) filter(where outcome='verified'), count(*) "
                                   "from calls where model=? and outcome in ('verified','failed','refused')",
                                   (model,)).fetchone()
        state = disabled or (time.strftime("cooling until %F %T UTC", time.gmtime(until))
                             if until > time.time() else "ready")
        detail = []
        if model in GPT+CODEX:
            for window, cap, times in usage(db, model, now):
                reset = time.strftime("%F %T UTC", time.gmtime(times[0]+window)) if times else "none"
                detail.append(f"{'5h' if window == 18000 else 'week'} {len(times)}/{cap}, next reset {reset}")
        lines.append(" | ".join([f"- {model}: {passed}/{total} passed; {state}", *detail]))
    for row in db.execute("select game,address,diagnostic from jobs where status='failed'"):
        lines.append("- %s $%06X: %s" % row)
    if db.execute("select 1 from sqlite_master where name='engineering'").fetchone():
        lines.extend(["", "## Engineering (isolated proposals, not cartridge coverage)", "",
                      "Both lanes use ready free workers first, then balance accounts within each tier.",
                      "One proposal may cover both titles; each is independently compared.",
                      "", "|Lane|State|Proposals|Cases|", "|---|---|---:|---:|"])
        for row in db.execute("select lane,status,count(*),sum(cases) from engineering group by lane,status"):
            lines.append("|%s|%s|%d|%d|" % row)
        for lane, addr, state, model, cases, diagnostic, revision in db.execute(
                "select lane,address,status,model,cases,diagnostic,revision from engineering "
                "where status!='pending' or diagnostic!='' or model!='' order by lane,address"):
            line = f"\n{lane} ${addr:06X} {state} via {model or '-'} ({cases} cases)"
            if diagnostic:
                line += ": " + " ".join(diagnostic.split())[:300]
            elif revision:
                line += f"; local {revision[:12]}"
            lines.append(line)
    return lines


def dispatch(db, ref, images, plans, worktree, bounded, probe, publish, git, report, engineering=None,
             refresh=None):
    # Readability rewrites add no coverage, so they are opt-in (EB_SIMPLIFY=1).
    simplify = os.getenv("EB_SIMPLIFY") == "1"
    with db:
        if not simplify:
            db.execute("delete from jobs where status='pending'")
        for game, addr in db.execute("select game,address from routines where status='verified'") if simplify else ():
            unit = plans[game][0].get(f"leaf_{addr:06x}")
            if unit and eligible(unit):
                db.execute("insert or ignore into jobs(game,address) values(?,?)", (game, addr))
    prefer_engineering = True
    while True:
        wake = []
        if engineering and prefer_engineering:
            ran, until = engineering.turn()
            if ran:
                # Alternate one engineering step with one simplification job;
                # neither lane can starve the other while routes are available.
                prefer_engineering = False
                continue
            if until:
                wake.append(until)
        jobs = db.execute("select j.game,j.address,j.diagnostic from jobs j join routines r "
                          "using(game,address) where j.status='pending' and r.status='verified' "
                          "order by size,address,game").fetchall() if simplify else []
        for game, addr, diagnostic in jobs:
            unit = plans[game][0][f"leaf_{addr:06x}"]
            key = sha256(unit[1].encode()).hexdigest()
            cached = db.execute("select body from simplified where source=?", (key,)).fetchone()
            if cached:
                model = "local-cache"
                prefer_engineering = True
                break
            model, until = choose(db, game, addr, time.time())
            if model:
                prefer_engineering = True
                break
            if until:
                wake.append(until)
            else:
                with db:
                    db.execute("update jobs set status='failed', diagnostic=? where game=? and address=?",
                               (diagnostic or "no authorized worker", game, addr))
        else:
            if engineering and not prefer_engineering:
                prefer_engineering = True
                continue
            if not wake:
                return
            report(db, "Waiting for worker cooldown. Automatic resume enabled.")
            time.sleep(min(60, max(1, min(wake)-time.time())))
            if refresh:
                refresh()
            continue
        name = f"leaf_{addr:06x}"
        parent = git("rev-parse", ref)
        with worktree(parent) as folder:
            with db:
                row = db.execute("insert into calls values(?,?,?,?,'running')",
                                 (model, game, addr, time.time())).lastrowid
            report(db, f"Running {model} on {game} ${addr:06X}")
            if cached:
                state, value = "candidate", clean(unit, cached[0])
            else:
                try:
                    state, value = request(folder, model, unit, diagnostic)
                except (TemporaryFailure, ConnectionError, subprocess.TimeoutExpired):
                    state, value = "transient", 30
            if state == "candidate":
                candidate = unit[0], value, unit[2]
                state, value = bounded(120, probe, folder, game, images[game], {name: candidate}, name)
                if state == "verified":
                    # Journal before the Git ref transaction. After a crash the
                    # cached body is reverified and publication is idempotent.
                    with db:
                        db.execute("insert or replace into simplified values(?,?)", (key, candidate[1]))
                    value = publish(folder, ref, parent, game, candidate, *value)
                elif state == "timeout":
                    value = 120
                elif state == "cooldown":
                    state, value = "transient", 30
                elif not str(value).startswith(("ProbeError:", "CalledProcessError:", "UcError:")):
                    raise RuntimeError(value)
        print(game, name, model, state, value, flush=True)
        with db:
            db.execute("update calls set outcome=? where rowid=?", (state, row))
            if state != "verified" and cached:
                db.execute("delete from simplified where source=?", (key,))
                db.execute("update jobs set diagnostic=? where game=? and address=?", (value, game, addr))
                continue
            if state in ("limit", "timeout", "transient"):
                cooldown(db, model, state, value)
            elif state == "disabled":
                db.execute("update models set disabled=? where model=?", (value, model))
            else:
                db.execute("update jobs set status=?,diagnostic=? where game=? and address=?",
                           ("verified" if state == "verified" else "pending", value, game, addr))
