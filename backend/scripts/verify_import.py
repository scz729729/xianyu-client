#!/usr/bin/env python3
"""M1: verify goofish_cli can be imported and key symbols exist."""
from __future__ import annotations

import importlib
import sys


def check(label: str, fn) -> None:
    try:
        fn()
        print(f"[OK] {label}")
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] {label}: {e}")
        raise


def main() -> int:
    print("=== xianyu-client M1 verify_import ===")

    def _import_pkg():
        import goofish_cli

        print(f"  goofish_cli file={goofish_cli.__file__}")
        print(f"  version={getattr(goofish_cli, '__version__', '(none)')}")

    check("import goofish_cli", _import_pkg)

    symbols = [
        ("goofish_cli.core.session", "Session"),
        ("goofish_cli.core.session", "resolve_cookie_path"),
        ("goofish_cli.core.session", "DEFAULT_COOKIE_PATH"),
        ("goofish_cli.core.session", "write_cookies_json"),
        ("goofish_cli.core.guard", "check"),
        ("goofish_cli.core.guard", "reset"),
        ("goofish_cli.core.guard", "watch"),
        ("goofish_cli.core.limiter", "check"),
        ("goofish_cli.core.limiter", "acquire"),
        ("goofish_cli.core.qr_login", "login_via_qr"),
        ("goofish_cli.commands.auth.login", "login"),
        ("goofish_cli.commands.auth.status", "status"),
        ("goofish_cli.commands.auth.reset_guard", "reset_guard"),
        ("goofish_cli.commands.item.list", "list_items"),
        ("goofish_cli.commands.item.publish", "publish"),
        ("goofish_cli.commands.item.delete", "delete"),
        ("goofish_cli.commands.item.get", "get"),
        ("goofish_cli.commands.media.upload", "upload"),
    ]

    for mod_name, attr in symbols:
        def _one(m=mod_name, a=attr):
            mod = importlib.import_module(m)
            if not hasattr(mod, a):
                raise AttributeError(f"{m}.{a} missing")
            print(f"  found {m}.{a}")

        check(f"{mod_name}.{attr}", _one)

    # Local service facade (optional if path set)
    try:
        from backend.app.services.xianyu_service import XianyuService

        svc = XianyuService()
        h = svc.health()
        print(f"[OK] XianyuService.health -> {h}")
        g = svc.get_guard_status()
        print(f"[OK] XianyuService.get_guard_status -> circuit_open={g.get('circuit_open')}")
        st = svc.auth_status()
        print(f"[OK] XianyuService.auth_status -> logged_in={st.get('logged_in')}")
    except Exception as e:  # noqa: BLE001
        print(f"[WARN] local service check skipped/failed: {e}")

    print("=== M1 passed ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
