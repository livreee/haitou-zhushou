"""Sign in locally or produce a sanitized read-only login check."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from mail_session import (
    LOGIN,
    MailError,
    browser,
    error_message,
    mailbox,
    open_home,
    save_state,
    state_path,
    trusted_url,
)
from packages import load_config


def login(cfg, timeout, qr):
    path = state_path(cfg)
    with browser(cfg, visible=not qr) as instance:
        ctx = instance.new_context(viewport={"width": 1100, "height": 860})
        pg = ctx.new_page()
        pg.goto(
            trusted_url(cfg.get("login_url") or LOGIN), wait_until="domcontentloaded", timeout=40000
        )
        trusted_url(pg.url)
        if qr:
            pg.wait_for_timeout(2500)
            trusted_url(pg.url)
            image = pg.screenshot()
            with qr.open("xb") as out:
                out.write(image)
            print("QR_SAVED", qr, flush=True)
        try:
            pg.locator("#folder_4").wait_for(state="visible", timeout=timeout * 1000)
            trusted_url(pg.url)
            save_state(ctx, path, pg.url)
            print("LOGIN_OK")
        finally:
            if qr:
                qr.unlink(missing_ok=True)


def probe(cfg):
    status, reason = "ready", "ok"
    try:
        with mailbox(cfg) as (ctx, home):
            open_home(ctx, home)
    except MailError as exc:
        status = "unavailable"
        reason = (
            "auth_expired_or_invalid"
            if str(exc) in {"LOGIN_EXPIRED", "LOGIN_REQUIRED"}
            else "configuration_invalid"
        )
    except Exception:
        status, reason = "unavailable", "probe_failed"
    result = {
        "enterprise-mail-account": {
            "session_auth": {
                "status": status,
                "reason_code": reason,
                "target": "exmail.qq.com",
                "check_type": "auth_probe",
                "checked_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            }
        }
    }
    print(json.dumps(result))
    return int(status != "ready")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--qr", type=Path, help="无界面模式，使用指定的新文件临时显示登录二维码")
    mode.add_argument("--check", action="store_true", help="只检查已有会话，输出脱敏的 JSON")
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    try:
        cfg = load_config(args.config)
        if args.check:
            return probe(cfg)
        login(cfg, args.timeout, args.qr)
        return 0
    except Exception as exc:
        print(
            "LOGIN_TIMEOUT" if type(exc).__name__ == "TimeoutError" else "LOGIN_FAILED",
            error_message(exc),
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
