"""store/*.jsonl -> det/00.json .. det/63.json, which the page loads for the agencies in a result,
and the same under det/old/ for tenders published before 2025 (those listed in store/older.tsv.gz).
The file number is the sum of the agency name's character codes modulo 64 (same rule in index.html).
Row: tender id -> [purpose, months, days, start, purpose in English]"""
import glob
import gzip
import json
import os

from parse import months_of

en = json.load(open("store/sow_en.json", encoding="utf-8")) if os.path.exists("store/sow_en.json") else {}
older = set()
if os.path.exists("store/older.tsv.gz"):
    older = {x.split("\t")[0] for x in gzip.open("store/older.tsv.gz", "rt", encoding="utf-8")}
parts = [{} for _ in range(128)]
for f in sorted(glob.glob("store/*.jsonl")):  # a later reading of the same tender wins
    for line in open(f, encoding="utf-8"):
        tid, agency, sow, duration, start = json.loads(line)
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
    every = {}
    for f in sorted(glob.glob("store/list/*.jsonl.gz")):  # a later reading of the same tender wins
        for line in gzip.open(f, "rt", encoding="utf-8"):
            r = json.loads(line)
            every[r[0]] = r
    files, count = {}, {}
    for tid, agency, title, activity, _, published, until, status, portal, ref in sorted(every.values(), key=lambda r: (r[5] or "", r[0]), reverse=True):
        year = (published or "")[:4] or "0000"
        c = count.setdefault(year, {})
        c[str(status)] = c.get(str(status), 0) + 1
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
                   "agencies": sorted({r[1] for r in every.values()})}, f, ensure_ascii=False, indent=0)
    print(len(every), "tenders by name,", sum(len(o["r"]) for o in files.values()), "without a winner")

won = {}
if os.path.exists("store/awards/won.jsonl"):
    won = dict(json.loads(x) for x in open("store/awards/won.jsonl", encoding="utf-8"))
with open("det/won.json", "w", encoding="utf-8") as f:  # earlier rounds: tender id -> [[winner, value], ...]
    f.write("{\n" + ",\n".join(json.dumps(k) + ":" + json.dumps(v, ensure_ascii=False, separators=(",", ":")) for k, v in sorted(won.items())) + "\n}\n")
