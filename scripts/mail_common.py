"""Tencent Exmail draft UI. Only the explicit save-draft control may persist an edit."""

import html
from time import monotonic

from draft_list import FRAME, existing, locate_page
from mail_session import MailError, open_home, trusted_url
from packages import address, attachments, check_pack, paragraphs

EDITOR = 'iframe[name="QMEditorIfrmEditArea"]'


def matches(drafts, recipient):
    target = address(recipient)
    return [mid for mid, recipients in drafts.items() if target in recipients]


def open_draft(pg, mid):
    trusted_url(pg.url)
    locate_page(pg, mid)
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
    mf = pg.frame_locator(FRAME)
    mf.locator("#subject").wait_for(timeout=15000)
    mf.locator("#toAreaCtrl .addr_base[addr]").first.wait_for(state="attached", timeout=12000)
    editor(mf).wait_for(state="visible", timeout=12000)
    # The iframe and address labels mount before the editor populates its body.
    end = monotonic() + 10
    last = None
    while monotonic() < end:
        lines = body_lines(mf)
        if any(line.strip() for line in lines) and lines == last:
            return
        last = lines
        pg.wait_for_timeout(300)
    raise MailError("EDITOR_NOT_READY")


def editor(mf):
    return mf.frame_locator(EDITOR).locator(
        'body[contenteditable="true"], body[contenteditable=""]'
    )


def filenames(mf):
    # While composing Exmail uses upload rows. Saved drafts use mailattach fields.
    return mf.locator("body").evaluate(r"""body => {
        const doc = body.ownerDocument;
        const rows = Array.from(doc.querySelectorAll('#filecell .attsep'));
        const stored = Array.from(doc.querySelectorAll('input[name=mailattach]'),
                                  i=>i.value.split('|').pop());
        if(!rows.length) return stored;
        const names = rows.map(row => {
            if (/上传失败|正在上传|上传中|取消上传|重试/.test(row.innerText)) return '';
            const file = row.querySelector('input[filename]')?.getAttribute('filename');
            const saved = row.querySelector('input[name=mailattach]')?.value.split('|').pop();
            const label = Array.from(row.querySelectorAll('span'), s=>s.textContent.trim())
                .find(s=>/\.[a-z0-9]{1,10}$/i.test(s));
            const candidates = [file, saved, label].filter(Boolean);
            return new Set(candidates).size > 1 ? 'MISMATCH' : candidates[0] || '';
        });
        if(stored.length && JSON.stringify([...stored].sort()) !== JSON.stringify([...names].sort()))
            return ['MISMATCH'];
        return names;
    }""")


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
    item.click()
    item.press_sequentially(value, delay=18)
    if not addresses(mf, kind):
        if item.input_value().casefold() != address(value):
            raise MailError("RECIPIENT_NOT_ENTERED")
        item.press("Enter")
    mf.locator(f"#{kind}AreaCtrl .addr_base").first.wait_for(state="attached", timeout=5000)


def addresses(mf, kind):
    return mf.locator("body").evaluate(
        """(e,k)=>Array.from(e.ownerDocument.querySelectorAll('#'+k+'AreaCtrl .addr_base'),
            i=>(i.getAttribute('addr')||'').toLowerCase())""",
        kind,
    )


def body_lines(mf):
    # Do not collapse blank paragraphs. A blank DIV with a BR renders as two newlines.
    return editor(mf).evaluate(r"""el=>{
        const blocks = Array.from(el.childNodes).filter(n=>n.nodeType!==8);
        const norm = s=>s.replaceAll('\u00a0',' ').replaceAll('\r','');
        if(blocks.every(n=>n.nodeName==='DIV')) {
            return blocks.map(n=>n.innerHTML.toLowerCase()==='<br>' ? '' : norm(n.innerText));
        }
        return norm(el.innerText).split('\n');
    }""")


def set_body(mf, lines):
    content = "".join("<div>" + (html.escape(p) if p else "<br>") + "</div>" for p in lines)
    editor(mf).evaluate(
        """(el, value) => {
            const comments=Array.from(el.childNodes).filter(n=>n.nodeType===8);
            el.innerHTML = value;
            el.append(...comments);
            el.dispatchEvent(new InputEvent('input', {bubbles: true, inputType: 'insertText'}));
        }""",
        content,
    )


def save_button(pg):
    trusted_url(pg.url)
    mf = pg.frame_locator(FRAME)
    trusted_url(mf.locator("#subject").evaluate("e=>e.ownerDocument.defaultView.origin"))
    button = mf.locator('input[name="savebtn"][type="button"]:visible').first
    button.wait_for(state="visible", timeout=6000)
    if (
        "".join(button.input_value().split()) not in {"存草稿", "保存草稿", "保存"}
        or not button.is_enabled()
    ):
        raise MailError("SAVE_CONTROL_UNCLEAR")
    return button


def check_fields(pg, cfg, job, expected):
    trusted_url(pg.url)
    mf = pg.frame_locator(FRAME)
    text = editor(mf).inner_text(timeout=10000)
    actual = filenames(mf)
    expected_cc = [address(job["cc"])] if job.get("cc") else []
    expected_lines = paragraphs(cfg, job)
    count = mf.locator("body").evaluate("el=>el.querySelectorAll('.addr_base[addr]').length")
    checks = {
        "subject_ok": mf.locator("#subject").input_value() == job["subject"],
        "to_ok": addresses(mf, "to") == [address(job["to"])],
        "cc_ok": addresses(mf, "cc") == expected_cc,
        "bcc_ok": not addresses(mf, "bcc") and count == 1 + len(expected_cc),
        "body_ok": body_lines(mf) == expected_lines
        and text.split() == "\n".join(expected_lines).split(),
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
    if subject.input_value() or filenames(mf) or any(addresses(mf, k) for k in ("to", "cc", "bcc")):
        raise MailError("NOT_A_FRESH_FORM")
    subject.fill(job["subject"])
    set_body(mf, paragraphs(cfg, job))
    upload = mf.locator('input[name="UploadFile"][multiple]').first
    trusted_url(upload.evaluate("el => el.ownerDocument.defaultView.origin"))
    upload.set_input_files(files)
    wait_upload(pg, mf, expected)
    sizes = mf.locator("body").evaluate("""e=>Array.from(e.querySelectorAll('#filecell .attsep input[filesize]'),
        n=>[n.getAttribute('filename'),n.getAttribute('filesize')])""")
    local = {f.name: f.stat().st_size for f in files}
    if any(size.isdigit() and local.get(name) != int(size) for name, size in sizes):
        raise MailError("FILE_SIZE_MISMATCH")
    fill_address(mf, "to", job["to"])
    if job.get("cc"):
        mf.locator("a#aCC").click()
        fill_address(mf, "cc", job["cc"])
    pg.wait_for_timeout(400)
    save = save_button(pg)
    check_fields(pg, cfg, job, expected)
    save.click(timeout=5000)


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
