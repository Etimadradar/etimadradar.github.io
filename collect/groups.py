"""Awards of tenders that are split into groups. Etimad's plain results page says "not announced yet" for them; each group has
a page of its own. But Etimad's servers keep a tender's page for some minutes without regard to the group: whoever asks next, for any
group, gets the page that was asked for first (tested 2027-01-02). So only the first request after a pause gives the group asked for.
Here one page of each tender is read at a time, at least WAIT apart, going round all tenders. Values are kept when every group was
read and all results differ; groups whose results look the same (two without a result, say) are read until two readings in a row agree.
Until then only the winners' names are kept.
Reads the ids in unsure.json (awarded, and the plain page gave no winner) -> store/awards/groups.jsonl, one line a look:
[id, [[winner, value], ...], number of groups], [] = no winner seen; when that was not reached:
[id, null, number of groups, [names of all winners seen]]. Without a winner: [id, [], number of groups, its state].
store/awards/reads.jsonl: [id, [ids of its groups], group read or "", result, [[winner, value], ...], time]; "-" = no result shown."""
import glob
import gzip
import hashlib
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from bs4 import BeautifulSoup

from parse import parse_awards

OUT = "store/awards/groups.jsonl"
READS = "store/awards/reads.jsonl"
WAIT = 45 * 60  # seconds between two requests for one tender
RESULTS = "/Tender/GetAwardingResultsForVisitorViewComponenet?tenderIdStr="
LOOKS = 3  # looks at a tender before its answer without a winner is left as it is
AGAIN = 2  # looks without any winner, in different rounds, before the page says "not published"


def winners(html):
    return [[" ".join(a["supplier"].split()), a["awarded_value"]] for a in parse_awards(html) if a["is_winner"]]


LAST, SIZE = {}, {}  # id -> day of its last look, and its number of groups then; filled by looks()


def size(tid):
    return SIZE.get(tid, 1)


def looks():
    """id -> its lines so far, id -> names of the winners whose values are not sure, id -> state of those without a winner."""
    out, names, state = {}, {}, {}
    LAST.clear()
    SIZE.clear()
    for p in sorted(glob.glob(OUT.replace(".jsonl", "*.jsonl"))):
        for x in open(p, encoding="utf-8"):
            r = json.loads(x)
            out.setdefault(r[0], []).append(r[1])
            SIZE[r[0]] = r[2]
            LAST[r[0]] = r[4] if len(r) > 4 else "2026-12-31"
            if r[1] is None:
                names[r[0]] = sorted({*names.get(r[0], []), *r[3]})
            elif len(r) > 3 and r[3]:
                state[r[0]] = r[3]
                out[r[0]] = [[]] * AGAIN  # the plain page was empty on the Mac and again here
    return out, names, state


def settled(l):
    """The winners of a tender from its lines; [] = looked at often enough, none published; None = not known."""
    won = next((w for w in reversed(l) if w), None)
    return won or ([] if sum(w == [] for w in l) >= AGAIN else None)


def short(tid):
    """The id lost a space at its start; before 2026-12-30 20:00 the Mac read these with the broken id."""
    return len(tid.replace("*@@**", "+")) < 24


def read(site, tid, link_id):
    """(winners, number of groups), (None, number of groups, []) for a split one, or None when a page did not come."""
    q = quote(link_id(tid), safe="")
    if short(tid):  # its plain page was asked for with a broken id before, so it most likely has the winners
        page = site.get(RESULTS + q)
        if page is None or winners(page):
            return page and (winners(page), 1)
    page = site.get("/Tender/GetAwardingTenderGroupsForVisitorViewComponent?tenderIdStr=" + q)
    if page is None:
        return None
    ids = list(dict.fromkeys(re.findall(r'data-id="(\d+)"', page)))
    if len(ids) < 2:
        page = site.get(RESULTS + q)
        won = winners(page) if page is not None else None
        if won or page is None:
            return won and (won, len(ids))
        page = site.get("/Tender/DetailsForVisitor?STenderId=" + q)
        m = re.search(r"حالة المنافسة\s+(.+?)\s+(?:مدة العقد|هل التأمين)", " ".join(BeautifulSoup(page or "", "html.parser").get_text(" ").split()))
        return ([], len(ids), m[1]) if m else None
    note(tid, ids, "", "", [], 0)
    return None, len(ids), []


def note(tid, ids, group, key, won, when):
    with open(READS, "a", encoding="utf-8") as f:
        f.write(json.dumps([tid, ids, group, key, won, int(when)], ensure_ascii=False, separators=(",", ":")) + "\n")


def reads():
    """id -> {ids: its groups, r: {group: [[result, winners], ...]}, last: time of the last request}. The files are reads*.jsonl:
    readings made outside of the job are in files of their own, so the two never conflict."""
    lines = [json.loads(x) for p in glob.glob(READS.replace(".jsonl", "*.jsonl")) for x in open(p, encoding="utf-8")]
    out = {}
    for tid, ids, group, key, won, when in sorted(lines, key=lambda r: r[5]):
        x = out.setdefault(tid, {"ids": ids, "r": {}, "last": 0})
        x["ids"], x["last"] = ids, when
        if group:
            x["r"].setdefault(group, []).append([key, won])
    return out


def missing(x):
    """The groups of a tender still to be read; none = its results are sure."""
    left = [g for g in x["ids"] if g not in x["r"]]
    if left:
        return left
    last = [x["r"][g][-1][0] for g in x["ids"]]
    return [g for g, k in zip(x["ids"], last) if last.count(k) > 1 and [r[0] for r in x["r"][g][-2:]] != [k, k]]


def results(x):
    """[[number of the group, [[winner, value], ...]], ...] of the groups with a result, from their last readings"""
    return [[i, x["r"][g][-1][1]] for i, g in enumerate(x["ids"], 1) if g in x["r"] and x["r"][g][-1][1]]


def group(site, tid, x, link_id):
    """Reads one more group of a split tender. -> line for groups.jsonl, or None when there is nothing to add yet; False = no page."""
    g = missing(x)[0]
    page = site.get(RESULTS + quote(link_id(tid), safe="") + f"&groupId={g}&_={int(time.time() * 1000)}")
    if page is None or "<table" not in page and "card-body" not in page:
        return False
    rows = sorted([a["supplier"], str(a["offer_value"]), str(a["awarded_value"]), a["is_winner"]] for a in parse_awards(page))
    key, won = hashlib.md5(json.dumps(rows).encode()).hexdigest()[:10] if rows else "-", winners(page)
    note(tid, x["ids"], g, key, won, time.time())
    before = results(x)
    x["r"].setdefault(g, []).append([key, won])
    x["last"] = time.time()
    now = results(x)
    if not missing(x):
        all_ = [w for _, l in now for w in l]
        if all(w[1] is not None for w in all_):
            return [tid, all_, len(x["ids"]), None if all_ else "مقسمة إلى مجموعات، وما أُعلنت نتيجة أي منها"]
    return [tid, None, len(x["ids"]), sorted({w[0] for _, l in now for w in l})] if now != before else None


def years():
    """id -> year published"""
    out = {}
    for f in sorted(glob.glob("store/list/*.jsonl.gz")):
        for line in gzip.open(f, "rt", encoding="utf-8"):
            r = json.loads(line)
            out[r[0]] = (r[5] or "0")[:4]
    return out


def waiting(year):
    """True while split tenders of this year are not read to the end."""
    old, split, when = looks()[0], reads(), years()
    ids = set(json.load(open("unsure.json"))) if os.path.exists("unsure.json") else set()
    return any(when.get(t) == year and (missing(split[t]) if t in split else size(t) > 1 and len(settled(old.get(t, [])) or []) != size(t))
               for t in ids | set(split))


def run(site, stop, stop_quick, link_id):
    """New tenders first (the quick ones until stop_quick, the others until stop, earlier), then one group each of the split ones."""
    (old, _, state), start, now = looks(), time.time(), datetime.now(timezone.utc) + timedelta(hours=3)
    ids = json.load(open("unsure.json")) if os.path.exists("unsure.json") else []
    ids = list(dict.fromkeys([t for t, r in seen_late().items() if len(r) > 3 and not r[1]] + ids))
    before = f"{now - timedelta(days=14):%Y-%m-%d}"  # no winner published, not cancelled: looked at again after two weeks
    split, year = reads(), years()
    try:  # being read outside of the job right now: two readers would get each other's pages
        hold = set(json.load(open("store/awards/hold.json")))
    except OSError:
        hold = set()

    def due(t):
        if t in hold:
            return False
        have = settled(old.get(t, []))
        if size(t) > 1:
            # before the readings were kept: winners are sure only as many as the groups; anything else is read again
            return t not in split and len(have or []) != size(t)
        if have:
            return False
        if have == []:
            return LAST[t] < before and "لغاء" not in state.get(t, "")
        return len(old.get(t, [])) < LOOKS

    def add(line):
        with open(OUT, "a", encoding="utf-8") as f:
            f.write(json.dumps([*line, *[None] * (4 - len(line)), f"{now:%Y-%m-%d}"], ensure_ascii=False, separators=(",", ":")) + "\n")

    todo = [t for t in ids if due(t)]
    todo.sort(key=lambda t: (-int(year.get(t, 0)), t in old, not short(t)))  # the newest year first, in it those not looked at yet
    n = failed = pages = 0
    for tid in todo:
        if time.time() > stop_quick or failed >= 5:
            break
        if time.time() > stop - (stop - start) / 2 and not short(tid):
            continue
        got = read(site, tid, link_id)
        if got is None:
            failed += 1
            continue
        failed = 0
        n += 1
        if got[0] is not None:
            add([tid, *got])
        elif not old.get(tid):
            add([tid, None, got[1], []])
    split = reads()
    while time.time() < stop and failed < 5:
        ready = [t for t, x in split.items() if t not in hold and missing(x) and x["last"] < time.time() - WAIT]
        if not ready:
            break
        # the newest year first, and in it the one nearest to its end
        tid = min(ready, key=lambda t: (-int(year.get(t, 0)), len(missing(split[t])), split[t]["last"]))
        line = group(site, tid, split[tid], link_id)
        if line is False:
            failed += 1
            split[tid]["last"] = time.time()
            continue
        failed = 0
        pages += 1
        if line:
            add(line)
    left = [len(missing(x)) for x in split.values() if missing(x)]
    print("groups:", n, "looked at,", len(todo) - n, "waiting;", pages, "groups read,", len(left), "split tenders open with", sum(left), "groups,", round(time.time() - start), "s", flush=True)


LATE = "store/awards/late.jsonl"


def states():
    """id -> its latest state number in the lists (0 on a partner portal), and the ids the Mac's own list had as awarded:
    those are read there. Any other awarded tender is new and is read here."""
    state, mac = {}, set()
    for f in sorted(glob.glob("store/list/*.jsonl.gz")):
        for line in gzip.open(f, "rt", encoding="utf-8"):
            r = json.loads(line)
            state[r[0]] = r[7] if not r[8] else 0
            if "0-mac" in f and r[7] == 15:
                mac.add(r[0])
    return state, mac


def seen_late():
    if not os.path.exists(LATE):
        return {}
    return {r[0]: r for r in map(json.loads, open(LATE, encoding="utf-8"))}


def late(site, stop, link_id, new):
    """new: tenders awarded since the Mac's list was made, once each (without a winner here they go on to run()).
    Otherwise: tenders in the last steps before the award, once a week, as some have their winners published although
    the list does not say "awarded" yet. -> late.jsonl: [id, [[winner, value], ...], day looked]."""
    seen, now = seen_late(), datetime.now(timezone.utc) + timedelta(hours=3)
    week, (state, mac) = f"{now - timedelta(days=7):%Y-%m-%d}", states()
    if new:
        todo = [t for t, s in state.items() if s == 15 and t not in mac and (t not in seen or not seen[t][1] and len(seen[t]) < 4)]
    else:
        todo = [t for t, s in state.items() if s in (38, 39) and (t not in seen or not seen[t][1] and seen[t][2] < week)]
    n = won = 0
    for tid in todo:
        if time.time() > stop:
            break
        page = site.get(RESULTS + quote(link_id(tid), safe=""))
        if page is None:
            continue
        w = winners(page)
        with open(LATE, "a", encoding="utf-8") as f:
            f.write(json.dumps([tid, w, f"{now:%Y-%m-%d}"] + [15] * new, ensure_ascii=False, separators=(",", ":")) + "\n")
        n, won = n + 1, won + bool(w)
    print("new awards:" if new else "late:", n, "looked at,", won, "with winners,", len(todo) - n, "waiting", flush=True)
