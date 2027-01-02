"""Nothing reaches the page before this passes. Run from the repository root after collect/build.py; exit code 1 = do not publish.
Checks every text, number, date and count in the files the page uses, and that nothing already published went missing
(det/checked.json keeps the counts of the last files that passed)."""
import collections
import glob
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

from clean import DIGITS, HIDDEN, LETTERS, SHAPES, TALK

faults = collections.defaultdict(list)
TAGS = re.compile(r"&(?:nbsp|amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);|</?(?:br|p|div|span|b|td|tr|table|a|li|ul|strong)\b[^>]*>", re.I)
ID, DAY = re.compile(r"^(?:[^*]|\*@@\*\*){18,24}$"), re.compile(r"^20[012]\d-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])(?:$|T)")
today = f"{datetime.now(timezone.utc) + timedelta(hours=3):%Y-%m-%d}"


def load(name):
    return json.load(open(name, encoding="utf-8"))


def need(ok, rule, what=""):
    if not ok:
        faults[rule].append(str(what)[:160])


def words(s, where, empty=False):
    need(s or empty, "empty text in " + where, s)
    if s:
        need(not (HIDDEN.search(s) or SHAPES.search(s) or TAGS.search(s) or s != " ".join(s.split())), "unclean text in " + where, repr(s))


def english(s, where):
    need(s is None or (s and not LETTERS.search(s) and not TALK.search(s) and s == s.translate(DIGITS)), "bad English in " + where, s)


def value(v, where, t):
    need(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < 1e12, "bad value in " + where, (t, v))


meta, wins, recent, cover = load("meta.json"), load("wins.json"), load("recent.json"), load("cover.json")
A, C = meta["agencies"], meta["activities"]
need(len(A) == len(meta["agenciesEn"]), "agency names and translations differ in length")
need(len(set(A)) == len(A), "an agency name twice", [a for a, n in collections.Counter(A).items() if n > 1][:3])
for a in A:
    words(a, "agencies")
for e in meta["agenciesEn"]:
    english(e, "agencies")

refs, seen = {}, set()
for a, d, title, t, c, name, v, ref in wins:
    need(0 <= a < len(A) and 0 <= c < len(C), "award without agency or activity", t)
    need(DAY.match(d or "") and d[:10] <= today, "bad award date", (t, d))
    need(ID.match(t), "bad tender id", t)
    words(title, "award titles")
    words(name, "winner names")
    value(v, "wins.json", t)
    need((t, name, v) not in seen, "the same winner and value twice in one tender", (t, name, v))
    seen.add((t, name, v))
    need(not ref or refs.setdefault(ref, t) == t, "one reference for two tenders", ref)
won = {w[3] for w in wins}
for r in recent:
    words(r[2], "open tenders")
    need(0 <= r[0] < len(A), "open tender without agency", r[3])
need(len({r[3] for r in recent}) == len(recent), "an open tender twice")
for a, y, total, done in cover:
    need(0 <= done <= total, "more awards read than there are", (A[a], y, total, done))
for name in ("en.json", "store/sow_en.json"):
    for a, e in load(name).items():
        words(a, "translated texts")
        english(e, name)
for d in load("details.json"):
    words(d[2], "details titles")
    words(d[7], "scopes", empty=True)
    for e in d[11:13]:
        english(e, "details.json")

counts = {"awards": len(won)}
if os.path.exists("det/groups.json"):
    g = load("det/groups.json")
    split, over = set(), set(g.get("over", []))
    need(over <= won, "a corrected award that is not there", list(over - won)[:3])
    won -= over
    counts["awards"] = len(won)
    for t, (k, done, results) in g.get("parts", {}).items():
        need(k > 1 and 0 < len(results) <= k, "more results than groups", (t, k, len(results)))
        for x in results:
            for n, v in x:
                words(n, "winners of groups")
                need(v is None or 0 <= v < 1e12, "bad value of a group", (t, v))
    for a, d, title, t, c, name, v, ref, awarded in g["wins"]:
        for s, w in ((a, "agency"), (title, "title"), (name, "winner")):
            words(s, "later awards: " + w)
        value(v, "later awards", t)
        need(t not in won, "an award counted twice", t)
        split.add(t)
    need(over <= split, "a corrected award without its winners", list(over - split)[:3])
    by_t = collections.defaultdict(float)
    for w in g["wins"]:
        by_t[w[3]] += w[6]
    for t, (k, done, results) in g.get("parts", {}).items():
        need(t not in by_t or abs(by_t[t] - sum(v or 0 for x in results for _, v in x)) < 0.02, "the groups do not add up to the award", t)
    need(not split & set(g["names"]), "an award both with and without values", list(split & set(g["names"]))[:3])
    need(not (set(g["gone"]) & (won | split | set(g["names"]))), "an awarded tender marked as cancelled")
    for n in g["names"].values():
        for x in n:
            words(x, "winners without values")
    counts["awards"] += len(split)
    listed, by = set(), 0
    index = load("det/all/index.json")
    files = {os.path.basename(f)[:-5] for f in glob.glob("det/all/*.json")} - {"index"}
    need(set(index["files"]) <= files, "a file of the list is missing", list(set(index["files"]) - files)[:3])
    for f in index["files"]:
        o = load(f"det/all/{f}.json")
        for a in o["a"]:
            words(a, "list: agency")
            if re.match(r"20\d{6}", a):
                print("NOTE: a partner portal code instead of an agency name, look up its account number:", a)
            need(sum(map(ord, a)) % 16 == int(f[-2:]), "agency in the wrong file", a)
        for a, d, title, t, c, status, until, ref in o["r"]:
            need(a < len(o["a"]) and c < len(o["c"]) and title and (d or "")[:4] == f[:4] and ID.match(t), "bad row in the list", (f, t))
            words(title, "list: title")
            need(t not in listed, "a tender twice in the list", t)
            need(t not in won and t not in split, "a tender with and without a winner", t)
            listed.add(t)
            by += 1
    total = sum(sum(c.values()) for c in index["count"].values())
    need(sum(index["size"].values()) == total, "totals by agency and by year differ", (sum(index["size"].values()), total))
    need(by + len((won | split)) >= total, "tenders missing from the list files", (by, len(won | split), total))
    counts["listed"] = total
    scopes = 0
    for f in glob.glob("det/[0-9]*.json") + glob.glob("det/old/*.json"):
        for t, (sow, months, days, start, e) in load(f).items():
            words(sow, "scopes", empty=True)
            english(e, "scopes")
            need(months is None or 0 < months <= 600 or 0 < (days or 0) < 9, "bad duration", (t, months, days))
            need(not start or DAY.match(start), "bad start date", (t, start))
            scopes += 1
    counts["details"] = scopes
if os.path.exists("det/checked.json"):
    for k, n in load("det/checked.json").items():
        need(counts.get(k, n) >= n * 0.998, "fewer than last time: " + k, (n, counts.get(k)))

if faults:
    for rule, l in faults.items():
        print(f"FAULT {rule}: {len(l)}", *l[:4], sep="\n    ")
    sys.exit(1)
json.dump(counts, open("det/checked.json", "w"))
print("clean:", counts)
