"""Read consistent Tencent Exmail draft listings, including paginated folders."""

import re
from email.utils import getaddresses
from time import monotonic

from mail_session import MailError, trusted_url
from packages import address

FRAME = 'iframe[name="mainFrame"]'

# Read title, counters and real rows in one document snapshot. Ignore the select-all checkbox.
SNAPSHOT = r"""body => {
    const title = body.querySelector('.txt_title,h1')?.innerText || '';
    const total = title.match(/草稿箱\s*[（(]\s*共\s*(\d+)\s*封/);
    const pages = Array.from(body.innerText.matchAll(/(\d+)\s*\/\s*(\d+)\s*页/g),
                             m => [+m[1], +m[2]]);
    const rows = Array.from(body.querySelectorAll('input[name=mailid][sh]'),
                            e => [e.value, e.getAttribute('sh')]);
    const next = Array.from(body.querySelectorAll('a,button')).some(e =>
        e.offsetWidth && /^(下一页|下页|Next)$/i.test(e.innerText.trim()));
    return [total ? Number(total[1]) : null, pages, rows, next];
}"""


def snapshot(pg, number):
    mf = pg.frame_locator(FRAME)
    end = monotonic() + 15
    last = None
    while monotonic() < end:
        trusted_url(pg.url)
        body = mf.locator("body")
        state = body.evaluate(SNAPSHOT, timeout=12000)
        total, counters, rows, has_next = state
        if total is None and has_next:
            raise MailError("DRAFT_PAGE_COUNTER_MISSING")
        if counters:
            current, pages = counters[0]
            valid = all(pair == [current, pages] for pair in counters)
        else:
            current, pages = 1, 1
            valid = not has_next
        if (
            state == last
            and valid
            and current == number
            and 1 <= number <= pages
            and total is not None
            and len(rows) <= total
            and (rows or total == 0)
            and (pages != 1 or total == len(rows))
            and (number == pages or has_next)
        ):
            return total, pages, rows
        last = state
        pg.wait_for_timeout(400)
    raise MailError("DRAFT_LIST_UNSTABLE")


def next_page(pg):
    trusted_url(pg.url)
    pg.frame_locator(FRAME).locator("a#nextpage:visible").filter(
        has_text=re.compile(r"^\s*下一页\s*$")
    ).first.click(timeout=5000)


def scan_pages(pg):
    trusted_url(pg.url)
    pg.locator("#folder_4").click()
    pg.frame_locator(FRAME).locator(".txt_title,h1").filter(has_text="草稿箱").first.wait_for(
        timeout=15000
    )
    total, pages, rows = snapshot(pg, 1)
    if pages > max(1, total):
        raise MailError("DRAFT_PAGE_COUNT_INVALID")
    yield total, rows
    for number in range(2, pages + 1):
        next_page(pg)
        count, page_count, rows = snapshot(pg, number)
        if (count, page_count) != (total, pages):
            raise MailError("DRAFT_LIST_CHANGED")
        yield total, rows


def existing(pg):
    drafts = {}
    for total, rows in scan_pages(pg):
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
    if len(drafts) != total:
        raise MailError("DRAFT_LIST_INCOMPLETE")
    return drafts


def locate_page(pg, mid):
    mf = pg.frame_locator(FRAME)
    if mf.locator("body").evaluate(
        """(el,id)=>Array.from(el.querySelectorAll('input[name=mailid][sh]'))
            .some(i => i.value === id)""",
        mid,
    ):
        return
    for _, rows in scan_pages(pg):
        if any(row[0] == mid for row in rows):
            return
    raise MailError("DRAFT_MOVED_OR_MISSING")
