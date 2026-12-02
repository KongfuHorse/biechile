"""UK Office for Product Safety and Standards (OPSS): product safety reports and recalls, origin China.

Official GOV.UK search and content APIs, no key. Each item is a page with a fixed table (type, brand,
model, barcode, country of origin, marketplace ids) and sections for hazard and corrective action.
Only items whose country of origin is China or Hong Kong are kept. The product photos are inside a
PDF attached to each item; we take them out, store them in Supabase Storage (bucket "rasff", folder
uk/) and copy them into the site, so they load from biechile.com.

OPSS also publishes half-yearly lists of its enforcement actions. They name the business (often a
Chinese online seller) and the PSD case number of the published report; we use them to fill in the
firm of the matching records.
"""
import datetime as dt
import hashlib
import html
import io
import re
import time

import requests

SEARCH = "https://www.gov.uk/api/search.json"
CONTENT = "https://www.gov.uk/api/content"
SITE = "https://www.gov.uk"
ENF = "/government/publications/opss-enforcement-actions"
UA = {"User-Agent": "Mozilla/5.0 (biechile.com data collector)"}
FIELDS = "title,link,public_timestamp,product_alert_type,product_risk_level,product_category,product_measure_type,product_recall_alert_date"

S = requests.Session()
S.headers.update(UA)

CATEGORY = {
    "electrical-appliances-equipment": "电器", "toys": "玩具", "machinery": "机械工具", "personal-protective-equipment-ppe": "防护用品",
    "hobby-sports-equipment": "运动休闲用品", "childcare-articles-childrens-equipment": "儿童用品", "cosmetics": "化妆品",
    "clothing-textiles-fashion": "服装纺织", "household-decorative-articles": "装饰品", "lighting-products": "灯具灯串",
    "furniture": "家具", "jewellery": "首饰配饰", "kitchen-cooking-accessories": "厨房用品", "adaptors-plugs-sockets": "电器",
    "hand-tools": "机械工具", "chemical-products": "化学品", "gas-appliances-and-components": "燃气器具",
    "communication-media-equipment": "通讯电子", "construction-products": "建材", "recreational-crafts": "运动休闲用品",
    "motor-vehicles": "机动车及配件", "stationery": "文具", "explosive-atmospheres-equipment": "机械工具",
    "pressure-equipment-vessels": "机械工具", "fireworks-and-pyrotechnic-articles": "烟花爆竹",
    "entertainment-leisure-products-indoors": "运动休闲用品", "entertainment-leisure-products-outdoors": "运动休闲用品",
    "food-imitating-products": "仿食品产品", "measuring-instruments": "机械工具",
}
NTYPE = {"product-recall": "召回", "product-safety-report": "安全报告", "product-safety-alert": "安全警示"}
LEVEL = {"serious": "严重", "high": "高", "medium": "中", "low": "低"}
MEASURE = {
    "recall-of-product-from-end-users": "向消费者召回", "removal-of-listing-by-online-marketplace": "电商平台下架",
    "import-rejected-at-border": "边境拒绝进口", "destruction-of-the-product": "销毁",
    "withdrawal-of-product-from-market": "撤出市场", "warning-consumers-of-risks": "向消费者发出警告",
    "modification-programme": "改造整改", "making-marketing-of-product-subject-to-prior-conditions": "附条件销售",
    "temporary-ban-on-supply-offer-and-display-of-product": "临时禁止销售",
    "marking-product-with-appropriate-warnings-on-risks": "加贴警示标签",
    "ban-marketing-of-product-and-accompanying-measures": "禁止销售",
}
NOTIFIER = [("local authority trading standards", "地方贸易标准部门"), ("office for product safety", "英国产品安全与标准办公室"),
            ("health and safety executive", "英国健康与安全执行局"), ("health & safety executive", "英国健康与安全执行局"),
            ("hse ", "英国健康与安全执行局"), ("northern ireland", "北爱尔兰环境卫生部门"),
            ("driver and vehicle standards", "英国驾驶员和车辆标准局")]
MARKETS = [("amazon", "亚马逊"), ("asin", "亚马逊"), ("ebay", "eBay"), ("aliexpress", "速卖通"), ("wish", "Wish"),
           ("fruugo", "Fruugo"), ("temu", "Temu"), ("shein", "SHEIN"), ("etsy", "Etsy"), ("onbuy", "OnBuy"),
           ("tiktok", "TikTok"), ("tesco", "Tesco"), ("vinted", "Vinted"), ("facebook", "Facebook")]


def _get_json(url, params=None):
    for attempt in range(4):
        try:
            r = S.get(url, params=params, timeout=60)
            if r.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError(str(r.status_code))
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError):
            if attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))


def listing(since=None):
    """All items (newest first), or those published on or after since. Each: search result dict."""
    out, start = [], 0
    while True:
        d = _get_json(SEARCH, {"filter_format": "product_safety_alert_report_recall", "count": 500, "start": start,
                               "order": "-public_timestamp", "fields": FIELDS})
        res = d["results"]
        out += res
        start += len(res)
        if not res or start >= d["total"] or (since and res[-1]["public_timestamp"][:10] < since):
            break
    return [r for r in out if not since or r["public_timestamp"][:10] >= since]


def _text(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _section(body, name):
    """Text under an <h2> heading, up to the next <h2>."""
    m = re.search(rf'<h2[^>]*id="{name}"[^>]*>.*?</h2>(.*?)(?=<h2|<h3[^>]*id="additional|$)', body, re.S)
    if not m:
        return ""
    paras = [_text(p) for p in re.findall(r"<(?:p|li)[^>]*>(.*?)</(?:p|li)>", m.group(1), re.S)]
    return "\n".join(p for p in paras if p)


def parse(item):
    """GOV.UK content item -> plain dict with the fields we use."""
    det = item.get("details") or {}
    body = det.get("body") or ""
    meta = det.get("metadata") or {}
    table = {}
    for tr in re.findall(r"<tr>(.*?)</tr>", body, re.S):
        cells = [_text(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.S)]
        if len(cells) >= 2 and cells[0] and cells[0] not in table:
            table[cells[0]] = cells[1]
    summary = {}
    for p in re.findall(r"<p>(.*?)</p>", (re.search(r'<h2[^>]*id="summary".*?(?=<h2)', body, re.S) or [""])[0], re.S):
        m = re.match(r"\s*(Product|Hazard|Corrective action)\s*:\s*(.*)", _text(p), re.S)
        if m:
            summary[m.group(1).lower()] = m.group(2).strip()
    psd = re.search(r"PSD notification number:?\s*(\d{4}-\d{4})", body) or re.search(r"\((\d{4}-\d{4})\)\s*$", item.get("title", ""))
    notified = re.search(r"Notified by:?\s*([^<]+)", body)
    pdfs = [a["url"] for a in det.get("attachments") or [] if a.get("content_type") == "application/pdf" and a.get("url")]
    origin = next((v for k, v in table.items() if k.lower().startswith("country of origin")), "")
    return {
        "title": item.get("title", ""), "url": SITE + item.get("base_path", ""), "psd": psd.group(1) if psd else "",
        "product": summary.get("product") or re.sub(r"^[^:]+:\s*|\s*\(\d{4}-\d{4}\)\s*$", "", item.get("title", "")),
        "hazard": _section(body, "hazard") or summary.get("hazard", ""),
        "corrective": _section(body, "corrective-action") or summary.get("corrective action", ""),
        "table": table, "origin": origin, "notified": _text(notified.group(1)).rstrip(".") if notified else "",
        "type": meta.get("product_alert_type", ""), "risk": meta.get("product_risk_level", ""),
        "category": meta.get("product_category", ""), "measures": meta.get("product_measure_type") or [],
        "date": meta.get("product_recall_alert_date") or (item.get("first_published_at") or item.get("public_updated_at") or "")[:10],
        "published": (item.get("first_published_at") or "")[:10], "pdf": pdfs[0] if pdfs else "",
    }


def is_china(r):
    o = r["origin"].replace("​", "").lower()
    return "china" in o or "hong kong" in o


def fetch(since=None, skip=()):
    """Parsed items with China or Hong Kong as origin. skip: record ids already stored (not fetched again)."""
    out = []
    for s in listing(since):
        if _id(s.get("title", ""), SITE + s["link"]) in skip:
            continue
        r = parse(_get_json(CONTENT + s["link"]))
        if is_china(r):
            out.append(r)
        time.sleep(0.1)
    return out


def _id(title, url):
    """UK-<code from the title>-<4 hex of the page address>. Several products can share one PSD number
    (titles then end in 2609-0019a, b, ...) and a few pages even share the same code."""
    m = re.search(r"\((\d{4}-\d{4}[a-z]?)\)\s*$", title)
    return "UK-" + (m.group(1) + "-" if m else "") + hashlib.md5(url.encode()).hexdigest()[:4]


def rec_id(r):
    return _id(r["title"], r["url"])


def product_text(r):
    return r["product"]


def _clean(text):
    """Drop the 'PSD case number' / 'Notified by' lines that a few pages put inside the sections."""
    lines = [re.sub(r"\s*#+\s*Additional information\s*$", "", l, flags=re.I).strip() for l in text.split("\n")]
    return "\n".join(l for l in lines if l and not re.match(r"(PSD case number|Notified by)\b", l, re.I))


def detail_text(r):
    d = _clean(r["hazard"])
    corr = _clean(r["corrective"])
    if corr:
        d += "\nCorrective action: " + corr
    return d


PROB_RULES = [  # (type, pattern) on the English hazard text; order in the text decides the order shown
    ("触电", r"electric(al)? shock|electrocut"),
    ("火灾/烧伤", r"\bfire\b|\bburn|overheat|scald|flame|explo|ignit"),
    ("窒息/勒颈", r"chok|suffocat|strangul|entangl|asphyx|small[- ]parts"),
    ("化学有害物", r"phthalat|\b(of|contains?|contained|containing|excess(ive)?|high|total)\s+lead\b|\blead\s*\(Pb\)|\blead (content|level|concentration|and cadmium)|cadmium|nickel|boron|formaldehyde|chromium|mercury|hydroquinone|nitrosamine|arsenic|"
                  r"hydrogen peroxide|asbestos|(?-i:\bREACH\b)|toxic|carcinogen|azo dye|\bPAH|chemical risk|chemical hazard(?! for)"),
    ("受伤", r"injur|\bfall|tip(s|ping)? over|\bcut\b|cuts|laceration|entrap|crush|magnet|button batter|pierc|puncture|amputat|\btrap"),
    ("溺水", r"drown"),
    ("视力/听力损伤", r"hearing|eye (damage|injur)|vision|retina|laser"),
    ("微生物", r"bacteri|microb|mould|burkholderia|fung"),
]


def problems(r):
    return problems_text(_clean(r["hazard"]))


def problems_text(text):
    """Problem types from an English hazard text (also used for Canada). Falls back to 标签 or 其他."""
    if re.search(r"button batter", text, re.I):  # 'chemical burns' from swallowed button cells is not a chemical-content problem
        text = re.sub(r"chemical (burn|risk|hazard)s?", "burn", text, flags=re.I)
    hits = []
    for name, pat in PROB_RULES:
        m = re.search(pat, text, re.I)
        if m:
            hits.append((m.start(), name))
    out = [n for _, n in sorted(hits)]
    if not out:
        out = ["标签"] if re.search(r"warning|label|marking|instruction", text, re.I) else ["其他"]
    return out


def _pick(table, *names):
    for k, v in table.items():
        kl = k.lower()
        if any(kl == n or kl.startswith(n + " ") or kl.startswith(n + "s") for n in names) and v and v.lower() not in ("unknown", "n/a", "none", "-"):
            return v
    return ""


def market_ids(table):
    """'Amazon ASIN B0GW…', 'eBay item number 1234' -> ['亚马逊 B0GW…', 'eBay 1234']."""
    out = []
    for k, v in table.items():
        kl = k.lower()
        for key, zh in MARKETS:
            if key in kl and v:
                out.append(f"{zh} {v}"[:160])
                break
    return out


def notifier(s):
    sl = s.lower()
    for k, zh in NOTIFIER:
        if k in sl:
            return zh
    return s


def _firm_name(s):
    """'X CO LTD t/a Shop (online seller, based in China)' -> ('X CO LTD', 'Shop', 'China')."""
    s = s.replace("​", "").strip()
    m = re.search(r"\(([^()]*)\)\s*$", s)
    where = ""
    if m:
        bm = re.search(r"based in\s+(.+)", m.group(1), re.I)
        where = bm.group(1).strip() if bm else ""
        s = s[:m.start()].strip()
    shop = ""
    m = re.search(r"\s+(?:t/a|trading as)\s+(.+)$", s, re.I)
    if m:
        shop, s = m.group(1).strip(), s[:m.start()].strip()
    return re.sub(r"[’`]", "'", s).strip(" ,;"), shop, where


def normalize(r, tr, biz=None):
    """biz: [business names from the enforcement lists] for this PSD number."""
    t = r["table"]
    brand = _pick(t, "brand")
    facts = []
    if brand:
        facts.append("品牌：" + brand)
    model = _pick(t, "model", "models", "model number", "model no", "type/model")
    if model:
        facts.append("型号：" + model[:200])
    code = _pick(t, "barcode", "barcodes", "ean")
    if code:
        facts.append("条码：" + code[:200])
    batch = _pick(t, "batch", "batch number", "lot")
    if batch:
        facts.append("批号：" + batch[:200])
    mk = market_ids(t)
    if mk:
        facts.append("销售平台：" + "；".join(mk))
    if r["risk"] in LEVEL:
        facts.append("风险等级：" + LEVEL[r["risk"]])
    if _pick(t, "counterfeit").lower().startswith("yes"):
        facts.append("仿冒产品")
    if r["notified"]:
        facts.append("通报方：" + notifier(r["notified"]))
    firms, others, shops = [], [], []
    maker = _pick(t, "manufacturer")
    if maker:
        firms.append(_firm_name(maker)[0])
    for b in biz or []:
        name, shop, where = _firm_name(b)
        if not name:
            continue
        (firms if re.search(r"china|hong kong", where, re.I) else others).append(name)
        if shop:
            shops.append(shop)
    if shops:
        facts.append("网店名：" + "、".join(dict.fromkeys(shops)))
    measures = [MEASURE[m] for m in r["measures"] if m in MEASURE]
    origin = "中国香港" if "hong kong" in r["origin"].lower() else ""
    if origin:
        facts.append("原产地：中国香港")
    return {
        "id": rec_id(r), "src": "UK", "pub_date": r["date"] or r["published"], "insp_date": None,
        "grp": CATEGORY.get(r["category"], "其他非食品"), "ind": "", "ntype": NTYPE.get(r["type"], "安全报告"),
        "product": tr.get("product") or product_text(r), "product_orig": product_text(r),
        "problems": problems(r), "detail": tr.get("detail") or detail_text(r), "legal_limit": "",
        "quantity": "", "firm": "；".join(dict.fromkeys(firms)), "importer": "；".join(dict.fromkeys(others)),
        "lab_tested": bool(re.search(r"\btest(ed|ing)?\b|analys|measured|found to contain", r["hazard"], re.I)),
        "entry_no": "", "action": "、".join(dict.fromkeys(measures)), "note": "；".join(facts), "url": r["url"],
        "raw": {**r, "_detail_src": detail_text(r), "_biz": biz or []},
        "machine_translated": bool(tr.get("product") or tr.get("detail")),
    }


# ---------------- enforcement lists: business names by PSD case number ----------------
def enforcement_map():
    """{psd_number: [business heading text]} from all published OPSS enforcement lists."""
    out = {}

    def add(num, name):
        name = re.sub(r"\s+", " ", name).strip()
        if name and name not in out.setdefault(num, []):
            out[num].append(name)

    coll = _get_json(CONTENT + ENF)
    for a in (coll.get("details") or {}).get("attachments") or []:
        url = a.get("url") or ""
        if a.get("content_type") == "application/pdf":
            try:
                text = _pdf_text(S.get(url, timeout=90).content)
            except Exception:
                continue
            for blk in re.split(r"\n\s*Business(?:es)?\s*:\s*", text)[1:]:
                name = re.split(r"\n\s*Action taken", blk)[0]
                flat = re.sub(r"\s+", " ", blk)
                if "PSD" in flat:
                    for n in re.findall(r"\d{4}\s*-\s*\d{4}", flat.split("PSD", 1)[1]):
                        add(re.sub(r"\s", "", n), name)
            continue
        if not url.startswith("/"):
            continue
        body = ((_get_json(CONTENT + url).get("details") or {}).get("body")) or ""
        for part in re.split(r"<h3[^>]*>", body)[1:]:
            head = _text(part.split("</h3>")[0])
            if not re.match(r"business(es)?\s*:", head, re.I):
                continue
            name = re.sub(r"^Business(es)?\s*:\s*", "", head, flags=re.I)
            refs = re.findall(r"PSD case numbers?\s*:?\s*((?:\d{4}-\d{4}[,\s]*(?:and\s*)?)+)", _text(part))
            for n in re.findall(r"\d{4}-\d{4}", " ".join(refs)):
                add(n, name)
    return out


def _pdf_text(data):
    from pypdf import PdfReader
    return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages)


# ---------------- product photos from the attached PDF ----------------
# the OPSS logo at the top of every PDF (two designs), as 16x16 average hashes
LOGOS = [0xffff1fff1fff1fff1fff9fffffff9fbf0001000184c1ffff043400000000fbf7,
         0xc000c000c000c000c000c000c000c000c000c000c000c000c000c0000000]


def _ahash(img):
    g = img.convert("L").resize((16, 16))
    px = list(g.getdata())
    m = sum(px) / len(px)
    return int("".join("1" if p > m else "0" for p in px), 2)


def _is_logo(img):
    w, h = img.size
    if not (2.0 <= w / max(h, 1) <= 2.6) or w > 700:
        return False
    a = _ahash(img)
    return any(bin(a ^ x).count("1") <= 40 for x in LOGOS)


def pdf_images(data, limit=4):
    """WebP bytes of the product photos in an OPSS PDF (logo and tiny images skipped)."""
    from PIL import Image
    from pypdf import PdfReader
    out, seen = [], set()
    for page in PdfReader(io.BytesIO(data)).pages:
        for im in page.images:
            try:
                img = Image.open(io.BytesIO(im.data))
                img.load()
            except Exception:
                continue
            if min(img.size) < 100 or _is_logo(img):
                continue
            h = hashlib.md5(im.data).hexdigest()
            if h in seen:
                continue
            seen.add(h)
            img = img.convert("RGB")
            img.thumbnail((1000, 1000))
            buf = io.BytesIO()
            img.save(buf, "WEBP", quality=80)
            out.append(buf.getvalue())
            if len(out) >= limit:
                return out
    return out
