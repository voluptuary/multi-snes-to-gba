"""Persistent OpenCode dispatch for bounded scalar leaf simplification."""
import json
import os
import re
import shutil
import signal
import subprocess
from tempfile import TemporaryDirectory
import time


FREE = ("opencode/deepseek-v4.1-flash-free", "opencode/flint-v1.1-free", "opencode/iceman-free")
GPT = ("openai/gpt-6-luna#low", "openai/gpt-6.1-terra#medium", "openai/gpt-6.3-astra#medium")
CLI = shutil.which("opencode")


def launch(folder, env, args, timeout=30):
    proc = subprocess.Popen([CLI, "--standalone", *args], cwd=folder, env=env,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, start_new_session=True)
    try:
        return proc.communicate(timeout=timeout)[0]
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()


def environment(home, *, plus=False):
    # Never inherit credential variables, global config or the shared service.
    env = {"HOME": home, "PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8"}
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
    except (ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        return set(), "cannot verify OpenAI login or catalog"


def permissions(folder, env):
    expected = json.loads((folder / "opencode.json").read_text())["permissions"]
    agents = json.loads(launch(folder, env, ["debug", "agents"]))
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
        if event.get("type") == "text":
            text.append(event["part"]["text"])
        if event.get("type") != "error":
            continue
        error = event["error"]
        message = str(error).lower()
        status = error.get("status")
        if status == 429 or re.search(r"quota|rate.limit|usage.limit|free.limit", message):
            delay = error.get("retryAfterMs")
            if isinstance(delay, (int, float)) and delay > 0:
                return "limit", max(1, delay/1000)
            reset = re.search(r"""resets_at['"]?\s*:\s*(\d{10})\b""", message.replace("\\", ""))
            return "limit", max(1, int(reset[1])-time.time()) if reset else 900
        if re.search(r"refus|blocked|safety|content.filter", message):
            return "refused", "provider refused"
        if status in (401, 403, 404) or re.search(r"unauthorized|login|model.not.found|api.key|variant", message):
            return "disabled", f"login, permission or unavailable model/variant ({status})"
        return "transient", 300
    answer = "\n".join(text).strip()
    if not answer and re.search(r"(?i)model not found|unknown variant|not logged in|invalid api key", output):
        return "disabled", "CLI rejected model, variant or login"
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
    if model not in FREE+GPT:
        raise ValueError("unapproved route")
    leaf, code, _ = unit
    target = folder / "routine.c"
    target.write_text(code)
    prompt = (
        "Simplify this generated ARM7TDMI C leaf for readability. Only return the complete C function "
        "as plain text, no tools or explanation. Preserve the exact signature, every observable out "
        "word (including NVZC) and 16-bit wrap. M16 X16 DBR=7E. Only stdint.h types, straight-line "
        "arithmetic, literal indices; no calls, comments, loops, pointer arithmetic or nested braces. "
        "Example: uint16_t example(uint16_t a, uint16_t *out) { out[3] = a; return a; }\n"
        f"Entry ${leaf.start:06X}. Prior diagnostic: {diagnostic[:500]}\n{code}")
    with TemporaryDirectory(prefix="eb-home-") as home:
        env = environment(home, plus=model in GPT)
        permissions(folder, env)
        if model in GPT:
            routes, reason = subscription(folder, env)
            if model not in routes:
                return "disabled", reason or "missing from ChatGPT catalog"
        before = snapshot(folder)
        try:
            output = launch(folder, env, ["run", "--agent", "build", "--format", "json",
                                          "--title", f"Scalar ${leaf.start:06X}", "--archived",
                                          "--model", model, prompt], 150)
        except subprocess.TimeoutExpired:
            return "timeout", 120
        if before != snapshot(folder) or target.is_symlink() or not target.is_file():
            raise RuntimeError("worker changed files outside routine.c")
        state, answer = classify(output)
        if state != "answer":
            return state, answer
        edited = target.read_text()
        if edited != code:
            answer = edited
        if not answer:
            return "timeout", 120
        try:
            return "candidate", clean(unit, answer)
        except ValueError as error:
            return "failed", str(error)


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
    """)
    with worktree("HEAD") as folder, TemporaryDirectory() as home:
        env = environment(home)
        permissions(folder, env)
        available = launch(folder, env, ["models"]).splitlines()
        plus = environment(home, plus=True)
        permissions(folder, plus)
        routes, auth_error = subscription(folder, plus)
    with db:
        for model in FREE+GPT:
            reason = "" if model in available else "not listed in isolated profile"
            if model in GPT:
                reason = "" if model in routes else auth_error or "missing from ChatGPT catalog"
            db.execute("insert into models(model,disabled) values(?,?) on conflict(model) "
                       "do update set disabled=excluded.disabled", (model, reason))
        db.execute("update calls set outcome='interrupted' where outcome='running'")


def eligible(unit):
    leaf, code, _ = unit
    return (not leaf.callees and "rom_" not in code and code.count("{") == 1
            and "goto" not in code and len(code) <= 5000)


def budget(db, model, now):
    """Account for all call reservations, including interrupted calls."""
    ready = 0
    for window, default in ((18000, 2), (604800, 10)):
        name = model.split("-")[-1].split("#")[0].upper()
        cap = int(os.getenv(f"EB_{name}_{window}", default))
        if cap <= 0:
            return None
        times = [t for t, in db.execute("select started from calls where model=? and started>? "
                                       "order by started", (model, now-window))]
        if len(times) >= cap:
            ready = max(ready, times[-cap]+window)
    return ready


def choose(db, game, addr, now):
    history = db.execute("select model,outcome from calls where game=? and address=? order by rowid",
                         (game, addr)).fetchall()
    attempts = [m for m, s in history if s in ("failed", "refused")]
    routes = {m: until for m, until in db.execute("select model,until from models where disabled=''")}
    free = [m for m in FREE if m in routes]
    if not attempts:
        free.sort(key=lambda m: db.execute("select count(*) from calls where model=?", (m,)).fetchone()[0])
    elif any(m in GPT for m in attempts) or len(set(attempts)) >= 2:
        free = []
    else:
        first = attempts[0]
        free = [m for m in free if m != first]
        if len(attempts) == 1 and first in routes and (first, "failed") in history:
            free.insert(0, first)
    options = free or [m for m in GPT if m in routes and m not in attempts]
    wake = []
    for model in options:
        if model in GPT:
            due = budget(db, model, now)
            if due is None:
                continue
            routes[model] = max(routes[model], due)
        if routes[model] <= now:
            return model, 0
        wake.append(routes[model])
    return None, min(wake, default=0)


def cooldown(db, model, state, seconds):
    # A subscription quota applies to the account; a hung CLI is route-local.
    until = time.time()+seconds
    affected = GPT if state == "limit" and model in GPT else (model,)
    db.executemany("update models set until=max(until,?) where model=?",
                   [(until, route) for route in affected])


def stats(db):
    if not db.execute("select 1 from sqlite_master where name='models'").fetchone():
        return []
    lines = ["", "## Agent simplification (separate from compiler probes)", ""]
    for status, count in db.execute("select status,count(*) from jobs group by status"):
        lines.append(f"- {status}: {count}")
    for model, until, disabled in db.execute("select * from models"):
        if model in GPT:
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
        lines.append(f"- {model}: {passed}/{total} passed; {state}")
    for row in db.execute("select game,address,diagnostic from jobs where status='failed'"):
        lines.append("- %s $%06X: %s" % row)
    return lines


def dispatch(db, ref, images, plans, worktree, bounded, probe, publish, git, report):
    with db:
        for game, addr in db.execute("select game,address from routines where status='verified'"):
            if eligible(plans[game][0][f"leaf_{addr:06x}"]):
                db.execute("insert or ignore into jobs(game,address) values(?,?)", (game, addr))
    while True:
        wake = []
        jobs = db.execute("select j.game,j.address,j.diagnostic from jobs j join routines r "
                          "using(game,address) where j.status='pending' order by size,address,game").fetchall()
        for game, addr, diagnostic in jobs:
            model, until = choose(db, game, addr, time.time())
            if model:
                break
            if until:
                wake.append(until)
            else:
                with db:
                    db.execute("update jobs set status='failed', diagnostic=? where game=? and address=?",
                               (diagnostic or "no authorized worker", game, addr))
        else:
            if not wake:
                return
            report(db, "Waiting for worker cooldown. Automatic resume enabled.")
            time.sleep(max(1, min(wake)-time.time()))
            continue
        name = f"leaf_{addr:06x}"
        unit = plans[game][0][name]
        parent = git("rev-parse", ref)
        with worktree(parent) as folder:
            with db:
                row = db.execute("insert into calls values(?,?,?,?,'running')",
                                 (model, game, addr, time.time())).lastrowid
            report(db, f"Running {model} on {game} ${addr:06X}")
            state, value = request(folder, model, unit, diagnostic)
            if state == "candidate":
                candidate = unit[0], value, unit[2]
                state, value = bounded(120, probe, folder, game, images[game], {name: candidate}, name)
                if state == "verified":
                    value = publish(folder, ref, parent, game, candidate, *value)
                elif state == "timeout":
                    value = 120
                elif not str(value).startswith(("ProbeError:", "CalledProcessError:", "UcError:")):
                    raise RuntimeError(value)
        print(game, name, model, state, value, flush=True)
        with db:
            db.execute("update calls set outcome=? where rowid=?", (state, row))
            if state in ("limit", "timeout", "transient"):
                cooldown(db, model, state, value)
            elif state == "disabled":
                db.execute("update models set disabled=? where model=?", (value, model))
            else:
                db.execute("update jobs set status=?,diagnostic=? where game=? and address=?",
                           ("verified" if state == "verified" else "pending", value, game, addr))
