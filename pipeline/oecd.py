"""Consumer product recalls of products made in China, from the OECD GlobalRecalls portal
(https://globalrecalls.oecd.org), for countries whose recalls we do not collect directly:

  AUC  Australia, recalls published by the ACCC (productsafety.gov.au)
  KRC  Korea, recalls published by KATS (safetykorea.kr), in the English the portal gives

OECD agreed to our collecting, at most 1,000 records per call and with reasonable use. The portal returns
20 records per search page; we wait PAUSE seconds between requests and open at most MAX_DETAILS records
per run, so a backfill takes several runs. The site credits OECD GlobalRecalls on every record."""
import re
import time
import urllib.parse

import requests

from . import cpsc

API = "https://globalrecalls.oecd.org/ws"
PAUSE = 1.0
MAX_DETAILS = 1000
COUNTRIES = {"AUC": "AU", "KRC": "KR"}
S = requests.Session()
S.headers.update({"User-Agent": "Mozilla/5.0 (biechile.com data collector; OECD-permitted)"})


def _get(path, params):
    for attempt in range(3):
        try:
            r = S.get(f"{API}/{path}?" + urllib.parse.urlencode(params), timeout=90)
            if r.ok:
                return r.json()
            if r.status_code < 500 and r.status_code != 429:
                r.raise_for_status()
        except (requests.RequestException, ValueError):
            if attempt == 2:
                raise
        time.sleep(PAUSE * 5 * (attempt + 1))
    raise RuntimeError(f"OECD {path} failed")


def listing(src, since=None):
    """Search results (newest first) for recalls in the country of src of products made in China.
    With since (YYYY-MM-DD), stops at the first page that is all older."""
    q = f"(country-were-recalled:{COUNTRIES[src]}) (country-were-made:CN)"
    out, start = [], 0
    while True:
        d = _get("search.xqy", {"q": q, "start": start, "end": start + 20, "lang": "en", "uiLang": "en",
                                "sort": "date", "order": "desc"})
        page = d.get("results") or []
        out += [x for x in page if not since or (x.get("date") or "") >= since]
        start += 20
        time.sleep(PAUSE)
        if not page or start >= (d.get("total") or 0) or (since and all((x.get("date") or "") < since for x in page)):
            return out


def detail(uri):
    d = _get("getrecall.xqy", {"uri": uri, "uiLang": "en"})
    time.sleep(PAUSE)
    return d.get("recall") or {}


def record_id(src, oecd_id):
    return f"{src}-" + re.sub(r"[^A-Za-z0-9]+", "-", oecd_id).strip("-")


def _clean(s):
    """The portal keeps the source's line breaks as \\r, many blank ones, and breaks where the source had a
    link in mid-sentence; Korean text uses "ㅇ" as a bullet. Lines are joined unless the one before ends a
    sentence."""
    s = re.sub(r"[ 　]", " ", (s or "").replace("\r", "\n"))
    s = re.sub(r"(^|\s)ㅇ\s*", "\n", s)
    out = ""
    for line in (re.sub(r"[ \t]+", " ", x).strip() for x in s.split("\n")):
        if not line:
            continue
        if not out:
            out = line
        elif re.search(r"[.!?:;)]$", out) and not re.match(r"[.,;:)]", line):
            out += "\n" + line
        else:
            out += ("" if re.match(r"[.,;:)]", line) else " ") + line
    return out.strip()


def _no_incidents(text):
    """Without the sentences about reported incidents ("No injury has been reported"), which would otherwise
    count as an injury."""
    return " ".join(x for x in re.split(r"(?<=[.!?])\s+|\n", text)
                    if not re.search(r"\bno (reports? of )?(incidents?|injur)|not received any", x, re.I))


def _url(u):
    """Official notice link; some ACCC links point at its test server."""
    return (u or "").replace("://preprod.productsafety.gov.au", "://www.productsafety.gov.au").replace("http://", "https://")


def image_urls(rec):
    return [f"{API}/getdocument.xqy?uri=" + urllib.parse.quote(i["imageUri"], safe="")
            for i in rec.get("images") or [] if i.get("imageUri")]


def product_text(r):
    return _clean(r.get("product.name"))


def detail_text(r):
    """Hazard, and for Korea the injury line ("No injury has been reported")."""
    parts = [_clean(r.get("hazard"))]
    inj = _clean(r.get("injuries"))
    if inj and inj.lower() not in ("null", "none"):
        parts.append(inj)
    return "\n".join(p for p in parts if p)


# product type given by the agency -> site category; the product-name rules decide when this finds nothing
TYPE_RULES = [
    (r"\btoys?\b", "玩具"),
    (r"child|baby|infant|toddler|nursery", "儿童用品"),
    (r"lighting|lamp|light", "灯具灯串"),
    (r"cosmetic|personal care|beauty", "化妆品"),
    (r"cloth|apparel|fashion|textile|footwear|shoe", "服装纺织"),
    (r"jewel", "首饰配饰"),
    (r"furniture", "家具"),
    (r"kitchen|cookware|tableware", "厨房用品"),
    (r"vehicles? \(registered|motor vehicle|car parts|automotive", "机动车及配件"),
    (r"bicycle|scooter|sport|recreation|outdoor|camping|leisure", "运动休闲用品"),
    (r"tool|hardware|ladder|building|plumbing", "机械工具"),
    (r"décor|decor", "装饰品"),
    (r"chemical|cleaning", "化学品"),
    (r"electr|batter|charger|power|appliance", "电器"),
]


def group(r):
    name = product_text(r).lower()
    for pat, g in cpsc.GROUPS:
        if re.search(pat, name):
            return g
    t = (r.get("product.type") or "").lower()
    for pat, g in TYPE_RULES:
        if re.search(pat, t):
            return g
    return "其他非食品"


def normalize(src, r, tr, rules):
    """r: the portal's recall record (plus _images, the photo URLs). tr: translations from mt.prepare.
    rules: function(text) -> [problem types] (uk.problems_text)."""
    facts = []
    model = _clean(r.get("product.modelAndVolume"))
    if model and model.lower() != product_text(r).lower():
        facts.append(f"型号：{model}")
    desc = _clean(r.get("product.desc"))
    if src == "KRC":
        m = re.search(r"Brand name:\s*([^,\n]+)", desc)
        if m:
            facts.append(f"品牌：{m.group(1).strip()}")
        m = re.search(r"Certification number:\s*([^,\n]+)", desc)
        if m:
            facts.append(f"认证编号：{m.group(1).strip()}")
    units = _clean(str(r.get("units") or ""))
    if units and units.lower() not in ("null", "none", "0"):
        facts.append(f"数量：{units}")
    text = detail_text(r)
    return {
        "id": record_id(src, r["id"]), "src": src, "pub_date": r["date"], "insp_date": None, "grp": group(r), "ind": "",
        "ntype": "召回", "product": tr.get("product") or product_text(r), "product_orig": product_text(r),
        "problems": rules(_no_incidents(text) + " " + product_text(r)), "detail": tr.get("detail") or text,
        "legal_limit": "", "quantity": "", "firm": "", "importer": _clean(r.get("manufacturer.name")),
        "lab_tested": bool(re.search(r"\btest(ed|ing)?\b|analys", text, re.I)), "entry_no": "",
        "action": "召回", "note": "；".join(facts), "url": _url(r.get("extUrl")),
        "raw": {**{k: v for k, v in r.items() if k != "images"}, "images": image_urls(r), "_detail_src": text,
                "_oecd_uri": r.get("uri"), "product.desc": desc},
        "machine_translated": bool(tr.get("product") or tr.get("detail")),
    }
