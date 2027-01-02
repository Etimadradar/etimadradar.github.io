"""store/*.jsonl -> det/00.json .. det/63.json, which the page loads for the agencies in a result,
and the same under det/old/ for tenders published before 2025 (those listed in store/older.tsv.gz).
The file number is the sum of the agency name's character codes modulo 64 (same rule in index.html).
Row: tender id -> [purpose, months, days, start, purpose in English]"""
import glob
import gzip
import json
import os
from datetime import datetime, timedelta, timezone

import groups
from clean import text
from parse import months_of

en = json.load(open("store/sow_en.json", encoding="utf-8")) if os.path.exists("store/sow_en.json") else {}
older = set()
if os.path.exists("store/older.tsv.gz"):
    older = {x.split("\t")[0] for x in gzip.open("store/older.tsv.gz", "rt", encoding="utf-8")}
# every tender by name (a later reading wins) and the day it was read
every, read = {}, {}
for f in sorted(glob.glob("store/list/*.jsonl.gz")):
    stamp = os.path.basename(f)[:12]  # UTC in the name, Riyadh days in days.json; the Mac's list counts as older than all
    day = f"{datetime.strptime(stamp, '%Y%m%d%H%M') + timedelta(hours=3):%Y%m%d}" if stamp.isdigit() else ""
    for line in gzip.open(f, "rt", encoding="utf-8"):
        r = json.loads(line)
        r[1:5] = map(text, r[1:5])
        every[r[0]] = r
        read[r[0]] = day
# Etimad renamed some accounts and shows one account under two names. Only pairs checked by hand are joined: one account
# number in Etimad's own list of accounts, and tenders under the old name come up under that number. {old: [name now, number]}
alias = {old: new[0] for old, new in json.load(open("store/renamed.json", encoding="utf-8")).items()}
if every:
    meta = json.load(open("meta.json", encoding="utf-8"))["agencies"]
    pairs = {(meta[w[0]], every[w[3]][1]) for n in ("wins", "recent") for w in json.load(open(n + ".json", encoding="utf-8")) if w[3] in every}
    print("not checked yet, kept apart:", sorted((a, b) for a, b in pairs if alias.get(a, a) != alias.get(b, b)))
    for r in every.values():
        r[1] = alias.get(r[1], r[1])
parts = [{} for _ in range(128)]
for f in sorted(glob.glob("store/*.jsonl")):  # a later reading of the same tender wins
    for line in open(f, encoding="utf-8"):
        tid, agency, sow, duration, start = json.loads(line)
        agency, sow = text(agency), text(sow)
        agency = alias.get(agency, agency)
        months, days = months_of(duration)
        parts[sum(map(ord, agency)) % 64 + 64 * (tid in older)][tid] = [sow, months, days, start, en.get(sow)]
os.makedirs("det/old", exist_ok=True)
# contract durations alone, for the lists: first 13 characters of the tender id (enough to tell all apart) -> months, minus days when stated in days, 0 = none published
dur = {}
if os.path.exists("details.json"):  # read on the Mac
    dur = {d[3]: -d[9] if d[9] and d[9] % 365 else d[8] or 0 for d in json.load(open("details.json", encoding="utf-8")) if d[7] or d[8]}
for p in parts:
    dur.update({k: -v[2] if v[2] and v[2] % 365 else v[1] or 0 for k, v in p.items()})
with open("det/dur.json", "w", encoding="utf-8") as f:
    f.write("{\n" + ",\n".join(json.dumps(k[:13]) + ":" + json.dumps(v) for k, v in sorted(dur.items())) + "\n}\n")
for i, p in enumerate(parts):
    with open(f"det/{i:02}.json" if i < 64 else f"det/old/{i - 64:02}.json", "w", encoding="utf-8") as f:
        f.write("{\n" + ",\n".join(json.dumps(k) + ":" + json.dumps(v, ensure_ascii=False, separators=(",", ":")) for k, v in sorted(p.items())) + "\n}\n")
print(sum(map(len, parts)), "tenders,", sum(v[4] is not None for p in parts for v in p.values()), "with English purpose")

# every tender by name -> det/all/<year published>-<agency's file number % 16>.json, and what they hold in det/all/index.json
# Row: [agency, published, title, id, activity, status, offers until, reference]; agency and activity count in the file's own lists.
if glob.glob("store/list/*.jsonl.gz"):
    known = {w[3] for w in json.load(open("wins.json", encoding="utf-8"))}  # these have a winner on the page already
    # winners read group by group (collect/groups.py) after the Mac's last export -> det/groups.json, as rows of wins.json with names
    looked, names, state = groups.looks()
    # split tenders: [number of groups, all known?, [[[winner, value], ...] per group with a result]]
    draws = {t: d for t, d in groups.drawn().items() if t in every}
    parts_of = {t: [d[1], d[3], [[[text(n), v] for n, v in x[2]] for x in sorted(d[2], key=lambda x: x[1]) if x[2]]] for t, d in draws.items()}
    # the plain page gave the Mac one group only of these: what all groups give takes the place of its rows
    mac_rows = {}
    for w in json.load(open("wins.json", encoding="utf-8")):
        if w[3] in draws and draws[w[3]][3]:
            mac_rows.setdefault(w[3], []).append([w[5], w[6]])
    over = [t for t, l in mac_rows.items() if parts_of[t][2] and sorted(map(str, l)) != sorted(str(w) for x in parts_of[t][2] for w in x)
            and all(w[1] for x in parts_of[t][2] for w in x)]
    known -= set(over)
    split = {t: w for t, l in looked.items() if (w := groups.settled(l)) is not None and t in every and t not in known}
    split |= {t: [w for x in parts_of[t][2] for w in x] for t in over}
    if os.path.exists(groups.LATE):
        for x in open(groups.LATE, encoding="utf-8"):
            t, w = json.loads(x)[:2]
            if w and t in every and t not in known and t not in parts_of:
                split[t] = w
    # a group that Etimad gives at 0 riyals: no value to show; a winner with no other value is kept by name only
    for t, w in list(split.items()):
        good = [x for x in w if x[1]]
        if w and len(good) < len(w):
            if {x[0] for x in good} >= {x[0] for x in w}:
                split[t] = good
            else:
                names[t] = list(dict.fromkeys(x[0] for x in w))
                del split[t]
    # closed tenders that a later reading of their deadline day (and of the days ahead, had it moved) no longer has:
    # Etimad took them off its list; 10 of 10 looked up on 2026-12-31 were cancelled
    seen_on = {k: v.replace("-", "") for k, v in (json.load(open("store/list/days.json")) if os.path.exists("store/list/days.json") else {}).items()}
    gone = [t for t, r in every.items() if r[7] != 15 and not r[8] and t not in known and t not in split
            and read[t] < min(seen_on.get((r[6] or "")[:10], ""), seen_on.get("ahead", ""))]
    rows = [[every[t][1], every[t][5], every[t][2], t, every[t][3] or "-", text(n), v, every[t][9], int(every[t][7] == 15)] for t, w in split.items() for n, v in w]
    # open tenders that came out after the Mac's last look, as rows of recent.json with names
    seen, now = {r[3] for r in json.load(open("recent.json", encoding="utf-8"))}, (datetime.now(timezone.utc) + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M")
    fresh = [[r[1], r[5], r[2], r[0], r[3] or "-", -1, r[6], r[9]] for r in every.values() if r[7] == 4 and not r[8] and (r[6] or "") >= now and r[0] not in seen]
    # awarded since the Mac's list was made, per agency and year, to add to cover.json; once the Mac has made a new list it counts them itself
    since, mac = {}, groups.states()[1]
    if sum(c[2] for c in json.load(open("cover.json", encoding="utf-8"))) <= len(mac) + 50:
        for t, r in every.items():
            if r[7] == 15 and t not in mac:
                k = (r[1], (r[5] or "")[:4])
                since[k] = since.get(k, 0) + 1
    more = [[a, y, n] for (a, y), n in since.items()]
    # split tenders whose winners are known by name only (groups.py): read, but their value is in no total
    for t, l in looked.items():  # read whole before the draws were kept: each winner had a group of its own
        if t in split and t not in parts_of and 1 < groups.size(t) == len(split[t]):
            parts_of[t] = [groups.size(t), 1, [[[text(n), v]] for n, v in split[t]]]
    parts_of = {t: p for t, p in parts_of.items() if p[0] > 1 and p[2]}
    named = {t: n for t, n in names.items() if n and t not in split and t not in known}
    some = {}
    for t in named:
        if t in every and every[t][7] == 15:
            k = (every[t][1], (every[t][5] or "")[:4])
            some[k] = some.get(k, 0) + 1
    with open("det/groups.json", "w", encoding="utf-8") as f:
        json.dump({"wins": rows, "none": [[t, state.get(t), every[t][1], every[t][5]] for t, w in split.items() if not w], "open": fresh, "gone": gone, "cover": more, "alias": alias, "parts": parts_of, "over": over, "names": {t: [text(x) for x in n] for t, n in named.items()}, "named": [[a, y, n] for (a, y), n in some.items()]}, f, ensure_ascii=False, separators=(",", ":"))
    known |= {r[3] for r in rows}
    files, count, size = {}, {}, {}
    for tid, agency, title, activity, _, published, until, status, portal, ref in sorted(every.values(), key=lambda r: (r[5] or "", r[0]), reverse=True):
        year = (published or "")[:4] or "0000"
        c = count.setdefault(year, {})
        c[str(status)] = c.get(str(status), 0) + 1
        size[agency] = size.get(agency, 0) + 1
        if tid in known:
            continue
        o = files.setdefault(f"{year}-{sum(map(ord, agency)) % 16:02}", {"a": {}, "c": {}, "r": []})
        o["r"].append([o["a"].setdefault(agency, len(o["a"])), published, title, tid, o["c"].setdefault(activity or "-", len(o["c"])), -status if portal else status, until, ref])
    os.makedirs("det/all", exist_ok=True)
    for name, o in files.items():
        with open(f"det/all/{name}.json", "w", encoding="utf-8") as f:
            f.write('{"a":' + json.dumps(list(o["a"]), ensure_ascii=False) + ',\n"c":' + json.dumps(list(o["c"]), ensure_ascii=False) + ',\n"r":[\n'
                    + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in o["r"]) + "\n]}\n")
    days = json.load(open("store/list/days.json")) if os.path.exists("store/list/days.json") else {}
    with open("det/all/index.json", "w", encoding="utf-8") as f:
        json.dump({"count": count, "files": {n: os.path.getsize(f"det/all/{n}.json") for n in sorted(files)}, "days": len(days), "from": min((d for d in days if d != "ahead"), default=None),
                   "agencies": sorted(size), "size": size}, f, ensure_ascii=False, indent=0)
    print(len(every), "tenders by name,", sum(len(o["r"]) for o in files.values()), "without a winner")

won = {}
if os.path.exists("store/awards/won.jsonl"):
    won = {t: [[text(n), *v] for n, *v in w] if w else w for t, w in map(json.loads, open("store/awards/won.jsonl", encoding="utf-8"))}
with open("det/won.json", "w", encoding="utf-8") as f:  # earlier rounds: tender id -> [[winner, value], ...]
    f.write("{\n" + ",\n".join(json.dumps(k) + ":" + json.dumps(v, ensure_ascii=False, separators=(",", ":")) for k, v in sorted(won.items())) + "\n}\n")
