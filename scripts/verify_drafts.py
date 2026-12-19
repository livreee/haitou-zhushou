"""Verify each selected draft against the original job, without editing it."""

import argparse
import json

from mail_common import existing, verify_one
from mail_session import MailError, error_message, mailbox, open_home
from packages import address, load_config


def selected_jobs(cfg):
    jobs = [job for job in cfg["jobs"] if job.get("to")]
    if not cfg.get("verify_targets"):
        return jobs
    result = []
    for item in cfg["verify_targets"]:
        recipient = address(item["sh"])
        matched = [job for job in jobs if address(job["to"]) == recipient]
        if len(matched) != 1:
            raise MailError("VERIFY_TARGET_AMBIGUOUS")
        result.append(matched[0])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    args = parser.parse_args()
    failed = 0
    try:
        cfg = load_config(args.config)
        jobs = selected_jobs(cfg)
    except Exception as exc:
        print("VERIFY_FAIL", error_message(exc))
        return 1
    for job in jobs:
        key = job.get("key", job.get("folder", "?"))
        try:
            with mailbox(cfg) as (ctx, home):
                pg = open_home(ctx, home)
                drafts = existing(pg)
                checks = verify_one(pg, cfg, job, drafts)
                print(
                    json.dumps(dict(checks, key=key, draft_count=len(drafts)), ensure_ascii=False)
                )
        except Exception as exc:
            print("VERIFY_FAIL", key, error_message(exc))
            failed += 1
    print("VERIFIED:", len(jobs) - failed, "FAILED:", failed)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
