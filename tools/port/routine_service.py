"""Crash monitor for the unified automation worker. No scheduling or model calls."""
import argparse
import os
from pathlib import Path
import signal
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "build/routine-batch"


def supervise(refresh=False, engineering=False):
    failures = []
    refreshed = refresh
    while True:
        mode = "--resume" if not refresh and (failures or (OUT / "lanes.sqlite").exists()) else "--run"
        refresh = False  # Subsequent crash recovery must resume, not reset jobs.
        command = [sys.executable, "-u", "-m", "tools.port.automation", mode]
        proc = subprocess.Popen(command, cwd=ROOT, start_new_session=True)
        try:
            code = proc.wait()
        finally:
            if proc.poll() is None:
                proc.send_signal(signal.SIGINT)
                try:
                    proc.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        if code == 78:
            if refreshed or mode != "--resume":
                return 2
            refreshed = refresh = True
            continue
        if code in (0, 2, 130, -signal.SIGINT, -signal.SIGTERM, -signal.SIGHUP):
            return code
        now = time.monotonic()
        failures = [t for t in failures if now-t < 1800]
        if len(failures) >= 3:
            print(f"Crash loop (last exit {code}); inspect run.log before resuming.", flush=True)
            return 1
        delay = 15 * 2**len(failures)
        failures.append(now)
        print(f"Unexpected batch exit {code}; resuming checkpoint in {delay}s.", flush=True)
        time.sleep(delay)


def stop(*_):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true",
                        help="compatibility flag; startup always rediscovers contracts")
    parser.add_argument("--engineering", action="store_true",
                        help="compatibility flag; engineering is always enabled")
    parser.add_argument("--self-test", action="store_true",
                        help="report the replacement diagnostic commands")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    os.environ["PATH"] = str(ROOT / "build/usr/bin")+os.pathsep+os.environ["PATH"]
    if args.self_test:
        raise SystemExit("Use automation doctor for offline checks; routine_batch --self-test makes real calls")
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGHUP, stop)
    try:
        return supervise(args.refresh, args.engineering)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
