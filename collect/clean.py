"""Cleans what Etimad and the translation leave in the texts, before a data update is committed. Run from the repository root
after the Mac's files are copied, and import text() wherever names or titles of the list are read.

- text(): no HTML codes (&nbsp;), no invisible direction marks, Arabic letter shapes as plain letters, single spaces. Words never change.
- English: store/en_fix.json (made by hand) goes first; a translation that left Arabic letters in, talks about itself, or has a
  number that the Arabic does not have is dropped, so the page says "not ready yet" instead of showing it."""
import html
import json
import re
import unicodedata

SHAPES = re.compile("[\ufb50-\ufdff\ufe70-\ufefc]")
HIDDEN = re.compile("[\x00-\x08\x0b-\x1f\x7f\u00ad\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff\ufffd]")
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫", "01234567890123456789.")
LETTERS = re.compile("[\u0600-\u065f\u066a-\u06ef\u06fa-\u06ff\ufb50-\ufdff\ufe70-\ufefc]")
TALK = re.compile(r"\(\s*note\b|\bas an ai\b|\bi cannot\b|\bi'm sorry\b|\bhere is the translation\b|```|\\n", re.I)
# number words: "السابعة والأربعون" is rightly "47th"
WORDS = re.compile("عشر|عاشر|حاد[يى]|ثان[يى]|ثالث|رابع|خامس|سادس|سابع|ثامن|تاسع|ثلاث|[أا]ربع|خمس|ست[ةهي ]|ستون|سبع|ثمان|تسع|مائ|مئ|[أا]لف|مليون|اثن|إثن|نصف|صفر")


def text(s):
    if not s:
        return s
    if "&" in s:
        s = re.sub(r"&(?:[a-zA-Z]+|#\d+|#x[0-9a-fA-F]+);", lambda m: html.unescape(m[0]), s)
    s = SHAPES.sub(lambda m: unicodedata.normalize("NFKC", m[0]), s)
    return " ".join(HIDDEN.sub("", s).split())


def numbers(s):
    s = re.sub(r"(?<=\d)[,٬.،](?=\d{3}(?!\d))", "", s.translate(DIGITS))
    return {x.lstrip("0") or "0" for x in re.findall(r"\d+", s)}


def english(arabic, e):
    """The translation cleaned, or None when it can't be trusted."""
    e = text(e or "").translate(DIGITS)
    if not e or LETTERS.search(e) or TALK.search(e):
        return None
    have = numbers(arabic)
    plain = re.sub(r"\D", "", arabic.translate(DIGITS))
    for n in numbers(e) - have:
        if len(n) == 1 or n in plain or WORDS.search(arabic) or (n.endswith("000") and n[:-3] in have):
            continue
        return None
    return e


def deep(x):
    return text(x) if isinstance(x, str) else [deep(v) for v in x] if isinstance(x, list) else {k: deep(v) for k, v in x.items()} if isinstance(x, dict) else x


def main():
    def load(name):
        return json.load(open(name, encoding="utf-8"))

    def save(name, data):
        with open(name, "w", encoding="utf-8") as f:
            # one record per line, as the Mac writes them, so that an update changes only its own lines
            one = lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":"))
            if name == "meta.json":
                json.dump(data, f, ensure_ascii=False, indent=0)
            elif isinstance(data, dict):
                f.write("{\n" + ",\n".join(one(k) + ":" + one(v) for k, v in data.items()) + "\n}")
            else:
                f.write("[\n" + ",\n".join(map(one, data)) + "\n]")

    fix = {text(k): v for k, v in load("store/en_fix.json").items()}
    dropped = []
    for name in ("en.json", "store/sow_en.json"):
        out = {}
        for a, e in load(name).items():
            a = text(a)
            if a and a not in fix:
                e = english(a, e)
                if e:
                    out[a] = e
                else:
                    dropped.append(a)
        save(name, out | fix)
    en = load("en.json") | load("store/sow_en.json")
    meta = load("meta.json")
    meta["agencies"] = [text(a) for a in meta["agencies"]]
    meta["activities"] = [text(a) for a in meta["activities"]]
    meta["agenciesEn"] = [fix.get(a) or english(a, e) for a, e in zip(meta["agencies"], meta["agenciesEn"])]
    save("meta.json", meta)
    for name in ("wins", "recent"):
        rows = load(name + ".json")
        for r in rows:
            r[2] = text(r[2])
            if name == "wins":
                r[5] = text(r[5])
        save(name + ".json", rows)
    rows = load("details.json")
    for r in rows:
        r[2], r[7] = text(r[2]), text(r[7])
        r[11:13] = [en.get(r[2]), en.get(r[7] or "")]
    save("details.json", rows)
    save("hist.json", deep(load("hist.json")))
    print("cleaned;", len(set(dropped)), "translations dropped, among them:", *sorted(set(dropped))[:3], sep="\n  ")
    return sorted(set(dropped))


if __name__ == "__main__":
    main()
