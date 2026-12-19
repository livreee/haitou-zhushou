"""Check or revise only the body of a previously prepared batch of drafts."""

import argparse
import json
from contextlib import closing

from mail_common import (
    FRAME,
    body_lines,
    check_fields,
    editor,
    existing,
    matches,
    open_draft,
    save_button,
    set_body,
    verify_one,
    wait_upload,
)
from mail_session import MailError, error_message, mailbox, open_home
from packages import address, check_pack, load_config, paragraphs


def pairs(old, new, selected):
    def index(cfg):
        result = {}
        for job in cfg["jobs"]:
            if not job.get("to"):
                continue
            key = job.get("key")
            if not isinstance(key, str) or not key.strip() or key in result:
                raise MailError("UNIQUE_JOB_KEY_REQUIRED")
            result[key] = job
        return result

    before, after = index(old), index(new)
    keys = list(selected or after)
    if not keys or len(set(keys)) != len(keys) or not set(keys) <= (before.keys() & after.keys()):
        raise MailError("CHECK_SELECTED_KEYS")
    jobs = []
    seen = set()
    for key in keys:
        prev, job = before[key], after[key]
        to = address(job["to"])
        if to in seen or any(
            prev.get(field) != job.get(field) for field in ("subject", "to", "cc")
        ):
            raise MailError("RECIPIENT_OR_SUBJECT_CHANGED")
        seen.add(to)
        old_files = check_pack(old, prev)
        files = check_pack(new, job)
        if [p.name for p in old_files] != [p.name for p in files]:
            raise MailError("ATTACHMENTS_CHANGED")
        if any(p.read_bytes() != q.read_bytes() for p, q in zip(old_files, files)):
            raise MailError("ATTACHMENTS_CHANGED")
        jobs.append((prev, job, [p.name for p in files]))
    return jobs


def unique_id(rows, job):
    ids = matches(rows, job["to"])
    if len(ids) != 1:
        raise MailError("DRAFT_MISSING_OR_AMBIGUOUS")
    return ids[0]


def update(ctx, home, old, new, pair, apply=False):
    prev, job, names = pair
    expected = paragraphs(new, job)
    with closing(open_home(ctx, home)) as pg:
        before = existing(pg)
        target = unique_id(before, job)
        open_draft(pg, target)
        mf = pg.frame_locator(FRAME)
        wait_upload(pg, mf, names, timeout=15)
        if body_lines(mf) == expected:
            checks = check_fields(pg, new, job, names)
            return dict(status="already_current", count=len(before), **checks)
        # Only replace known, plain paragraph blocks. Never flatten links, signatures or media.
        check_fields(pg, old, prev, names)
        if not editor(mf).evaluate("""el=>Array.from(el.childNodes).filter(n=>n.nodeType!==8).every(n=>
            n.nodeName==='DIV' && !n.attributes.length && Array.from(n.childNodes).every(
                c=>c.nodeType===3 || (c.nodeName==='BR' && !c.attributes.length)))"""):
            raise MailError("REVIEW_RICH_TEXT")
        button = save_button(pg)
        if not apply:
            return dict(status="ready_to_revise", count=len(before))
        # Recheck before editing, since webmail may autosave after an input event.
        check_fields(pg, old, prev, names)
        set_body(mf, expected)
        check_fields(pg, new, job, names)
        button.click(timeout=5000)
        pg.wait_for_timeout(1800)
        with closing(open_home(ctx, home)) as readback:
            after = existing(readback)
            updated = unique_id(after, job)
            other_before = {i: v for i, v in before.items() if i != target}
            other_after = {i: v for i, v in after.items() if i != updated}
            if other_before != other_after or before[target] != after[updated]:
                raise MailError("DRAFT_LIST_CHANGED")
            checks = verify_one(readback, new, job, after)
            return dict(status="revised", count=len(after), **checks)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", required=True, help="原稿配置，保留原投递包")
    parser.add_argument("--config", required=True, help="新版配置，指向独立的新投递包")
    parser.add_argument("--key", action="append", help="只处理指定的岗位编号，可重复")
    parser.add_argument(
        "--apply", action="store_true", help="只在用户要求更新草稿时使用。默认只检查"
    )
    args = parser.parse_args()
    active = None
    try:
        old, new = load_config(args.before), load_config(args.config)
        jobs = pairs(old, new, args.key)
        with mailbox(old) as (ctx, home):
            for pair in jobs:
                active = pair[1]["key"]
                result = update(ctx, home, old, new, pair, apply=args.apply)
                print(json.dumps(dict(key=active, **result), ensure_ascii=False), flush=True)
        return 0
    except Exception as exc:
        print(
            "STOP",
            active or "batch",
            error_message(exc),
            "请先只读核对草稿状态，不要重复点击保存。",
            flush=True,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
