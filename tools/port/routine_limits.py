import json
import os
import selectors
import subprocess
import time


def read(cli, home):
    with subprocess.Popen([cli, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, env={**os.environ, "CODEX_HOME": str(home)},
                          start_new_session=True) as proc:
        try:
            def send(method, params, number=None):
                request = dict(method=method, params=params)
                if number is not None:
                    request["id"] = number
                proc.stdin.write(json.dumps(request).encode()+b"\n")
                proc.stdin.flush()

            send("initialize", {"clientInfo": {"name": "routine_batch", "version": "1"}}, 1)
            deadline = time.monotonic()+10
            buf = b""
            with selectors.DefaultSelector() as selector:
                selector.register(proc.stdout, selectors.EVENT_READ)
                while selector.select(max(0, deadline-time.monotonic())):
                    chunk = os.read(proc.stdout.fileno(), 65536)
                    if not chunk or len(buf) > 1048576 or time.monotonic() > deadline:
                        break
                    buf += chunk
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        event = json.loads(line)
                        if event.get("id") == 1:
                            if "error" in event:
                                return None
                            send("initialized", {})
                            send("account/rateLimits/read", {}, 2)
                        elif event.get("id") == 2:
                            return event["result"]["rateLimits"]
        finally:
            proc.kill()


def due(snapshot, now):
    if not isinstance(snapshot, dict):
        return None
    reserve = float(os.getenv("EB_RESERVE_PERCENT", "15"))
    if not 0 <= reserve <= 100:
        raise ValueError("EB_RESERVE_PERCENT must be 0..100")
    wake = 0
    for name in ("primary", "secondary"):
        row = snapshot.get(name)
        if not isinstance(row, dict):
            return None
        used, reset = row.get("usedPercent"), row.get("resetsAt")
        if type(used) not in (float, int) or not 0 <= used <= 100 or type(reset) is not int or reset <= now:
            return None
        if 100-used <= reserve:
            wake = max(wake, reset)
    return wake


_cache = {}


def live(cli, home, now):
    if not cli:
        return None
    stamp, value = _cache.get(str(home), (-float("inf"), None))
    if not 0 <= now-stamp < 60:
        try:
            value = read(cli, home)
        except (ValueError, TypeError, AttributeError, KeyError, OSError, subprocess.SubprocessError):
            value = None
        _cache[str(home)] = now, value
    return due(value, now)
