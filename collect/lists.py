"""Every public tender on Etimad by name, awarded or not -> store/list/<time>.jsonl.gz
Row: [id, agency, title, activity, type, published, offers until, status number, on a partner portal, reference].
A search shows visitors 5 pages of 24, so each day of the offers deadline is read from both ends of its list
(240 rows); a fuller day is split by tender type. store/list/days.json: day -> when it was last read."""
import gzip
import json
import os
import time
from datetime import date, datetime, timedelta, timezone

SIZE, PAGES = 24, 5
TYPES = (2, 1, 11, 10, 9, 4, 15, 5, 14, 6, 7, 12, 13)
FIRST = date(2019, 1, 1)
STATE = "store/list/days.json"


class NoAnswer(Exception):
    pass


def text(v):
    return " ".join(str(v or "").split())


def page(site, params, number, sort):
    body = site.get(f"/Tender/AllSupplierTendersForVisitorAsync?PageSize={SIZE}&PageNumber={number}&{params}"
                    + ("&Sort=SubmitionDate&SortDirection=ASC" if sort else ""))
    try:
        d = json.loads(body)
        return d.get("data") or [], d.get("totalCount") or 0
    except (TypeError, ValueError):
        raise NoAnswer(params) from None


def search(site, params, rows, stop):
    """Adds what the search shows to rows; returns (total, found)."""
    here, total = {}, 0
    for sort in (0, 1):
        for n in range(1, PAGES + 1):
            if time.time() > stop:
                raise NoAnswer("time is up")
            data, total = page(site, params, n, sort)
            if total > 2 * SIZE * PAGES:
                return total, 0  # too many: the caller splits it
            here |= {x["tenderIdString"].strip(): x for x in data if x.get("tenderIdString")}
            if len(here) >= total or len(data) < SIZE:
                break
        if len(here) >= total:
            break
    rows |= here
    return total, len(here)


def span(site, start, end, rows, stop):
    params = f"TenderCategory=0&FromLastOfferPresentationDateString={start}&ToLastOfferPresentationDateString={end}"
    total, found = search(site, params, rows, stop)
    if total <= 2 * SIZE * PAGES:
        return total - found
    if start < end:
        mid = start + (end - start) // 2
        return span(site, start, mid, rows, stop) + span(site, mid + timedelta(days=1), end, rows, stop)
    left = total
    for kind in TYPES:
        if left <= 0:
            break
        left -= search(site, f"{params}&TenderTypeId={kind}", rows, stop)[1]
    return left


def plan(done, today):
    """Days to read, in order: 2026 on, then the last weeks again every day, then older years, then older days every month."""
    days = [today - timedelta(days=i) for i in range((today - FIRST).days + 1)]
    age = {d: (today - date.fromisoformat(done[str(d)])).days if str(d) in done else None for d in days}
    ahead = [] if done.get("ahead") == str(today) else ["ahead"]
    new = [d for d in days if age[d] is None]
    return (ahead + [d for d in new if d >= date(2026, 1, 1)] + [d for d in days[:45] if age[d]]
            + [d for d in new if d < date(2026, 1, 1)] + [d for d in days[45:500] if (age[d] or 0) >= 30])


def run(site, stop):
    """stop(day) -> the time to stop at for that day."""
    os.makedirs("store/list", exist_ok=True)
    done = json.load(open(STATE)) if os.path.exists(STATE) else {}
    today, rows, n, short = (datetime.now(timezone.utc) + timedelta(hours=3)).date(), {}, 0, 0
    for d in plan(done, today):
        a, b = (today + timedelta(days=1), today + timedelta(days=1500)) if d == "ahead" else (d, d)
        if time.time() > stop(d):
            break
        try:
            missing = span(site, a, b, rows, stop(d))
        except NoAnswer as e:
            print("list stopped at", d, e, flush=True)
            break
        if missing > 0:
            short += missing
            print("list:", d, missing, "not shown", flush=True)
        done[str(d)] = str(today)
        n += 1
    if rows:
        with gzip.open(f"store/list/{datetime.now(timezone.utc):%Y%m%d%H%M%S}.jsonl.gz", "wt", encoding="utf-8") as f:
            for i, x in rows.items():
                f.write(json.dumps([i, text(x.get("agencyName")), text(x.get("tenderName")), text(x.get("tenderActivityName")), text(x.get("tenderTypeName")),
                                    (x.get("submitionDate") or "")[:10], (x.get("lastOfferPresentationDate") or "")[:16], x.get("tenderStatusId"),
                                    int(bool(x.get("isUGRP"))), x.get("referenceNumber")], ensure_ascii=False, separators=(",", ":")) + "\n")
        json.dump(done, open(STATE, "w"), indent=0, sort_keys=True)
    print(f"list: {n} days, {len(rows)} tenders, {short} not shown", flush=True)
    return n
