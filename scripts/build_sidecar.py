#!/usr/bin/env python3
"""Python entry that shells out to build-sidecar.sh (cross-platform helper)."""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def detect_target() -> str:
    system = platform.system().lower()
    machine = platform.machine().lower()
    if system == "darwin":
        return "aarch64-apple-darwin" if machine in {"arm64", "aarch64"} else "x86_64-apple-darwin"
    if system == "windows":
        return "x86_64-pc-windows-msvc"
    if system == "linux":
        return "aarch64-unknown-linux-gnu" if machine in {"arm64", "aarch64"} else "x86_64-unknown-linux-gnu"
    raise SystemExit(f"unsupported platform: {system}/{machine}")


def main() -> int:
    target = sys.argv[1] if len(sys.argv) > 1 else detect_target()
    script = ROOT / "scripts" / "build-sidecar.sh"
    if script.exists() and os.name != "nt":
        return subprocess.call(["bash", str(script), target])

    # Windows / fallback: invoke pyinstaller directly
    subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller"])
    subprocess.check_call(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", str(ROOT / "backend" / "pyinstaller.spec")],
        cwd=ROOT,
    )
    src = ROOT / "dist" / ("fastapi-server.exe" if os.name == "nt" else "fastapi-server")
    out = ROOT / "src-tauri" / "binaries"
    out.mkdir(parents=True, exist_ok=True)
    name = f"fastapi-server-{target}" + (".exe" if os.name == "nt" else "")
    shutil.copy2(src, out / name)
    print(f"wrote {out / name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
