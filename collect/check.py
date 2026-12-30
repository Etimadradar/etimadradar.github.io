"""One-off check: does Etimad's public site open from here? Three requests, spaced out."""
import time
from urllib.parse import quote
from playwright.sync_api import sync_playwright
JS = """async p => {const r = await fetch(p, {headers: {"X-Requested-With": "XMLHttpRequest"}}); const t = await r.text();
return [r.status, t.length, t.includes("الغرض من المنافسة"), t.includes("تاريخ بدء الأعمال"), t.slice(0, 120)]}"""
q = quote("x5rmKv2iHex5IAH6aLUC8Q==", safe="")
with sync_playwright() as pw:
    b = pw.chromium.launch()
    page = b.new_page(locale="ar-SA")
    r = page.goto("https://tenders.etimad.sa/Tender/AllTendersForVisitor", wait_until="commit", timeout=60_000)
    page.wait_for_timeout(20_000)
    print("start", r.status, page.title())
    for path in ("/Tender/AllSupplierTendersForVisitorAsync?PageSize=24&PageNumber=1&TenderCategory=2",
                 "/Tender/DetailsForVisitor?STenderId=" + q, "/Tender/GetTenderDatesViewComponenet?tenderIdStr=" + q):
        time.sleep(4)
        print(path[:45], page.evaluate(JS, path))
    b.close()
