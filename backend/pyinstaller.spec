import sys
# -*- mode: python ; coding: utf-8 -*-
# Build from repo root:
#   pyinstaller backend/pyinstaller.spec
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None
root = Path(SPECPATH).resolve().parent

# Package data (JS signer etc.) from goofish-cli.
goofish_datas = collect_data_files(
    "goofish_cli", includes=["**/*.js", "**/*.json", "**/*.yaml", "**/*.yml"]
)

# Playwright Python package + Node driver (required for QR login).
# Browser binaries are NOT bundled: goofish-cli uses channel="chrome"
# (system Google Chrome). collect_data_files picks up playwright/driver/.
playwright_datas = collect_data_files("playwright")
playwright_imports = collect_submodules("playwright")

hiddenimports = sorted(
    set(
        collect_submodules("uvicorn")
        + collect_submodules("backend")
        + collect_submodules("goofish_cli")
        + collect_submodules("websockets")
        + playwright_imports
        + [
            "goofish_cli",
            "goofish_cli.core",
            "goofish_cli.core.sign",
            "goofish_cli.core.session",
            "goofish_cli.core.guard",
            "goofish_cli.core.local_state",
            "goofish_cli.core.mtop",
            "goofish_cli.core.browser",
            "goofish_cli.core.qr_login",
            "loguru",
            "goofish_cli.commands",
            "goofish_cli.commands.auth",
            "goofish_cli.commands.auth.login",
            "goofish_cli.commands.auth.status",
            "goofish_cli.commands.auth.reset_guard",
            "goofish_cli.commands.item",
            "goofish_cli.commands.item.publish",
            "goofish_cli.commands.item.delete",
            "goofish_cli.commands.item.list",
            "goofish_cli.commands.media",
            "fastapi",
            "pydantic",
            "multipart",
            "aiofiles",
            "greenlet",
            "pyee",
            "playwright",
            "playwright.sync_api",
            "playwright.async_api",
            "playwright._impl",
            "playwright._impl._driver",
            "playwright._impl._api_structures",
            "playwright._impl._browser_type",
        ]
    )
)

# Do NOT exclude playwright — QR login needs the package + driver.
excludes = [
    "tkinter",
    "matplotlib",
    "numpy",
    "scipy",
    "IPython",
    "notebook",
    "pytest",
    "torch",
    "tensorflow",
]

a = Analysis(
    [str(root / "backend" / "sidecar_entry.py")],
    pathex=[str(root)],
    binaries=[],
    datas=goofish_datas + playwright_datas,
    hiddenimports=hiddenimports,
    hookspath=[str(root / "backend" / "hooks")],
    hooksconfig={},
    runtime_hooks=[str(root / "backend" / "hooks" / "pyi_rth_playwright.py")],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="fastapi-server",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    # Windows: no console window (Tauri also spawns with CREATE_NO_WINDOW)
    console=sys.platform != "win32",
    disable_windowed_traceback=True,  # never block on an error dialog
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
