"""Awards of tenders that are split into groups. Etimad's plain results page shows one group of them, or "not announced yet".
Its page for a group does not give the group asked for: each request gives the result of any one of the tender's groups, and the
same address gives the same page for a minute (tested 2027-01-02). So a split tender is drawn from, each time with a new address,
until every group has shown a result of its own; or, when some groups look the same (no result yet), until so many draws brought
nothing new that a group left out is very unlikely. Only then are the values kept; until then only the winners' names.
A group's result is known by its list of bidders with their offers, and its winners.
Reads the ids in unsure.json (awarded, and the plain page gave no winner) -> store/awards/groups.jsonl, one line a look:
[id, [[winner, value], ...], number of groups], [] = no winner seen; when that was not reached:
[id, null, number of groups, [names of all winners seen]]. A tender not split (one group, "Default") without a winner:
[id, [], 1, its state on the details page], which tells the cancelled ones.
store/awards/draws.jsonl, the last line of a tender counts: [id, number of groups, [[times seen, result, [[winner, value], ...]], ...], done, day]."""
import glob
import gzip
import hashlib
import json
import math
import os
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from bs4 import BeautifulSoup

from parse import parse_awards

OUT = "store/awards/groups.jsonl"
DRAWS = "store/awards/draws.jsonl"
AT_ONCE = 45  # draws from one tender in one look; the next look goes on from there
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
                names[r[0]] = r[3]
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


def read(site, tid, link_id, day=None):
    """(winners, number of groups) or (None, number of groups, names) when the values are not sure, or None when a page did not come."""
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
    return draw(site, tid, q, ids, day)


def drawn():
    """id -> its last line in draws*.jsonl (readings made outside of the job are in files of their own, so the two never conflict)"""
    lines = [json.loads(x) for p in sorted(glob.glob(DRAWS.replace(".jsonl", "*.jsonl"))) for x in open(p, encoding="utf-8")]
    return {r[0]: r for r in sorted(lines, key=lambda r: (r[3], r[4]))}


def enough(k, seen):
    """Every one of the k groups has shown itself, or a group not seen yet is very unlikely."""
    n = sum(x[0] for x in seen)
    return len(seen) >= k or bool(seen) and n >= k * math.log(50 * k) and min(x[0] for x in seen) > 1


def draw(site, tid, q, ids, day):
    old = drawn().get(tid)
    seen = {x[1]: x for x in old[2]} if old and old[1] == len(ids) and not old[3] else {}
    for i in range(AT_ONCE):
        if enough(len(ids), list(seen.values())):
            break
        page = site.get(RESULTS + q + f"&groupId={ids[i % len(ids)]}&_={int(time.time() * 1000)}")
        if page is None or "<table" not in page and "card-body" not in page:
            break
        rows = sorted([a["supplier"], str(a["offer_value"]), str(a["awarded_value"]), a["is_winner"]] for a in parse_awards(page))
        key = hashlib.md5(json.dumps(rows).encode()).hexdigest()[:10] if rows else "-"
        seen.setdefault(key, [0, key, winners(page)])[0] += 1
    seen = list(seen.values())
    if not seen:
        return None
    done = enough(len(ids), seen)
    with open(DRAWS, "a", encoding="utf-8") as f:
        f.write(json.dumps([tid, len(ids), seen, int(done), day], ensure_ascii=False, separators=(",", ":")) + "\n")
    won = [w for x in sorted(seen, key=lambda x: x[1]) for w in x[2]]
    if not won or done and all(w[1] is not None for w in won):
        return (won, len(ids)) if won or done else None
    return None, len(ids), sorted({w[0] for w in won})


def run(site, stop, stop_quick, link_id):
    """The quick ones until stop_quick, the others until stop (earlier)."""
    (old, _, state), start, now = looks(), time.time(), datetime.now(timezone.utc) + timedelta(hours=3)
    ids = json.load(open("unsure.json")) if os.path.exists("unsure.json") else []
    ids = list(dict.fromkeys([t for t, r in seen_late().items() if len(r) > 3 and not r[1]] + ids))
    before = f"{now - timedelta(days=14):%Y-%m-%d}"  # no winner published, not cancelled: looked at again after two weeks
    draws = drawn()

    def due(t):
        have = settled(old.get(t, []))
        if have:  # read before the draws were kept, some group with several winners: which belong together is not known
            return 1 < size(t) != len(have) and t not in draws
        if size(t) > 1:  # split: drawn from until done; one without any result again after two weeks
            return t not in draws or not draws[t][3] or LAST[t] < before
        if have == []:
            return LAST[t] < before and "لغاء" not in state.get(t, "")
        return len(old.get(t, [])) < LOOKS

    todo = [t for t in ids if due(t)]
    # not looked at yet first, and of those the quick ones; then the split ones, few groups first
    todo.sort(key=lambda t: (t in old, not short(t), size(t) > 9, t in draws, size(t) > 3))
    n = failed = 0
    for tid in todo:
        if time.time() > (stop_quick if short(tid) else stop) or failed >= 5:
            break
        got = read(site, tid, link_id, f"{now:%Y-%m-%d}")
        if got is None:
            failed += 1
            continue
        failed = 0
        with open(OUT, "a", encoding="utf-8") as f:
            f.write(json.dumps([tid, *got, *[None] * (3 - len(got)), f"{now:%Y-%m-%d}"], ensure_ascii=False, separators=(",", ":")) + "\n")
        n += 1
    print("groups:", n, "looked at,", len(todo) - n, "waiting,", round(time.time() - start), "s", flush=True)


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
