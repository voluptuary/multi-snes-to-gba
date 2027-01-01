"""Single entry point for native-port automation."""
import sys

from tools.port.agent_lane import main

if __name__ == "__main__":
    main(["run"] if sys.argv[1:] in (["--run"], ["--resume"]) else None)
