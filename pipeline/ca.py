"""Health Canada consumer product recalls, made in China or Hong Kong.

The Government of Canada recalls open data file (one JSON, updated daily) lists every recall with its
title, organization and category, but not where the product was made. Each recall page has a
"Place of origin" line ("Manufactured in China") and the companies involved (manufacturer, importer,
distributor) with city and country. So we read the list, open the pages of consumer product recalls we
don't have yet, and keep the ones made in China or Hong Kong.

Pages come in two layouts: before about 2020 (headings Hazard identified / Number sold / Place of
origin / Companies, a dl with Posting date) and the current one (sections Summary / Affected products /
Issue / Additional information with Original published date). The parser reads both.
"""
import datetime as dt
import re
import time

import requests
from bs4 import BeautifulSoup

from . import cpsc

LIST_URL = "https://recalls-rappels.canada.ca/sites/default/files/opendata-donneesouvertes/HCRSAMOpenData.json"
SITE = "https://recalls-rappels.canada.ca"
UA = {"User-Agent": "Mozilla/5.0 (biechile.com data collector)"}
FIRST_YEAR = "2008"   # earlier pages rarely say where the product was made

S = requests.Session()
S.headers.update(UA)

CATEGORY = {  # fallback when the product name gives no group (cpsc.GROUPS)
    "toys and games": "玩具", "sports and fitness": "运动休闲用品", "outdoor living": "运动休闲用品",
    "clothing and accessories": "服装纺织", "clothing": "服装纺织", "chemicals": "化学品", "electronics": "电器",
    "appliances": "电器", "tools and accessories": "机械工具", "beauty and personal care": "化妆品",
    "jewellery": "首饰配饰", "furniture and furnishings": "家具",
    # category names used on pages before about 2020
    "toys": "玩具", "cosmetics": "化妆品", "clothing and textiles": "服装纺织", "textiles": "服装纺织",
}
CATEGORY_BY_NAME = {  # broad categories: product-name rules first, then this
    "children's products": "儿童用品", "childrens' products": "儿童用品", "childrens products": "儿童用品",
    "sports/fitness": "运动休闲用品", "tools and electrical products": "电器", "electrical products": "电器",
}
NAME_RULES = [  # Canada only: product-name rules for records still in 其他非食品; first match wins
    (r"\bblinds?\b|\bshades?\b|window covering|zebra", "其他非食品"),  # 窗帘百叶：保持不变
    ('\\bvapes?\\b|e-?cig|electronic cigarette|pod (kit|system)|refill device|vaporizer|\\bpuffs\\b', '烟草'),  # 电子烟
    ('ladder|step stool|\\bstep\\b.*fold out|stepit', '机械工具'),  # 梯子凳子
    ('fire ?pits?|fire ?bowl|firebowl|fireplace|fire box|tabletop fire|barbecue|bbq|hibachi|camp(ing)? stoves?|\\btents?\\b|tree ?stands?|treestand|climbing stick|outdoor cooking|smoker', '运动休闲用品'),  # 火盆烧烤露营
    ('bedside sleeper|cradle|child (safety|restraint)|restraint systems for child|playpen|playard|snuga|jumper|sensory swing|nursing pillow|sling carrier|sleepers?\\b|high ?chairs?|\\bbaby\\b|napper|loveys|bibs|for babies|self-feeding', '儿童用品'),  # 婴幼儿用品
    ('magnet|buckyballs|neocube|magnetic putty|radio controlled|remote ecx|r/c\\b|helicopter|silly string|foam (pattern )?rollers|maraca|shaker instrument|ride-on|playset|busy (board|house)|pounding game|chess|fishing game|ball run|bead maze|science kit|slot car|play tent|playhouse|activity (loops|gym)|speed cube|squeezy|slap watch|\\btoys?\\b(?! laser)', '玩具'),  # 遥控车及其他玩具
    ('mirror|vase|menorah|tealight|tea light|candle|poinsettia|christmas tree|pre-lit|ornament|sculpture|snowman|santa|\\bdécor|\\bdecor\\b|decorative|wall plates?|jubilee|snow ?globes?|figurines?|charms?\\b|scentsy', '装饰品'),  # 装饰摆件
    ('(?<!fish )\\bbowls?\\b|\\bdish(es)?\\b|plates?\\b|pitcher|tumbler|mug|teacup|teapot|tea set|coffee|espresso|brewer|blade grinder|waffle|wafflizer|panini|sandwich maker|popcorn|dehydrator|roaster|baking|glass lids?|straws?\\b|spoons?\\b|salad|nut chopper|garlic|pizza wheel|canning|food (storage|container)|mixer|hot drink|water dispenser|wine|juicer|ice maker|bread maker|cocktail|pepper mill|crawfish|beer glass|whiskey|cooktop|gas ranges?', '厨房用品'),  # 厨房餐具
    ('\\bmounts?\\b|hitch|clamp|anchor|transmission jacks?|swivel jack|jack stand|hoist|railing', '机械工具'),  # 五金安装件
    ('smoke (alarm|detector)|carbon monoxide|co (alarm|detector)|\\bdetectors?\\b|\\balarms?\\b|thermostat|timer|surge|inverter|adapt[eo]r|power (supply|supplies|pack|conditioner|bank|station)|powerbank|multimeter|clamp meter|printer|fax|television|\\btv\\b|notebook|computer|(zone|flash|channel[^,]*) receivers?|audio|subwoofer|amplifier|headset|earphone|phone(?! case)|garbage disposal|washer|heat pump|air condition|steam (cleaner|mop)|steam shot|laminator|zapper|insect killer|wall switch|nite ?lites?|night ?light|bulbs?\\b|light(ing)? (fixture|track)|heated|heating|rug warmer|hand warmers?|air purifier|ethernet|charg|doorbell|record player|flashlight|torch|smart plug|batter(y|ies)|massage|clippers?|3d printer', '电器'),  # 家用电器电子
    ('nailer|snow blower|compressor|sander|heat gun|stud sensor|blower|lopper|hand truck|dust collector|glue gun|surface cleaner|drywall|machete|sheath|hammer\\b|log splitter|tiller|lathe|hose|sprayer', '机械工具'),  # 工具
    ('air rifle|gyms?\\b|dumbbell|barbell|bikes?\\b|skates?|snorkel|paddle|zipline|swing (set|seat|frame)s?|cooler|wagon|stadium seat|air horn|whispbar|basketball|swiss ball|resistance band|unicycle|\\batvs?\\b|\\brovs?\\b|\\butvs?\\b|off-road|golf cart|jumping rope|skipping rope|dive sticks?|wakeboard', '运动休闲用品'),  # 运动健身
    ('(?<!wheel)chair|armchair|rocker|glider|dining set|bistro set|workstation|\\bdesks?\\b|quickstand|patio (set|collection)|gazebo|umbrella|hammock|foot ?rest|ottoman|\\bbench(es)?\\b|chaise|swing with canopy', '家具'),  # 家具户外家具
    ('\\brugs?\\b|bath mat|cheesecloth|chamois|yarn|blankets?|\\bthrows?\\b|socks|sweater|scarves|\\bhats?\\b|court pumps', '服装纺织'),  # 地毯纺织
    ('razor|eyelash|waxing|minoxidil|hair (growth|regrowth|generation)|numbing|essential oil|hair styler|hot air brush|anesthetic', '化妆品'),  # 个人护理
]
ISSUE = [  # Health Canada's own hazard labels -> site problem types
    (r"fire|burn|flammab|overheat|explos", "火灾/烧伤"), (r"electric", "触电"), (r"chok|strangul|suffocat|entangl", "窒息/勒颈"),
    (r"chemical|toxic|lead|phthalat", "化学有害物"), (r"fall|injur|lacerat|physical|entrap|crush|pinch|tip", "受伤"),
    (r"drown", "溺水"), (r"microb|bacter|mould|mold", "微生物"), (r"label|packag", "标签"),
]
ROLES = ("manufacturer", "importer", "distributor", "retailer", "recalling firm", "supplier", "brand owner")
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}


def _get(url, **kw):
    for attempt in range(4):
        try:
            r = S.get(url, timeout=90, **kw)
            if r.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError(str(r.status_code))
            r.raise_for_status()
            return r
        except requests.RequestException:
            if attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))


def listing(since_year=FIRST_YEAR):
    """Consumer product recalls in the open data file, last updated in or after since_year."""
    rows = _get(LIST_URL).json()
    return [r for r in rows if (r.get("Organization") or "").startswith("Consumer")
            and (r.get("Last updated") or "") >= since_year and r.get("URL")]


def _lines(soup):
    """Visible text as a list of lines, one per block element."""
    for t in soup(["script", "style", "svg", "noscript"]):
        t.decompose()
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for td in soup.find_all(["td", "th"]):
        td.append(" | ")
    for b in soup.find_all(["p", "div", "dt", "dd", "h1", "h2", "h3", "h4", "li", "tr", "summary", "caption"]):
        b.insert_before("\n")
        b.append("\n")
    text = soup.get_text()
    return [re.sub(r"[\s​]+", " ", l).strip(" |") for l in text.split("\n") if re.sub(r"[\s​|]+", "", l)]


def _after(lines, label, start=0):
    for i in range(start, len(lines)):
        if lines[i].rstrip(":").lower() == label.lower():
            return i
    return -1


def _block(lines, label, stops, start=0):
    i = _after(lines, label, start)
    if i < 0:
        return []
    out = []
    for l in lines[i + 1:]:
        if l.rstrip(":").lower() in stops:
            break
        out.append(l)
    return out


HEADS = {"summary", "affected products", "product description", "issue", "hazard identified", "what you should do",
         "additional information", "background", "number sold", "time period sold", "place of origin", "details",
         "companies", "get notified", "published by", "audience", "identification number", "alert / recall type",
         "category", "images (select thumbnail to enlarge - opens in a new window)", "report a health or safety concern"}


def parse(html, url, row=None):
    soup = BeautifulSoup(html, "html.parser")
    main = soup.find("main") or soup
    imgs = []
    for a in main.find_all("a", href=True):
        h = a["href"]
        if re.search(r"/sites/default/files/(recall-alert-rappel-avis|styles/[^/]+/public/alert/recall)/.+\.(jpe?g|png|gif)", h, re.I):
            u = h if h.startswith("http") else SITE + h
            if u not in imgs:
                imgs.append(u)
    title = main.find("h1")
    title = re.sub(r"^\s*Archived?\s*[-–]\s*", "", title.get_text(" ", strip=True)) if title else ""
    L = _lines(main)
    low = [l.lower().rstrip(":") for l in L]
    # dates
    date = ""
    m = re.search(r"Original published date:\s*(\d{4}-\d{2}-\d{2})", "\n".join(L))
    if m:
        date = m.group(1)
    else:
        for lab in ("posting date", "starting date"):
            i = _after(L, lab)
            if i >= 0 and i + 1 < len(L):
                date = _date(L[i + 1])
                if date:
                    break
    if not date and row:
        date = row.get("Last updated", "")
    # hazard text: new layout "Issue" section after "Affected products"; old layout "Hazard identified"
    hazard = _block(L, "hazard identified", HEADS)
    if not hazard:
        ap = _after(L, "affected products")
        hazard = _block(L, "issue", HEADS, start=ap + 1 if ap >= 0 else 0)
    affected = _block(L, "product description", HEADS) or _block(L, "affected products", HEADS)
    origin = " ".join(_block(L, "place of origin", HEADS))
    sold = " ".join(_block(L, "number sold", HEADS))
    period = " ".join(_block(L, "time period sold", HEADS))
    cat = ""
    i = _after(L, "category")
    if i >= 0 and i + 1 < len(L):
        cat = L[i + 1]
    elif _after(L, "subcategory") >= 0:
        cat = L[_after(L, "subcategory") + 1]
    issue = ""
    i = _after(L, "issue")
    if i >= 0 and i + 1 < len(L) and " - " in L[i + 1]:
        issue = L[i + 1]
    product = ""
    i = _after(L, "product")
    if i >= 0 and i + 1 < len(L):
        product = L[i + 1]
    ident = ""
    m = re.search(r"\bRA-\d+\b", "\n".join(L))
    if m:
        ident = m.group(0)
    if _is_header(product):
        product = ""  # a table header cell, not the summary line
    if not product:
        product = _name_from_title(title)
    return {
        "nid": (row or {}).get("NID") or re.sub(r"\D", "", ident), "url": url, "title": title,
        "product": product, "category": cat or (row or {}).get("Category", ""),
        "issue": issue or (row or {}).get("Issue", ""), "date": date, "hazard": "\n".join(hazard),
        "affected": "\n".join(affected)[:3000], "origin": origin, "sold": sold, "period": period,
        "companies": companies(L), "ident": ident, "images": imgs[:6],
    }


def companies(L):
    """[{role, name, place}] from the Companies block (both layouts)."""
    block = _block(L, "companies", HEADS | {"what you should do"})
    out, cur = [], None
    for l in block:
        if l.rstrip(":").lower() in ROLES:
            cur = {"role": l.rstrip(":").lower(), "lines": []}
            out.append(cur)
        elif cur is not None and not re.match(r"(tel|telephone|phone|e-?mail|fax|website)\b", l, re.I):
            cur["lines"].append(l)
    res = []
    for c in out:
        if not c["lines"]:
            continue
        name, rest = c["lines"][0], c["lines"][1:]
        res.append({"role": c["role"], "name": name.strip(" ,"), "place": ", ".join(x.strip(" ,") for x in rest)})
    return res


def _date(s):
    m = re.match(r"([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})", s.strip())
    if m and m.group(1).lower() in MONTHS:
        return f"{m.group(3)}-{MONTHS[m.group(1).lower()]:02d}-{int(m.group(2)):02d}"
    m = re.match(r"(\d{4}-\d{2}-\d{2})", s.strip())
    return m.group(1) if m else ""


def is_china(r):
    return bool(re.search(r"\bchina\b|hong kong|p\.?r\.?c\b", r["origin"], re.I))


def fetch(rows, skip=(), pause=0.15):
    """Open the pages of the listed recalls not in skip; return those made in China / Hong Kong."""
    out = []
    for row in rows:
        if f"CA-{row['NID']}" in skip:
            continue
        try:
            r = parse(_get(row["URL"]).text, row["URL"], row)
        except requests.RequestException:
            continue
        if is_china(r):
            out.append(r)
        time.sleep(pause)
    return out


_HDR = (r"(upc|sku|item|items|model|models|catalogue|catalog|product|products|batch|lots?|serial|manufactur\w*|"
        r"production|dates?|codes?|numbers?|no\.?|#|dimensions?|sizes?|colou?rs?|description|style|wal-mart|walmart|"
        r"canada|and|or|/|of|name|units?|affected)")


def _is_header(s):
    """A table header cell such as "UPC Number" or "SKU / Item Number", not a product name."""
    return bool(re.match(rf"^\s*{_HDR}(\s*{_HDR})*\s*:?\s*$", s or "", re.I))


def _name_from_title(title):
    t = re.sub(r"^.*\brecalls?\s+(of\s+)?", "", title, flags=re.I) if re.search(r"\brecalls?\s", title, re.I) else title
    return re.sub(r"\s+(recalled|due to)\b.*$", "", t, flags=re.I).strip() or title


def product_text(r):
    """Stored pages parsed before the header check get their name from the title here."""
    if _is_header(r["product"]):
        return _name_from_title(r["title"])
    return r["product"] or r["title"]


def detail_text(r):
    return r["hazard"]


def _month_range(s):
    """'sold from January 2019 to October 2021' -> '2019年1月至2021年10月'."""
    found = re.findall(r"(january|february|march|april|may|june|july|august|september|october|november|december),?\s+(\d{4})", s, re.I)
    if len(found) >= 2:
        (m1, y1), (m2, y2) = found[0], found[-1]
        return f"{y1}年{MONTHS[m1.lower()]}月至{y2}年{MONTHS[m2.lower()]}月"
    years = re.findall(r"\b(19|20)\d{2}\b", s)
    return ""


def _group_by_name(r):
    text = (r["product"] + " " + r["title"]).lower()
    for pat, g in cpsc.GROUPS:
        if re.search(pat, text):
            return g
    return "其他非食品"


def problems(r, rules):
    """Health Canada's hazard label first, then keyword rules (rules = uk.problems_text) on the hazard text
    without the sentences about incident reports ("no reports of injury")."""
    out = []
    for lab in re.split(r"\s*-\s*", re.sub(r"^consumer products\s*-\s*", "", r["issue"] or "", flags=re.I)):
        for pat, name in ISSUE:
            if lab and re.search(pat, lab, re.I) and name not in out:
                out.append(name)
    text = " ".join(x for x in re.split(r"(?<=[.!?])\s+", r["hazard"].replace("\n", " "))
                    if not re.search(r"\bAs of\b|report(s|ed)?\b|incident", x, re.I))
    for name in rules(text):
        if name not in out and name not in ("其他", "标签") or (not out and name in ("其他", "标签")):
            out.append(name)
    return out or ["其他"]


def normalize(r, tr, rules):
    """rules: function(text) -> [types] (shared keyword rules, see uk.problems_text)."""
    facts = []
    makers = [c for c in r["companies"] if c["role"] == "manufacturer"]
    others = [c for c in r["companies"] if c["role"] != "manufacturer"]
    for c in makers:
        if "," in c["place"]:
            facts.append(f"生产商所在地：{c['place']}")
    m = re.search(r"([\d,]+(?:\.\d+)?)\s+(?:units|products|items)", r["sold"], re.I)
    if m:
        facts.append(f"加拿大售出：约 {m.group(1)} 件")
    elif re.search(r"not known|unknown", r["sold"], re.I):
        facts.append("加拿大售出：数量不详")
    p = _month_range(r["period"])
    if p:
        facts.append(f"销售时间：{p}")
    if "hong kong" in r["origin"].lower():
        facts.append("原产地：中国香港")
    if r["ident"]:
        facts.append(f"编号：{r['ident']}")
    c = re.sub(r"^consumer products\s*-\s*", "", (r["category"] or "").lower()).split(" - ")[0].split(",")[0].strip()
    grp = CATEGORY.get(c) or _group_by_name(r)
    if grp == "其他非食品" and c in CATEGORY_BY_NAME:
        grp = CATEGORY_BY_NAME[c]
    if grp == "其他非食品":
        grp = next((g for pat, g in NAME_RULES if re.search(pat, product_text(r), re.I)), grp)
    return {
        "id": f"CA-{r['nid']}", "src": "CA", "pub_date": r["date"], "insp_date": None, "grp": grp, "ind": "",
        "ntype": "召回", "product": tr.get("product") or product_text(r), "product_orig": product_text(r),
        "problems": problems(r, rules), "detail": tr.get("detail") or detail_text(r),
        "legal_limit": "", "quantity": "", "firm": "；".join(dict.fromkeys(c["name"] for c in makers)),
        "importer": "；".join(dict.fromkeys(c["name"] for c in others)),
        "lab_tested": bool(re.search(r"\btest(ed|ing)?\b|analys", r["hazard"], re.I)), "entry_no": "",
        "action": "召回", "note": "；".join(facts), "url": r["url"],
        "raw": {**r, "_detail_src": detail_text(r)}, "machine_translated": bool(tr.get("product") or tr.get("detail")),
    }
