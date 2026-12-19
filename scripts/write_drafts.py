"""Report duplicates without deletion, or save and read back new drafts."""

import argparse
import json

from mail_common import confirm_saved, existing, matches, write_one
from mail_session import error_message, mailbox, open_home
from packages import address, load_config


def run(cfg, mode):
    jobs = [job for job in cfg["jobs"] if job.get("to")]
    for job in jobs:
        address(job["to"])
    targets = (
        {address(value) for value in cfg.get("remove_old_emails", [])} if mode == "dedup" else set()
    )
    if not jobs and not targets:
        print("NO_RECIPIENTS")
        return 0
    seen = set()
    saved = 0
    with mailbox(cfg) as (ctx, home):
        if mode == "dedup":
            pg = open_home(ctx, home)
            drafts = existing(pg)
            for target in sorted(targets | {address(job["to"]) for job in jobs}):
                print("EXISTING", target, len(matches(drafts, target)))
            print("READ_ONLY removed: 0")
            return 0
        for job in jobs:
            key = job.get("key", job.get("folder", "?"))
            pg = open_home(ctx, home)
            try:
                before = existing(pg)
                recipient = address(job["to"])
                if recipient in seen or matches(before, recipient):
                    print("SKIP_DUPLICATE", key, flush=True)
                    continue
                print("WRITING", key, flush=True)
                write_one(pg, cfg, job)
                result = confirm_saved(ctx, home, cfg, job, before)
                seen.add(recipient)
                saved += 1
                print(json.dumps(dict(result, key=key), ensure_ascii=False), flush=True)
            finally:
                pg.close()
    print("WRITE_DONE total:", saved)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("mode", choices=["dedup", "write"])
    args = parser.parse_args()
    try:
        return run(load_config(args.config), args.mode)
    except Exception as exc:
        print("STOP", error_message(exc), "请在邮箱核对实际草稿后再继续。")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
