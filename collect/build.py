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

won = {}
if os.path.exists("store/awards/won.jsonl"):
    won = dict(json.loads(x) for x in open("store/awards/won.jsonl", encoding="utf-8"))
with open("det/won.json", "w", encoding="utf-8") as f:  # earlier rounds: tender id -> [[winner, value], ...]
    f.write("{\n" + ",\n".join(json.dumps(k) + ":" + json.dumps(v, ensure_ascii=False, separators=(",", ":")) for k, v in sorted(won.items())) + "\n}\n")
