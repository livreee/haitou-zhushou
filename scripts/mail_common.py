"""Tencent Exmail draft UI. Only the explicit save-draft control may persist an edit."""

import html
import re
from email.utils import getaddresses
from time import monotonic

from mail_session import MailError, open_home, trusted_url
from packages import address, attachments, check_pack, paragraphs

FRAME = 'iframe[name="mainFrame"]'
EDITOR = 'iframe[name="QMEditorIfrmEditArea"]'
CHECKBOX = 'input[name="mailid"]'


def existing(pg):
    """Require a recognizable draft list. A partial list cannot prove absence."""
    trusted_url(pg.url)
    pg.locator("#folder_4").click()
    mf = pg.frame_locator(FRAME)
    mf.get_by_text(re.compile(r"^草稿箱(?:\s|[（(]|$)")).first.wait_for(timeout=15000)
    empty = mf.get_by_text(re.compile(r"(没有|暂无|尚无|无任何).{0,10}(邮件|草稿)|草稿箱为空"))
    mf.locator(CHECKBOX).or_(empty).first.wait_for(state="attached", timeout=10000)
    if (
        mf.locator("a:visible, button:visible")
        .filter(has_text=re.compile(r"下一页|下页|Next", re.I))
        .count()
        or mf.locator('#nextpage:visible, [rel="next"]:visible').count()
    ):
        raise MailError("PAGINATED_DRAFTS 请手动核对多页草稿，未自动写入")
    rows = mf.locator(CHECKBOX).evaluate_all(
        "(items) => items.map(e => [e.value, e.getAttribute('sh')])"
    )
    drafts = {}
    for mid, sh in rows:
        if not mid or mid in drafts or sh is None:
            raise MailError("DRAFT_LIST_UNREADABLE")
        try:
            recipients = (
                {address(addr) for _, addr in getaddresses([sh.replace(";", ",")])}
                if sh.strip()
                else set()
            )
        except ValueError as exc:
            raise MailError("DRAFT_RECIPIENT_UNREADABLE") from exc
        if sh.strip() and not recipients:
            raise MailError("DRAFT_RECIPIENT_UNREADABLE")
        drafts[mid] = recipients
    return drafts


def matches(drafts, recipient):
    target = address(recipient)
    return [mid for mid, recipients in drafts.items() if target in recipients]


def open_draft(pg, mid):
    # The webmail UI exposes RD on its top frame. Pass the stable ID as data.
    opened = pg.evaluate(
        """mid => {
        const doc = document.getElementById('mainFrame').contentDocument;
        const items = Array.from(doc.querySelectorAll('input[name=mailid]')).filter(e => e.value === mid);
        if (items.length !== 1 || typeof getTop !== 'function') return false;
        getTop().RD({target: items[0]}, mid, 0, 0, 4, 0, 0, '', '1092', '0', '0');
        return true;
    }""",
        mid,
    )
    if not opened:
        raise MailError("DRAFT_OPEN_FAILED")
    pg.frame_locator(FRAME).locator("#subject").wait_for(timeout=15000)


def editor(mf):
    return mf.frame_locator(EDITOR).locator(
        'body[contenteditable="true"], body[contenteditable=""]'
    )


def filenames(mf):
    return mf.locator('input[name="mailattach"]').evaluate_all(
        "(items) => items.map(el => el.value.split('|').pop())"
    )


def wait_upload(pg, mf, expected, timeout=60):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        actual = filenames(mf)
        if sorted(actual) == sorted(expected):
            return
        if len(actual) > len(expected) or any(name and name not in expected for name in actual):
            raise MailError("UNEXPECTED_ATTACHMENT")
        pg.wait_for_timeout(250)
    raise MailError("ATTACHMENT_TIMEOUT")


def fill_address(mf, kind, value):
    item = mf.locator(f"#{kind}AreaCtrl .addr_text input")
    item.fill(value)
    item.press("Enter")
    mf.locator(f"#{kind}AreaCtrl .addr_base").first.wait_for(state="attached", timeout=5000)


def addresses(mf, kind):
    return mf.locator(f"#{kind}AreaCtrl .addr_base").evaluate_all(
        "(items) => items.map(el => (el.getAttribute('addr') || '').toLowerCase())"
    )


def check_fields(pg, cfg, job, expected):
    trusted_url(pg.url)
    mf = pg.frame_locator(FRAME)
    text = editor(mf).inner_text(timeout=10000)
    actual = filenames(mf)
    expected_cc = [address(job["cc"])] if job.get("cc") else []
    checks = {
        "subject_ok": mf.locator("#subject").input_value() == job["subject"],
        "to_ok": addresses(mf, "to") == [address(job["to"])],
        "cc_ok": addresses(mf, "cc") == expected_cc,
        "bcc_ok": not addresses(mf, "bcc"),
        "body_ok": text.split() == "\n".join(paragraphs(cfg, job)).split(),
        "has_phone": bool(cfg.get("sender_phone")) and cfg["sender_phone"] in text,
        "resume_ok": actual.count(expected[0]) == 1,
        "materials_ok": sorted(actual) == sorted(expected),
    }
    failed = [key for key, passed in checks.items() if not passed]
    if failed:
        raise MailError("FIELD_MISMATCH " + ", ".join(failed))
    return checks


def verify_one(pg, cfg, job, drafts, previous=None):
    ids = matches(drafts, job["to"])
    if len(ids) != 1:
        raise MailError("DRAFT_MISSING_OR_AMBIGUOUS")
    if previous is not None and (ids[0] in previous or not previous.keys() <= drafts.keys()):
        raise MailError("DRAFT_LIST_CHANGED")
    expected = list(attachments(cfg, job))
    open_draft(pg, ids[0])
    wait_upload(pg, pg.frame_locator(FRAME), expected, timeout=12)
    return check_fields(pg, cfg, job, expected)


def write_one(pg, cfg, job):
    files = check_pack(cfg, job)
    expected = [path.name for path in files]
    trusted_url(pg.url)
    pg.locator("#composebtn").click()
    mf = pg.frame_locator(FRAME)
    subject = mf.locator("#subject")
    trusted_url(subject.evaluate("el => el.ownerDocument.defaultView.origin"))
    subject.fill(job["subject"])
    body = "".join(
        "<div>" + (html.escape(p) if p else "<br>") + "</div>" for p in paragraphs(cfg, job)
    )
    editor(mf).evaluate(
        """(el, value) => {
            el.innerHTML = value;
            el.dispatchEvent(new InputEvent('input', {bubbles: true, inputType: 'insertText'}));
        }""",
        body,
    )
    upload = mf.locator('input[name="UploadFile"]').first
    trusted_url(upload.evaluate("el => el.ownerDocument.defaultView.origin"))
    upload.set_input_files(files)
    wait_upload(pg, mf, expected)
    fill_address(mf, "to", job["to"])
    if job.get("cc"):
        mf.locator("a#aCC").click()
        fill_address(mf, "cc", job["cc"])
    save = mf.locator('input[name="savebtn"]')
    save.wait_for(state="visible")
    check_fields(pg, cfg, job, expected)
    save.click()


def confirm_saved(ctx, home, cfg, job, before):
    """Read from a new page, independent of the open compose form. Never re-click."""
    for attempt in range(3):
        pg = open_home(ctx, home)
        try:
            pg.wait_for_timeout(600 * (attempt + 1))
            after = existing(pg)
            if matches(after, job["to"]):
                checks = verify_one(pg, cfg, job, after, before)
                return dict(checks, saved=True, before=len(before), after=len(after))
        finally:
            pg.close()
    raise MailError("SAVE_UNCONFIRMED 请手动检查草稿箱，勿直接重试")
