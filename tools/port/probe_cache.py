from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys


def fingerprint(root, game, image, units):
    try:
        gcc = "arm-none-eabi-gcc"
        files = [Path(shutil.which("arm-none-eabi-" + name))
                 for name in ("gcc", "objcopy", "nm", "as", "ld")]
        for flag in ("-print-prog-name=cc1", "-print-prog-name=collect2", "-print-libgcc-file-name"):
            files.append(Path(subprocess.check_output([gcc, "-mcpu=arm7tdmi", "-mthumb", flag],
                                                      text=True, timeout=10).strip()))
        files += [root / "tools/bin/snes9x_libretro.so", Path(sys.executable)]
        for directory, suffix in (("tools", "*.py"), ("port", "*.c"), ("port", "*.h")):
            files.extend(sorted((root / directory).rglob(suffix)))
        digest = sha256(image)
        digest.update(game.encode())
        for path in files:
            digest.update(path.name.encode())
            digest.update(sha256(path.read_bytes()).digest())
        for name, unit in sorted(units.items()):
            digest.update(repr((name, unit)).encode())
        return digest.hexdigest()
    except (OSError, TypeError, subprocess.SubprocessError, RecursionError):
        return None


def cached(folder, key, compute):
    if not key:
        return compute()
    path = folder / (key + ".json")
    try:
        count, thumb, checksum = json.loads(path.read_text())
        if (type(count) is int and count > 0 and len(bytes.fromhex(thumb)) == 32
                and checksum == sha256(f"{key}:{count}:{thumb}".encode()).hexdigest()):
            return "verified", (count, thumb)
    except (OSError, ValueError, TypeError):
        pass
    state, result = compute()
    if state == "verified":
        count, thumb = result
        try:
            folder.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps([count, thumb, sha256(f"{key}:{count}:{thumb}".encode()).hexdigest()]))
            tmp.replace(path)
        except OSError:
            pass
    return state, result
