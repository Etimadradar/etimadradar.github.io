"""Put open tenders from recent.json that store/queue.tsv lacks at its top. Run from the repository root after a data update."""
import hashlib
import json

agencies = json.load(open("meta.json", encoding="utf-8"))["agencies"]
queue = open("store/queue.tsv", encoding="utf-8").readlines()
known = {x.split("\t")[0] for x in queue}
new = [(r[3], agencies[r[0]]) for r in json.load(open("recent.json", encoding="utf-8")) if r[3] not in known]
new.sort(key=lambda x: hashlib.sha1(x[0].encode()).hexdigest())
with open("store/queue.tsv", "w", encoding="utf-8") as f:
    f.writelines([f"{t}\t{a}\n" for t, a in new] + queue)
print(len(new), "added")
