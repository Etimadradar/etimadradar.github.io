"""Read purpose (SOW), duration and work start from Etimad's public tender pages."""
import re

from bs4 import BeautifulSoup


def months_of(text):
    """'1 سنة' -> (12, None); '90 يوم' -> (3, 90): days are kept to date the end exactly."""
    text = (text or "").translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    m = re.search(r"(\d+)\s*(سن|عام|شهر|أشهر|اشهر|شهور|يوم|أيام|ايام|[اأ]سبوع|[اأ]سابيع)", text)
    if not m:
        return None, None
    n, unit = int(m[1]), m[2]
    if unit in ("سن", "عام"):
        return n * 12, None
    if "شه" in unit:
        return n, None
    days = n * 7 if "سبوع" in unit or "سابيع" in unit else n
    if days % 365 == 0:
        return days // 365 * 12, days
    months = round(days / 30, 1)
    return (int(months) if months == int(months) else months), days


def parse_details(html):
    from bs4 import BeautifulSoup
    soup, out = BeautifulSoup(html, "html.parser"), {}
    for t in soup.select(".etd-item-title"):
        info = t.find_next_sibling(class_="etd-item-info")
        if info:
            out.setdefault(" ".join(t.get_text(" ").split()), " ".join(info.get_text(" ").split()))
    sow = out.get("الغرض من المنافسة", "")
    if "...عرض المزيد..." in sow:
        sow = sow.split("...عرض المزيد...", 1)[1]
    return sow.replace("...عرض الأقل...", "").strip() or None, out.get("مدة العقد")


def parse_start(html):
    from bs4 import BeautifulSoup
    text = " ".join(BeautifulSoup(html, "html.parser").get_text(" ").split())
    m = re.search(r"تاريخ بدء الأعمال\s*/\s*الخدمات\s*(\d{2})/(\d{2})/(\d{4})", text)
    return f"{m[3]}-{m[2]}-{m[1]}" if m else None


def to_number(text):
    if not text:
        return None
    digits = text.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789."))
    digits = re.sub(r"[^\d.]", "", digits)
    try:
        return float(digits) if digits else None
    except ValueError:
        return None


def parse_awards(html: str) -> list[dict]:
    """Two tables: bidders (إسم المورد / قيمة العرض المالي / نتائج فحص العروض الفنية)
    and winners (إسم المورد / قيمة العرض المالي / قيمة الترسية)."""
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for table in soup.find_all("table"):
        headers = [th.get_text(" ", strip=True) for th in table.find_all("th")]
        if not any("المورد" in h for h in headers):
            continue
        is_winners = any("الترسية" in h for h in headers)
        for tr in table.select("tbody tr") or table.find_all("tr")[1:]:
            cells = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
            if not cells:
                continue
            row = dict(zip(headers, cells))
            out.append({
                "supplier": next((v for k, v in row.items() if "المورد" in k), cells[0]),
                "offer_value": next((to_number(v) for k, v in row.items() if "العرض المالي" in k), None),
                "awarded_value": next((to_number(v) for k, v in row.items() if "الترسية" in k), None),
                "is_winner": 1 if is_winners else 0,
            })
    return out
