"""Read purpose, duration and work start of public Etimad tenders, in the order of store/queue.tsv
(tender id <TAB> agency), after what first() puts ahead (the queue has open first, then training, recruitment and consulting, then 2026, then older). Two requests per tender, one every PACE seconds, so that this job and the
collector on the Mac together stay inside Etimad's limit. A 429 is always waited out as Etimad states.
Appends to store/<date>.jsonl: [id, agency, purpose, duration, start]. Safe to stop and rerun.
Usage: python collect/collect.py [minutes]"""
import glob
import gzip
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

import groups
import lists
from parse import parse_awards, parse_details, parse_start

BASE = "https://tenders.etimad.sa"
PACE = 6.8
JS = """async p => {const r = await fetch(p, {headers: {"X-Requested-With": "XMLHttpRequest"}, signal: AbortSignal.timeout(45000)});
return [r.status, await r.text(), r.headers.get("retry-after") || ""]}"""


def link_id(tid):
    """Ids are 24 characters ("*@@**" stands for one). Some begin with a space that was lost when the list was saved."""
    return " " * (24 - len(tid.replace("*@@**", "+"))) + tid


class Stop(Exception):
    pass


class Site:
    def __init__(self, pw):
        self.page, self.last, self.bad = pw.chromium.launch().new_page(locale="ar-SA"), 0, 0
        self.open()

    def open(self):
        self.page.goto(BASE + "/Tender/AllTendersForVisitor", wait_until="commit", timeout=60_000)
        self.page.wait_for_timeout(15_000)

    def get(self, path):
        for attempt in range(4):
            time.sleep(max(0, self.last + PACE - time.time()))
            self.last = time.time()  # from start to start: never more than one request per PACE seconds
            try:
                status, body, wait = self.page.evaluate(JS, path)
            except PlaywrightError as e:
                status, body, wait = 0, str(e), ""
            blocked = "Request Rejected" in body or "bobcmn" in body
            if status == 200 and not blocked:
                self.bad = 0
                return body
            print("HTTP", status, "blocked" if blocked else "", "retry-after", wait, flush=True)
            if status == 403 or blocked:  # refused: stop, never push on
                self.bad += 1
                if self.bad >= 2:
                    raise Stop("Etimad refuses this job")
            if status == 429:
                time.sleep(int(wait) + 1 if re.fullmatch(r"\d+", wait) else 40 * (attempt + 1))
            elif status == 0 and attempt:  # sent to the sign-in page, or offline: main() tells which
                return None
            else:
                time.sleep(20 * (attempt + 1))
                try:
                    self.open()
                except PlaywrightError:
                    pass
        return None


def awards(site, stop):
    """Winners of the earlier rounds shown beside open tenders (hist.json), newest first -> store/awards/won.jsonl."""
    path = "store/awards/won.jsonl"
    try:
        past = {p[2]: p[0] or "" for v in json.load(open("hist.json", encoding="utf-8")).values() for p in v[2] if not p[4]}
    except OSError:
        return
    if os.path.exists(path):
        for x in open(path, encoding="utf-8"):
            past.pop(json.loads(x)[0], None)
    os.makedirs("store/awards", exist_ok=True)
    n = failed = 0
    for tid in sorted(past, key=past.get, reverse=True):
        if time.time() > stop or failed >= 5:
            break
        page = site.get("/Tender/GetAwardingResultsForVisitorViewComponenet?tenderIdStr=" + quote(link_id(tid), safe=""))
        if page is None:
            failed += 1
            continue
        failed = 0
        won = [[" ".join(a["supplier"].split()), a["awarded_value"]] for a in parse_awards(page) if a["is_winner"]]
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps([tid, won], ensure_ascii=False, separators=(",", ":")) + "\n")
        n += 1
    print(n, "earlier awards read,", len(past) - n, "left", flush=True)


def first():
    """What the page shows before anything else: the biggest awards of every year, open tenders, their latest earlier
    round, then each agency's 8 biggest awards, in all years and in each year. -> [[tender id, agency], ...]"""
    def load(name):
        return json.load(open(name, encoding="utf-8"))
    try:
        names, wins, recent, hist = load("meta.json")["agencies"], load("wins.json"), load("recent.json"), load("hist.json")
    except OSError:
        return []
    wins.sort(key=lambda w: -(w[6] or 0))
    seen, place = {}, {}
    for w in wins:
        if w[3] in place:
            continue
        ranks = []
        for key in ("all",), ("all", w[1][:4]), (w[0],), (w[0], w[1][:4]):
            seen[key] = seen.get(key, 0) + 1
            ranks.append(seen[key])
        place[w[3]] = (min(ranks[:2]), min(ranks[2:]), names[w[0]])
    today = f"{datetime.now(timezone.utc) + timedelta(hours=3):%Y-%m-%d}"
    live = {r[3]: names[r[0]] for r in recent if r[6] >= today}
    try:  # open tenders that came out after the Mac's last look
        live |= {r[3]: r[0] for r in load("det/groups.json")["open"]}
    except (OSError, KeyError):
        pass
    out = [[t, a] for t, (top, _, a) in place.items() if top <= 8] + [[t, a] for t, a in live.items()]
    for t, (_, _, rounds) in hist.items():
        if t in live and rounds:
            out.append([max(rounds, key=lambda p: (p[3], p[0] or ""))[2], live[t]])
    return out + [[t, a] for t, (_, rank, a) in sorted(place.items(), key=lambda x: x[1][1]) if rank <= 8]


def main(minutes):
    stop = time.time() + minutes * 60
    done = set()
    for f in glob.glob("store/*.jsonl"):
        done |= {json.loads(x)[0] for x in open(f, encoding="utf-8")}
    queue = first() + [x.rstrip("\n").split("\t") for x in open("store/queue.tsv", encoding="utf-8")]
    if os.path.exists("store/older.tsv.gz"):  # 2024 back to 2019, once the queue is done
        queue += [x.rstrip("\n").split("\t") for x in gzip.open("store/older.tsv.gz", "rt", encoding="utf-8")]
    queue = list({q[0]: q for q in queue}.values())
    skip = {}  # tenders that gave nothing while the site was fine: tried again after a week
    try:
        skip = dict(x.split()[::-1] for x in open("store/skip.txt", encoding="utf-8"))
    except OSError:
        pass
    week = f"{datetime.now(timezone.utc) - timedelta(days=7):%Y-%m-%d}"
    todo = [q for q in queue if q[0] not in done and skip.get(quote(q[0], safe=""), "") < week]
    print(len(todo), "tenders left", flush=True)
    if not todo:
        return
    out = f"store/{datetime.now(timezone.utc):%Y-%m-%d}.jsonl"
    n = failed = in_a_row = 0
    with sync_playwright() as pw:
        site = Site(pw)
        # what is new comes first: names and states of the last weeks, then the winners of newly awarded tenders;
        # then winners of tenders split into groups, and the names of older days, which leave a tenth of the round to the rest
        today = (datetime.now(timezone.utc) + timedelta(hours=3)).date()
        lists.newest(site)
        lists.run(site, lambda day: stop - minutes * 15 if day == "ahead" or (today - day).days < lists.RECENT else 0)
        groups.late(site, stop - minutes * 15, link_id, True)
        share = 8 if groups.waiting("2026") else 20  # dan asked for 2026 to be closed first
        groups.run(site, stop - minutes * share, stop - minutes * 15, link_id)
        groups.late(site, stop - minutes * 10, link_id, False)
        lists.run(site, lambda day: stop - minutes * 6)
        awards(site, stop - minutes * 12)  # at most 80% of the time; the rest goes to tender details
        for tid, agency in todo:
            if time.time() > stop:
                break
            q = quote(link_id(tid), safe="")
            page = site.get("/Tender/DetailsForVisitor?STenderId=" + q)
            sow, duration = parse_details(page) if page else (None, None)
            dates = site.get("/Tender/GetTenderDatesViewComponenet?tenderIdStr=" + q) if sow or duration else None
            if dates is None:  # not stored, so a later run reads it again
                failed += 1
                in_a_row += 1
                if in_a_row >= 3 and not site.get("/Tender/AllSupplierTendersForVisitorAsync?PageSize=1&PageNumber=1"):
                    raise Stop("Etimad does not answer")
                if in_a_row >= 15:
                    raise Stop("fifteen tenders in a row gave nothing")
                with open("store/skip.txt", "a", encoding="utf-8") as f:
                    f.write(f"{datetime.now(timezone.utc):%Y-%m-%d} {quote(tid, safe='')}\n")
                continue
            in_a_row = 0
            with open(out, "a", encoding="utf-8") as f:
                f.write(json.dumps([tid, agency, " ".join((sow or "").split())[:1500] or None, duration, parse_start(dates)],
                                   ensure_ascii=False, separators=(",", ":")) + "\n")
            n += 1
    print(n, "read,", failed, "failed", flush=True)


if __name__ == "__main__":
    try:
        main(int(sys.argv[1]) if len(sys.argv) > 1 else 50)
    except Stop as e:
        print("stopped:", e, flush=True)
        sys.exit(1)
