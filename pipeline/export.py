"""Write the JSON files the website reads: data/meta.json and one data/<year>.json per year."""
import json
import os
import re
from collections import defaultdict
from datetime import date

from . import cn_site, db, en, en_page, firms, holds, images, normalize

SOURCES = {
    "TW": {"name": "中国台湾 食品药物管理署 (TFDA)", "url": "https://www.fda.gov.tw/UnsafeFood/UnsafeFood.aspx"},
    "US": {"name": "美国 FDA 进口拒收", "url": "https://datadashboard.fda.gov/oii/cd/imprefusals.htm"},
    "JP": {"name": "日本 厚生劳动省 进口食品违反事例",
           "url": "https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/shokuhin/yunyu_kanshi/ihan/index.html"},
    "EU": {"name": "欧盟 食品和饲料快速预警系统 (RASFF)", "url": "https://webgate.ec.europa.eu/rasff-window/screen/search"},
    "KR": {"name": "韩国 食品医药品安全处 进口食品不合格", "url": "https://impfood.mfds.go.kr/CFCEE01F01"},
    "SG": {"name": "欧盟 非食品危险产品预警 (Safety Gate)", "url": "https://ec.europa.eu/safety-gate-alerts/screen/webReport"},
    "SFA": {"name": "新加坡 食品局 食品召回", "url": "https://www.sfa.gov.sg/news-publications/newsroom"},
    "CPSC": {"name": "美国 消费品安全委员会 召回 (CPSC)", "url": "https://www.cpsc.gov/Recalls"},
    "AU": {"name": "澳大利亚 农业部 进口食品不合格报告",
           "url": "https://www.agriculture.gov.au/biosecurity-trade/import/goods/food/inspection-testing/failing-food-reports"},
    "CN": {"name": "中国大陆 市场监管总局 抽检抽查不合格", "url": "https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/spcjs/"},
    "SZ": {"name": "深圳市 市场监管局 抽检抽查不合格", "url": "https://amr.sz.gov.cn/xxgk/qt/ztlm/zdlygk/sygk/spzl_zd/"},
    "HK": {"name": "中国香港 食物安全中心 食物警报", "url": "https://www.cfs.gov.hk/sc_chi/whatsnew/whatsnew_fa/whatsnew_fa.html"},
    "UK": {"name": "英国 产品安全与标准办公室 产品安全报告和召回 (OPSS)", "url": "https://www.gov.uk/product-safety-alerts-reports-recalls"},
    "CA": {"name": "加拿大 卫生部 消费品召回", "url": "https://recalls-rappels.canada.ca/en"},
    "AUC": {"name": "澳大利亚 竞争与消费者委员会 消费品召回 (ACCC，数据来自 OECD GlobalRecalls)", "url": "https://globalrecalls.oecd.org"},
    "KRC": {"name": "韩国 国家技术标准院 产品召回 (KATS，数据来自 OECD GlobalRecalls)", "url": "https://globalrecalls.oecd.org"},
}
# sources collected but not shown yet: the live site leaves them out until they are approved;
# sources still waiting for translation (the preview workflow sets SHOW_PENDING=1 to show them)
PENDING = () if os.environ.get("SHOW_PENDING") else ()
INTL = ("JP", "EU", "KR", "SG", "CPSC", "AU", "UK", "CA", "AUC", "KRC")


def apply_reviews(r, tt, firm_zh):
    """Use the latest reviewed translations and verified Chinese firm names.
    tt: {(kind, source): (zh, status)} from term_translations. Static reference tables always win."""
    raw = r.get("raw") or {}
    fei = r.get("fei") or raw.get("FEINumber") or ""
    r["firm_zh"] = firm_zh.get(fei, "") if r.get("src") == "US" else ""
    if r.get("src") in INTL and tt:
        return apply_intl(r, tt)
    if r.get("src") != "US" or not tt:
        return r
    machine = False
    po = r.get("product_orig") or ""
    if po not in normalize._fda_product_zh and ("fda_product", po) in tt:
        zh, st = tt[("fda_product", po)]
        r["product"] = zh; machine |= st == "machine"
    io = r.get("ind0") or raw.get("IndustryCodeDescription") or ""
    if io not in normalize.IND_ZH and ("fda_industry", io) in tt:
        zh, st = tt[("fda_industry", io)]
        r["ind"] = zh; machine |= st == "machine"
    parts = []
    for part in (r.get("detail") or "").split("；"):
        m = re.match(r"^(.*) \[(.+)\]$", part)
        if m and m.group(2) not in normalize.FDA_CODE and ("fda_code", m.group(2)) in tt:
            zh, st = tt[("fda_code", m.group(2))]
            part = f"{zh} [{m.group(2)}]"; machine |= st == "machine"
        parts.append(part)
    r["detail"] = "；".join(parts)
    r["machine_translated"] = machine
    return r


def apply_intl(r, tt):
    """Japan, EU, Korea: product, detail and problem types come from term_translations."""
    k = r["src"].lower()
    machine, hit = False, False
    po = r.get("product_orig") or ""
    if (f"{k}_product", po) in tt:
        zh, st = tt[(f"{k}_product", po)]
        r["product"] = zh; machine |= st == "machine"; hit = True
    do = {"EU": r.get("subj"), "SG": r.get("sgd"), "CPSC": r.get("cpscd"), "AU": r.get("aur"), "UK": r.get("ukd"), "CA": r.get("ukd"),
          "AUC": r.get("ukd"), "KRC": r.get("ukd")}.get(r["src"], r.get("vio"))
    if do and (f"{k}_detail", do) in tt:
        zh, st = tt[(f"{k}_detail", do)]
        r["detail"] = zh; machine |= st == "machine"; hit = True
    if do and r["src"] != "SG" and (f"{k}_prob", do) in tt:
        r["problems"] = [x for x in tt[(f"{k}_prob", do)][0].split("|") if x] or ["其他"]
    if hit:
        r["machine_translated"] = machine
    return r


def short(r):
    """Short keys keep the files small."""
    out = _short(r)
    if r.get("src") == "US":
        yes = lambda v: (v or "").strip() == "Yes"
        out["la"] = [1 if yes(r.get("fdalab")) else 0, 1 if yes(r.get("privlab")) else 0]  # FDA sample (per entry), importer's lab
    if r.get("firm_brand"):
        out["fb"] = r["firm_brand"]  # brand name entered in the admin page (optional)
    if r.get("firm_note"):
        out["fn"] = r["firm_note"]  # 前端提醒 entered in the admin page
    if r.get("firm_gone"):
        out["fd"] = 1  # verified firm marked dissolved (注销) in the admin page
    if r.get("firm_hk"):
        out["fh"] = 1  # verified firm registered in Hong Kong
    og = eu_origins(r)
    if og:
        out["og"] = og  # EU RASFF notification with several countries of origin (China may only be a raw-material origin)
    return out


ORIGIN_ZH = {"CN": "中国", "HK": "中国香港", "IN": "印度", "LK": "斯里兰卡", "US": "美国", "ZA": "南非", "CL": "智利",
             "EC": "厄瓜多尔", "IL": "以色列", "EG": "埃及", "PE": "秘鲁", "VN": "越南", "SM": "圣马力诺", "TH": "泰国",
             "UO": "不明"}


def eu_origins(r):
    """Chinese names of the origin countries when an EU notification lists more than one."""
    from .eu import COUNTRY
    cs = r.get("og") if r.get("src") == "EU" else None
    if not isinstance(cs, list) or len(cs) < 2:
        return []
    names = []
    for c in cs:
        iso = (c or {}).get("isoCode") or ""
        names.append(ORIGIN_ZH.get(iso) or COUNTRY.get(iso) or (c or {}).get("organizationName") or iso)
    return list(dict.fromkeys(n for n in names if n))


def _short(r):
    return {"id": r["id"], "src": r["src"], "d": r["pub_date"], "grp": r["grp"], "ind": r.get("ind") or "",
            "p": r.get("product") or "", "p0": r.get("product_orig") or "", "prob": r.get("problems") or [],
            "x": r.get("detail") or "", "lim": r.get("legal_limit") or "", "q": r.get("quantity") or "",
            "f": r.get("firm") or "", "imp": r.get("importer") or "", "lab": bool(r.get("lab_tested")),
            "e": r.get("entry_no") or "", "act": r.get("action") or "", "u": r.get("url") or "",
            "mt": bool(r.get("machine_translated")), "fz": r.get("firm_zh") or "",
            "nt": r.get("ntype") or "", "o": r.get("note") or "",
            "im": r.get("im") or [], "ims": r.get("im_src") or ""}


def run(out_dir):
    cols = "id,src,pub_date,grp,ind,product,product_orig,problems,detail,legal_limit,quantity,firm,importer,lab_tested,entry_no,action,url,machine_translated"
    cols += ",ntype,note,fdalab:raw->>FDASampleAnalysis,privlab:raw->>PrivateLabAnalysis,fei:raw->>FEINumber,ind0:raw->>IndustryCodeDescription,vio:raw->>violation,subj:raw->summary->>subject,sgdanger:raw->>danger,sgdesc:raw->>description,sgpic:raw->pictures,cpscd:raw->>_detail_src,cpscimg:raw->Images,aur:raw->>reason,og:raw->summary->originCountries,ukd:raw->>_detail_src,ukimg:raw->_img"
    rows = [r for r in db.fetch_all(cols) if r.get("src") not in PENDING]
    tt = {(t["kind"], t["source"]): (t["zh"], t["status"])
          for t in db.fetch_table("term_translations", "kind,source,zh,status", "&order=kind,source")}
    firm_zh = {f["fei"]: f["zh_name"] for f in db.fetch_table("firm_names", "fei,zh_name", "&order=fei")}
    zh_rows = db.fetch_table("firm_zh", "firm_key,zh_name,dissolved,brand,site_note,hk", "&order=firm_key")
    firm_brand = {f["firm_key"]: f["brand"] for f in zh_rows if (f.get("brand") or "").strip()}
    firm_note = {f["firm_key"]: f["site_note"].strip() for f in zh_rows if (f.get("site_note") or "").strip()}
    firm_zh2 = {f["firm_key"]: f["zh_name"] for f in zh_rows if f.get("zh_name")}
    firm_gone = {f["firm_key"] for f in zh_rows if f.get("dissolved")}
    firm_hk = {f["firm_key"] for f in zh_rows if f.get("hk")}
    try:  # misspelled names merged into one firm (admin table firm_alias)
        alias = {a["alias_key"]: a["firm_key"] for a in db.fetch_table("firm_alias", "alias_key,firm_key", "&order=alias_key")}
    except Exception as e:
        print("firm aliases skipped:", e)
        alias = {}
    for r in rows:
        raw = r.get("raw") or {}  # local mode returns whole records instead of the JSON-path columns
        for src, k, rk in (("SG", "sgdanger", "danger"), ("SG", "sgdesc", "description"), ("SG", "sgpic", "pictures"),
                           ("CPSC", "cpscd", "_detail_src"), ("CPSC", "cpscimg", "Images"), ("AU", "aur", "reason"),
                           ("UK", "ukd", "_detail_src"), ("UK", "ukimg", "_img"),
                           ("CA", "ukd", "_detail_src"), ("CA", "ukimg", "_img"),
                           ("AUC", "ukd", "_detail_src"), ("AUC", "ukimg", "_img"),
                           ("KRC", "ukd", "_detail_src"), ("KRC", "ukimg", "_img"),
                           ("EU", "og", "summary"),
                           ("US", "fdalab", "FDASampleAnalysis"), ("US", "privlab", "PrivateLabAnalysis")):
            if r.get(k) is None and r.get("src") == src:
                r[k] = (raw.get(rk) or {}).get("originCountries") if k == "og" else raw.get(rk)
        if r.get("src") == "SG":
            r["sgd"] = (r.get("sgdanger") or "") + (("\nDescription: " + r["sgdesc"]) if r.get("sgdesc") else "")
    imgs = images.approved()
    rows = [apply_reviews(r, tt, firm_zh) for r in rows]
    # verified Chinese names by merged English name, for every source
    for r in rows:
        if r.get("firm") and r.get("src") not in ("EU", "SG", "SFA"):
            keys = [firms.firm_key(x) for x in r["firm"].split("；")]
            keys = [alias.get(k, k) for k in keys]
            zh = "；".join(dict.fromkeys(firm_zh2[k] for k in keys if firm_zh2.get(k)))
            if zh:
                r["firm_zh"] = zh
            if any(k in firm_gone for k in keys):
                r["firm_gone"] = True
            if any(k in firm_hk for k in keys):
                r["firm_hk"] = True
            br = "；".join(dict.fromkeys(firm_brand[k].strip() for k in keys if firm_brand.get(k)))
            if br:
                r["firm_brand"] = br
            fn = " ".join(dict.fromkeys(firm_note[k] for k in keys if firm_note.get(k)))
            if fn:
                r["firm_note"] = fn
    for r in rows:
        if r.get("src") == "SG":
            r["im"] = ["sg:" + str(i) for i in (r.get("sgpic") or [])][:6]
        elif r.get("src") == "CPSC":
            r["im"] = [x["URL"] for x in (r.get("cpscimg") or []) if (x or {}).get("URL", "").startswith("https://")][:6]
        elif r.get("src") in ("UK", "CA", "AUC", "KRC"):
            r["im"] = ["img/" + p for p in (r.get("ukimg") or [])][:6]
        elif r["id"] in imgs:
            r["im"] = ["img/" + x["path"] for x in imgs[r["id"]]]
            r["im_src"] = images.host(imgs[r["id"]][0]["page"])
    try:
        cn = cn_site.rows()
    except Exception as e:  # the mainland table is optional; never block the export
        print("cn rows skipped:", e)
        cn = []
    rows += cn
    n_img = images.download_approved(os.path.join(out_dir, "img")) if imgs else 0
    try:  # UK photos (only files not already in the site folder are downloaded)
        n_img += images.download_uk(os.path.join(out_dir, "img"), [p for r in rows if r.get("src") in ("UK", "CA", "AUC", "KRC") for p in (r.get("ukimg") or [])])
    except Exception as e:
        print("uk photos skipped:", e)
    by_year, en_year, en_miss = defaultdict(list), defaultdict(list), defaultdict(int)
    for r in rows:
        s = short(r)
        by_year[str(r["pub_date"])[:4]].append(s)
        try:  # English homepage /en/: sources with official English text only
            e = en.record(r, s)
        except Exception as ex:
            print("english record skipped:", r.get("id"), ex)
            e = None
        if e:
            en_year[str(r["pub_date"])[:4]].append(e)
        elif r.get("src") in en.SOURCES:
            en_miss[r["src"]] += 1
    os.makedirs(os.path.join(out_dir, "data"), exist_ok=True)
    years = sorted(by_year, reverse=True)
    for y in years:
        with open(os.path.join(out_dir, "data", f"{y}.json"), "w", encoding="utf-8") as f:
            json.dump(by_year[y], f, ensure_ascii=False, separators=(",", ":"))
    meta = {
        "built": date.today().isoformat(),
        "from": min(str(r["pub_date"]) for r in rows), "to": max(str(r["pub_date"]) for r in rows),
        "years": {y: len(by_year[y]) for y in years}, "sources": {k: v for k, v in SOURCES.items() if k not in PENDING},
        "fa": alias,  # the site merges these firm keys in the firm ranking and hold tags
    }
    with open(os.path.join(out_dir, "data", "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    try:
        export_en(out_dir, en_year, alias)
        print(f"english records: {sum(len(v) for v in en_year.values())}, left out (no English original): {dict(en_miss)}")
        try:
            print("texts sent to Claude Duet for English:", en.queue_missing())
        except Exception as e:
            print("English queue not written:", e)
        en_page.build(out_dir)
    except Exception as e:  # the English page is optional; never block the export
        print("english page skipped:", e)
    try:
        n_holds = export_holds(out_dir, firm_zh2, firm_brand, firm_note, alias)
    except Exception as e:  # the hold lists are optional; never block the export
        print("holds skipped:", e)
        n_holds = 0
    print(f"hold list firms: {n_holds}")
    print(f"mainland sampling rows: {len(cn)}")
    print(f"exported {len(rows)} records in {len(years)} year files, {n_img} approved images")


def export_en(out_dir, en_year, alias):
    """site/data/en/: the same year files and meta.json, in English, for the English homepage /en/."""
    d = os.path.join(out_dir, "data", "en")
    os.makedirs(d, exist_ok=True)
    years = sorted(en_year, reverse=True)
    for y in years:
        with open(os.path.join(d, f"{y}.json"), "w", encoding="utf-8") as f:
            json.dump(en_year[y], f, ensure_ascii=False, separators=(",", ":"))
    dates = [r["d"] for v in en_year.values() for r in v]
    meta = {"built": date.today().isoformat(), "from": min(dates), "to": max(dates),
            "years": {y: len(en_year[y]) for y in years}, "sources": {k: v for k, v in en.SOURCES_EN.items() if k not in PENDING}, "fa": alias}
    with open(os.path.join(d, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)


def export_holds(out_dir, zh, brand=None, note=None, alias=None):
    """site/data/holds.json: firms currently on the FDA red list or under an Australian holding order."""
    # US, JP, KR from the table (synced daily); AU straight from its hand-refreshed file
    us = db.fetch_table("holds", "src,ref,firm_key,firm,groups,products_zh,reason,listed_on,url,removed_on",
                        "&src=in.(US,JP,KR)&removed_on=is.null&order=src,ref,firm_key")
    for e in us:
        e["listed_on"] = str(e["listed_on"]) if e.get("listed_on") else None
    entries = us + holds.au_rows()
    for e in entries:
        e["firm_key"] = (alias or {}).get(e["firm_key"], e["firm_key"])
    rows = holds.site_rows(entries, zh, brand, note)
    with open(os.path.join(out_dir, "data", "holds.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, separators=(",", ":"))
    return len(rows)
