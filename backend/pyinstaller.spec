# -*- mode: python ; coding: utf-8 -*-
# Build from repo root:
#   pyinstaller backend/pyinstaller.spec
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None
root = Path(SPECPATH).resolve().parent

# Package data (JS signer etc.) from goofish-cli; do NOT collect Playwright browsers.
goofish_datas = collect_data_files("goofish_cli", includes=["**/*.js", "**/*.json", "**/*.yaml", "**/*.yml"])

hiddenimports = sorted(
    set(
        collect_submodules("uvicorn")
        + collect_submodules("backend")
        + [
            "goofish_cli",
            "goofish_cli.core",
            "goofish_cli.core.sign",
            "goofish_cli.core.session",
            "goofish_cli.core.guard",
            "goofish_cli.core.local_state",
            "goofish_cli.core.mtop",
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
        ]
    )
)

# Exclude Playwright and heavy optional stacks — QR login needs a system browser
# + playwright install on the user machine; do not ship browsers in the sidecar.
excludes = [
    "playwright",
    "playwright.async_api",
    "playwright.sync_api",
    "playwright._impl",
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
    datas=goofish_datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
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
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
