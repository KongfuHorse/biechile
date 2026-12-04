"""English version of the records (site/data/en/*.json) for the English homepage /en/.

Only sources with official English text are included; their product names and details are the official
originals. Category, problem type and notice type stay as the Chinese codes the page logic uses, and the
English page shows them through LABELS. Actions and notes are built in Chinese from fixed phrases, so they are
turned back into English with PHRASES."""
import json
import os
import re

SOURCES = ("US", "SG", "EU", "UK", "CA", "CPSC", "AU", "SFA", "AUC", "KRC", "KR", "JP", "TW", "HK", "CN", "SZ")
# sources whose English is translated from the Chinese site text (pipeline/en_tr.json), not an official original
TRANSLATED = ("KR", "JP", "TW", "HK", "CN", "SZ")

SOURCES_EN = {
    "US": {"name": "US FDA import refusals", "url": "https://datadashboard.fda.gov/oii/cd/imprefusals.htm"},
    "EU": {"name": "EU Rapid Alert System for Food and Feed (RASFF)", "url": "https://webgate.ec.europa.eu/rasff-window/screen/search"},
    "SG": {"name": "EU Safety Gate (non-food dangerous products)", "url": "https://ec.europa.eu/safety-gate-alerts/screen/webReport"},
    "SFA": {"name": "Singapore Food Agency recalls", "url": "https://www.sfa.gov.sg/news-publications/newsroom"},
    "CPSC": {"name": "US Consumer Product Safety Commission recalls (CPSC)", "url": "https://www.cpsc.gov/Recalls"},
    "AU": {"name": "Australia Department of Agriculture failing food reports",
           "url": "https://www.agriculture.gov.au/biosecurity-trade/import/goods/food/inspection-testing/failing-food-reports"},
    "UK": {"name": "UK Office for Product Safety and Standards reports and recalls (OPSS)", "url": "https://www.gov.uk/product-safety-alerts-reports-recalls"},
    "CA": {"name": "Health Canada consumer product recalls", "url": "https://recalls-rappels.canada.ca/en"},
    "AUC": {"name": "Australia ACCC consumer product recalls (data from OECD GlobalRecalls)", "url": "https://globalrecalls.oecd.org"},
    "KRC": {"name": "Korea KATS product recalls (data from OECD GlobalRecalls)", "url": "https://globalrecalls.oecd.org"},
    "KR": {"name": "Korea MFDS import food violations", "url": "https://impfood.mfds.go.kr/CFCEE01F01"},
    "JP": {"name": "Japan MHLW imported food violations", "url": "https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/shokuhin/yunyu_kanshi/ihan/index.html"},
    "TW": {"name": "Taiwan FDA border inspection failures", "url": "https://www.fda.gov.tw/UnsafeFood/UnsafeFood.aspx"},
    "HK": {"name": "Hong Kong Centre for Food Safety", "url": "https://www.cfs.gov.hk/english/whatsnew/whatsnew_fa/whatsnew_fa.html"},
    "CN": {"name": "China SAMR product quality spot checks", "url": "https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/spcjs/"},
    "SZ": {"name": "Shenzhen market regulator spot checks", "url": "https://amr.sz.gov.cn/xxgk/qt/ztlm/zdlygk/sygk/spzl_zd/"},
}

# category, problem type and notice type: Chinese code -> English label shown on the page
LABELS = {
    # categories
    "食品": "Food", "膳食补充剂": "Dietary supplements", "食品接触材料": "Food contact materials", "医疗器械": "Medical devices",
    "玩具": "Toys", "电器": "Electrical appliances", "烟草": "Tobacco and e-cigarettes", "药品": "Drugs", "儿童用品": "Childcare products",
    "化妆品": "Cosmetics", "灯具灯串": "Lighting and light chains", "运动休闲用品": "Sports and leisure", "机械工具": "Machinery and tools",
    "服装纺织": "Clothing and textiles", "电子辐射产品": "Radiation-emitting electronics", "防护用品": "Protective equipment",
    "首饰配饰": "Jewellery and accessories", "其他非食品": "Other non-food", "化学品": "Chemicals", "家具": "Furniture",
    "厨房用品": "Kitchenware", "烟花爆竹": "Fireworks", "装饰品": "Decorations", "打火机": "Lighters", "机动车及配件": "Motor vehicles and parts",
    "激光笔": "Laser pointers", "饲料": "Animal feed", "兽药/动物用品": "Veterinary and pet products", "小商品": "Small goods",
    "通讯电子": "Communication devices", "燃气器具": "Gas appliances", "文具": "Stationery", "建材": "Building materials",
    "仿食品产品": "Food-imitating products",
    # problem types
    "手续/审批": "Registration/approval", "化学有害物": "Harmful chemicals", "受伤": "Injury", "卫生/生产": "Hygiene/manufacturing",
    "窒息/勒颈": "Choking/strangulation", "标签": "Labelling", "火灾/烧伤": "Fire/burns", "触电": "Electric shock",
    "污染物": "Contaminants", "产品标准": "Product standards", "环境危害": "Environmental hazard", "色素/添加剂": "Colours/additives",
    "农药残留": "Pesticide residues", "其他": "Other", "材质/溶出": "Material/migration", "微生物": "Microbiological",
    "视力/听力损伤": "Damage to sight/hearing", "兽药残留": "Veterinary drug residues", "溺水": "Drowning", "非法添加": "Illegal additives",
    # notice types
    "严重风险": "Serious risk", "召回": "Recall", "安全报告": "Safety report", "边境拒绝": "Border rejection",
    "其他风险等级": "Other risk level", "预警通报": "Alert", "信息通报（跟进）": "Information for follow-up",
    "信息通报（关注）": "Information for attention", "其他类型通报": "Other notification", "市场召回": "Market recall",
    "召回已撤销": "Recall withdrawn", "有异议，未获认可": "Objection not accepted", "标称企业异议成立": "Named firm's objection upheld",
    "有异议": "Objection raised", "违规样本": "Unsatisfactory sample", "食物警报": "Food alert",
    "建材装修": "Building and decoration materials", "农资": "Farm inputs",
}

# fixed Chinese phrases in actions and notes -> English; applied longest first
PHRASES = {
    "拒绝入境": "Refused entry", "通报国": "Notifying country", "召回": "Recall", "型号": "Model", "严重风险": "Serious risk",
    "条码": "Barcode", "撤出市场": "Withdrawal from the market", "向消费者召回": "Recall from consumers", "编号": "Ref.",
    "批号": "Batch", "电商平台下架": "Removed from online marketplace", "通报方": "Notified by", "风险等级": "Risk level",
    "边境拒绝进口": "Rejected at the border", "销售时间": "Sold", "风险评估": "Risk assessment", "通报依据": "Basis",
    "销毁": "Destruction", "加拿大售出": "Sold in Canada", "地方贸易标准部门": "Local Trading Standards",
    "安全报告": "Safety report", "销售平台": "Sold on", "数量": "Quantity", "生产商所在地": "Manufacturer location", "品牌": "Brand",
    "向消费者发出警告": "Warning to consumers", "检出值": "Found", "禁止销售": "Sales ban", "退款": "refund",
    "口岸检查": "Border control", "信息通报": "Information notification", "边境拒绝": "Border rejection",
    "货物扣留": "consignment detained", "亚马逊": "Amazon", "市场官方抽检": "Official market control",
    "其他风险等级": "Other risk level", "英国产品安全与标准办公室": "Office for Product Safety and Standards",
    "销毁或退回原产国": "Destroyed or re-exported", "检测结果": "Result", "依据": "Standard", "预警通报": "Alert",
    "跟进": "for follow-up", "停止销售": "Sales stopped", "关注": "for attention", "官方扣留": "Official detention",
    "澳新食品标准": "Food Standards Code", "其他类型通报": "Other notification", "商品号": "item", "随机监测": "Random surveillance",
    "更换": "replacement", "企业自检": "Company's own check", "通知主管部门": "Informing authorities",
    "通知收货方": "Informing recipients", "维修": "repair", "公开警示": "Public warning", "风险食品检查": "Risk food inspection",
    "货物已放行": "consignment released", "从收货方撤回": "Withdrawal from recipients", "退回或销毁": "Re-dispatch or destruction",
    "通知发货方": "Informing consignor", "退回发货方": "Return to consignor", "专业用途产品": "Professional product",
    "监督召回/撤回": "Monitoring of recall/withdrawal", "企业自行扣留": "Detained by operator", "网店名": "Online shop",
    "速卖通": "AliExpress", "退回": "Re-dispatch", "数量不详": "quantity unknown", "消费者投诉": "Consumer complaint",
    "转运至目的地": "consignment transported to destination", "已无库存": "No stock left", "媒体监测": "Media monitoring",
    "原产地": "Origin", "加强检查": "Reinforced checks", "海关封存": "Placed under customs seals", "未采取措施": "No measures taken",
    "查封": "Seizure", "英国健康与安全执行局": "Health and Safety Executive", "改造整改": "Modification",
    "重新贴标": "Relabelling", "仿冒产品": "Counterfeit product", "警告销售商": "Warning to seller", "原产国": "Country of origin",
    "改作非食用/饲料用途": "Use for purposes other than food/feed", "市场召回": "Market recall", "附条件销售": "Sale subject to conditions",
    "海关监管中": "under customs control", "批次/日期": "Batch/date", "临时禁止销售": "Temporary sales ban",
    "北爱尔兰环境卫生部门": "Northern Ireland Environmental Health", "改作饲料": "Use as feed",
    "非成员国官方检查": "Official control in a non-member country", "加贴警示标签": "Warning labels added", "食物中毒": "Food poisoning",
    "加贴标签": "Labels added", "邮政编码": "Postcode", "认证编号": "Certification no.", "生产日期": "Production date",
    "新加坡食品局已撤销召回": "SFA withdrew the recall", "检测方法导致假阳性": "the test method gave a false positive",
    "产品已恢复销售": "the product is back on sale", "消费者可继续食用": "consumers can continue to eat it", "更新": "updated",
    "召回已撤销": "Recall withdrawn", "英国驾驶员和车辆标准局": "Driver and Vehicle Standards Agency", "修改说明书": "Instructions revised",
    "风险等级：高": "Risk level: High", "风险等级：中": "Risk level: Medium", "风险等级：低": "Risk level: Low",
    "风险评估：严重": "Risk assessment: Serious", "风险等级：严重": "Risk level: Serious", "不严重": "Not serious",
    "可能严重": "Potentially serious", "潜在风险": "Potential risk", "未定": "Undecided", "无风险": "No risk",
    # countries and places
    "德国": "Germany", "波兰": "Poland", "瑞典": "Sweden", "法国": "France", "匈牙利": "Hungary", "意大利": "Italy", "荷兰": "Netherlands",
    "西班牙": "Spain", "芬兰": "Finland", "比利时": "Belgium", "捷克": "Czechia", "爱尔兰": "Ireland", "立陶宛": "Lithuania",
    "丹麦": "Denmark", "斯洛伐克": "Slovakia", "卢森堡": "Luxembourg", "罗马尼亚": "Romania", "塞浦路斯": "Cyprus", "奥地利": "Austria",
    "马耳他": "Malta", "斯洛文尼亚": "Slovenia", "克罗地亚": "Croatia", "拉脱维亚": "Latvia", "挪威": "Norway", "希腊": "Greece",
    "爱沙尼亚": "Estonia", "葡萄牙": "Portugal", "保加利亚": "Bulgaria", "瑞士": "Switzerland", "冰岛": "Iceland", "英国": "United Kingdom",
    "北爱尔兰": "Northern Ireland", "中国香港": "Hong Kong, China", "中国": "China", "列支敦士登": "Liechtenstein",
}
_PHRASE_RE = re.compile("|".join(re.escape(k) for k in sorted(PHRASES, key=len, reverse=True)))
_MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_HAN = re.compile(r"[㐀-鿿]")


def tr(s):
    """Chinese phrases built by the pipeline -> English. Original text (often English) is kept as it is."""
    if not s or not _HAN.search(s):
        return s or ""
    s = re.sub(r"(\d{4})年(\d{1,2})月(至)?", lambda m: f"{_MON[int(m.group(2)) - 1]} {m.group(1)}" + (" to " if m.group(3) else ""), s)
    s = re.sub(r"约\s*", "approx. ", s)
    s = re.sub(r"([\d,]+)\s*件", r"\1 units", s)
    s = re.sub(r"(\d+)号", r"\1", s)
    s = _PHRASE_RE.sub(lambda m: PHRASES[m.group(0)], s)
    for a, b in (("（", " ("), ("）", ")"), ("、", ", "), ("；", "; "), ("：", ": "), ("，", ", "), ("。", ". ")):
        s = s.replace(a, b)
    return re.sub(r"\(\s+", "(", re.sub(r"  +", " ", s)).strip()


# FDA import refusal charge codes -> short English statement
FDA_EN = {
    "708LBLFIRM": "Label lacks name and place of business of manufacturer or distributor", "708LISTING": "Drug not listed",
    "708NODFL": "OTC drug lacks Drug Facts label", "708NODIREC": "Lacks adequate directions for use",
    "708NOREG": "Manufacturer not registered with FDA", "807REFUSAL": "Foreign establishment refused FDA inspection",
    "ADDDRUGBIO": "Food contains an added drug or biological product", "ADDED BULK": "Substance added to increase bulk or hide inferiority",
    "AF-NONRSP": "Acidified food firm did not respond to FDA", "ALLERGEN": "Undeclared allergen",
    "ALRGN402A4": "Contains a major food allergen through cross-contact", "BACTERIA": "Contains pathogenic bacteria",
    "CHOKE HZRD": "Foreign object or choking hazard", "COL ADDED": "Contains an unsafe colour additive",
    "COLOR LBLG": "Artificial colour not declared", "COLORLABEL": "Colour additive not declared prominently",
    "CONTAINER": "Container contains a poisonous or harmful substance", "COSM COLOR": "Cosmetic contains a non-permitted colour",
    "COSM MISB": "Cosmetic misbranded", "COSM MISB2": "Cosmetic misbranded", "COSMETFPLA": "Cosmetic contains undeclared colour",
    "COSMETIC": "Cosmetic ingredients made under insanitary conditions", "COSMETLBLG": "Cosmetic labelling not compliant",
    "CSTIC LBLG": "Cosmetic labelling not compliant", "CYCLAMATE": "Contains cyclamate",
    "DANGEROUS": "Dangerous to health when used as directed", "DE IMP GMP": "Device not made under good manufacturing practice",
    "DEVGMPS": "Device not made under good manufacturing practice", "DEVICEGMPS": "Device not made under good manufacturing practice",
    "DIETARYING": "Dietary supplement labelling not compliant", "DIETARYLBL": "Dietary supplement labelling not compliant",
    "DIRECTIONS": "Lacks adequate directions for use", "DIRSEXMPT": "Lacks adequate directions for use",
    "DR QUALITC": "Drug strength or quality differs from its claim", "DR QUALITY": "Drug quality below compendial standard",
    "DRG REF EI": "Drug firm refused or delayed inspection", "DRUG GMPS": "Drug not made under good manufacturing practice",
    "DRUG NAME": "Drug name or ingredients not on label", "DV NAME": "Device label lacks name",
    "DV QUALITY": "Device strength, quality or purity differs from its claim", "EXCESS SUL": "Excess sulfites",
    "FAILS STD": "Fails device performance standard", "FALSE": "False or misleading labelling", "FALSEDRUG": "False or misleading drug labelling",
    "FILTH": "Contains filth", "FILTHY": "Filthy, putrid or decomposed", "FLAVR LBLG": "Artificial flavouring not declared",
    "FOREIGN OB": "Contains a foreign object", "FRNMFGREG": "Foreign manufacturer not registered",
    "FSVP VIO": "Importer did not meet Foreign Supplier Verification Program (FSVP) rules", "HEALTH C": "Unauthorised nutrient or health claim",
    "HELD INSAN": "Prepared, packed or held under insanitary conditions", "HISTAMINE": "Histamine above limit",
    "HOLES": "Device defective or with holes", "IMITATION": "Imitation food not labelled as imitation",
    "IMPTRHACCP": "Importer did not apply HACCP", "INADPRCCTL": "Inadequate process control", "INCONSPICU": "Label information not prominent",
    "INSANITARY": "Prepared, packed or held under insanitary conditions", "JUICE %": "Juice percentage not declared",
    "LABELING": "Labelling not compliant", "LACKS FIRM": "Label lacks firm name and address", "LACKS N/C": "Net contents not declared",
    "LBLG ADVER": "Misleading labelling or advertising", "LENS CERT": "Lens impact-resistance certification false",
    "LIST INGRE": "Ingredients not listed", "LISTERIA": "Listeria", "MELAMINE": "Contains melamine",
    "MFR INJ": "Manufacturing conditions may be injurious to health", "MFR INSAN": "Manufactured under insanitary conditions",
    "MFRHACCP": "Manufacturer did not apply HACCP", "N-RX INACT": "OTC drug lacks inactive ingredients",
    "NCONTACT": "Dietary supplement lacks contact information", "NDIDIETSP": "Contains an undeclared new dietary ingredient",
    "NEEDS ACID": "Acidified food process not compliant", "NEEDS FCE": "Low-acid or acidified canning firm not registered",
    "NEW VET DR": "Unapproved new animal drug", "NIOSH-EUA": "Respirator lot failed testing; distribution not allowed",
    "NITROFURAN": "Contains nitrofurans", "NO 510(K)": "Device lacks 510(k) clearance", "NO ENGLISH": "Label not in English",
    "NO LICENSE": "Unlicensed biological product or drug", "NO PMA": "Device lacks premarket approval",
    "NO PMA/PDP": "Class III device lacks premarket approval", "NO PROCESS": "Process not filed", "NO REGISTR": "Electronic product report not filed",
    "NO TAG": "Lacks certification label", "NOCONTACT": "OTC drug label lacks domestic contact information",
    "NON STD": "Fails electronic product performance standard", "NONCOMELT": "Electronic product not compliant with standard",
    "NONRX505G": "OTC drug not marketed under section 505G", "NONSTEEL": "Reusable stainless steel device labelled as single use",
    "NOT IMPACT": "Spectacle lens not impact resistant", "NOT LISTED": "Product not listed", "NUTRIT LBL": "Lacks nutrition labelling",
    "PB-FOOD": "Contains lead", "PESTICIDE": "Pesticide residues", "PLANT PART": "Dietary supplement lacks plant part",
    "POIS CHLOR": "Contains chloramphenicol", "POISON PKG": "Drug packaging fails the Poison Prevention Packaging Act",
    "POISONORD": "Contains a poisonous or harmful substance", "POISONOUS": "Contains a poisonous or harmful substance",
    "POSS N/STR": "May contain filth or decomposed matter", "PRESRV LBL": "Preservative not declared",
    "REFUSE EI": "Firm refused or delayed FDA inspection", "REGISTERED": "Distributor not registered",
    "RX DEVICE": "Prescription device lacks Rx legend", "RX LEGEND": "Prescription drug lacks Rx legend", "RXLABEL": 'Lacks "Rx only"',
    "RXPERSONAL": "Device requires a prescription", "SALMONELLA": "Salmonella", "SBGINSENG": "Falsely sold as ginseng",
    "STD IDENT": "Does not meet the standard of identity", "STD LABEL": "Not labelled as required by the performance standard",
    "STD NAME": "Does not meet standard name requirements", "STD QUALIT": "Below standard quality and not labelled so",
    "STERILITY": "Sterility not assured", "SUBSTITUTE": "Drug substituted in whole or in part",
    "SULFITELBL": "Sulfites not declared", "SUPPL GMP": "Dietary supplement not made under good manufacturing practice",
    "TAMPERING": "Tamper-evident packaging not compliant", "TP FLAVOR": "Tobacco product violates flavour standard",
    "TP NO PMTA": "Tobacco product lacks marketing authorisation", "TP NO SE": "Tobacco product lacks substantial equivalence order",
    "TP VIOL911": "Tobacco product makes unauthorised modified-risk claims", "TPADFALSE": "False or misleading tobacco advertising",
    "TPFDA4ALBL": "Tobacco label implies the product is safer", "TPFDA4BLBL": "Tobacco labelling not compliant",
    "TPLABFALSE": "False or misleading tobacco labelling", "TPLACKFIRM": "Tobacco product lacks firm name",
    "TPLACKSNC": "Tobacco product lacks net contents", "TPLKUSSLLB": 'Tobacco product lacks "for sale only in the US"',
    "TPNICWARN": "Tobacco product lacks nicotine warning", "TPNOWRNLBL": "Tobacco product lacks warning label",
    "UNAPPROVED": "Unapproved new drug", "UNDER PRC": "Under-processed and made under insanitary conditions",
    "UNFIT4FOOD": "Unfit for food", "UNSAFE ADD": "Contains an unsafe food additive", "UNSAFE COL": "Contains an unsafe colour additive",
    "UNSFDIETLB": "Dietary ingredient presents a significant risk", "UNSFDIETSP": "Not enough safety information for a dietary ingredient",
    "UNSFDIETUS": "Unsafe dietary ingredient", "USUAL NAME": "Common name not on label", "VETDRUGRES": "Veterinary drug residues",
    "WARNINGS": "Lacks warnings", "WRONG IDEN": "Sold under the name of another food", "YELLOW #5": "Undeclared FD&C Yellow No. 5",
}

# Singapore Food Agency: the pipeline only keeps a Chinese reason (from the PDF), so these few are translated here
SFA_EN = {
    "检出甜蜜素（以环己基氨基磺酸计）": "Cyclamate (as cyclamic acid) detected",
    "检出牛奶（乳制品过敏原），但未在食品包装标签上声明": "Milk (dairy allergen) detected but not declared on the label",
    "检出甜蜜素（以环己基氨基磺酸计），坚果类产品中不允许使用该物质": "Cyclamate (as cyclamic acid) detected; it is not permitted in nut products",
    "检出环己基氨基磺酸盐（以环己基氨基磺酸计）及糖精超出允许限量。环己基氨基磺酸盐在坚果和籽类产品中不允许使用，糖精在坚果和籽类产品中的使用量有最高限量。":
        "Cyclamate (as cyclamic acid) detected and saccharin above the permitted level. Cyclamate is not permitted in nuts and seeds, "
        "and saccharin has a maximum level in nuts and seeds.",
    "检出未在食品包装标签上标明的过敏原二氧化硫": "Undeclared allergen sulphur dioxide detected",
    "因含有甜蜜素（Cyclamate）和安赛蜜（Acesulfame-K）被召回": "Recalled for containing cyclamate and acesulfame-K",
    "环己基氨基磺酸（以环己基氨基磺酸计）和安赛蜜超过允许限量": "Cyclamate (as cyclamic acid) and acesulfame-K above permitted levels",
    "含有未声明的致敏原、二氧化硫": "Contains an undeclared allergen, sulphur dioxide",
    "检测到二氧化硫，未在食品包装标签上标明。二氧化硫属于过敏原，新加坡食品局已要求进口商Y K Private Limited召回相关产品，召回正在进行中。":
        "Sulphur dioxide detected but not declared on the label. Sulphur dioxide is an allergen; SFA has directed the importer "
        "Y K Private Limited to recall the product, and the recall is ongoing.",
    "可能因包装缺陷导致罐内存在锈迹，影响罐体完整性，故召回。": "Recalled because a packaging defect may have caused rust inside the can, affecting can integrity.",
}


def fda_detail(zh):
    """'产品未登记列名 [NOT LISTED]；...' -> 'Product not listed [NOT LISTED]; ...'"""
    out = []
    for part in (zh or "").split("；"):
        m = re.match(r"^(.*) \[(.+)\]$", part)
        if m:
            out.append(f"{FDA_EN.get(m.group(2), m.group(2))} [{m.group(2)}]")
            continue
        m = re.match(r"^代码(\S+?)（FDA代码表未收录）$", part)
        out.append(f"Code {m.group(1)} (not in FDA code table)" if m else tr(part))
    return "; ".join(x for x in out if x)


def detail(r):
    """English detail from the official original; None when there is none."""
    s = r["src"]
    if s == "US":
        return fda_detail(r.get("detail"))
    if s == "SFA":
        return SFA_EN.get(r.get("detail") or "")
    orig = {"EU": r.get("subj"), "SG": r.get("sgd"), "CPSC": r.get("cpscd"), "UK": r.get("ukd"), "CA": r.get("ukd"),
            "AUC": r.get("ukd"), "KRC": r.get("ukd"),
            "AU": r.get("aur")}.get(s)
    return (orig or "").strip() or None


def record(r, zh_short):
    """zh_short: the record as written to data/<year>.json. Returns the English record, or None to leave it out."""
    if r.get("src") not in SOURCES:
        return None
    if r["src"] in TRANSLATED:
        return record6(zh_short)
    x = detail(r)
    if x is None:
        return None
    e = dict(zh_short)
    e["p"] = (r.get("product_orig") or "").strip() or tr(zh_short.get("p") or "")
    e["p0"] = ""
    e["x"] = x
    e["ind"] = (r.get("ind0") or (r.get("raw") or {}).get("IndustryCodeDescription") or "").title() if r["src"] == "US" else ""
    for k in ("act", "o", "lim", "q", "imp"):
        e[k] = tr(zh_short.get(k) or "")
    e["mt"] = r["src"] == "SFA"
    e["im"] = [("/" + p) if p.startswith("img/") else p for p in zh_short.get("im") or []]
    return e


# ---- sources translated from the Chinese site text: Korea, Japan, Taiwan, Hong Kong, mainland, Shenzhen ----
# en_tr.json: kind -> {Chinese text as on the Chinese site -> English}. P product, D detail, L limit, T category,
# A action (Japan, Hong Kong), N note value. Records whose product or detail has no English yet are left out.
_TR = None


def _tr6():
    """en_tr.json (the first full translation, Dec 2026) plus what Claude Duet added later: term_translations
    rows of kind en_P, en_D, ... (source = the Chinese text, zh = the English)."""
    global _TR
    if _TR is None:
        _TR = json.load(open(os.path.join(os.path.dirname(__file__), "en_tr.json"), encoding="utf-8"))
        from . import db
        try:
            for x in db.fetch_table("term_translations", "kind,source,zh", "&kind=like.en_*&order=kind,source"):
                _TR.setdefault(x["kind"][3:], {})[x["source"]] = x["zh"]
        except Exception as e:
            print("English translations from the database not loaded:", e)
    return _TR


# Chinese texts with no English yet: (kind, text) -> {"src", "context"}; sent to the queue for Claude Duet
MISSING = {}


def queue_missing():
    from . import mt
    by_kind = {}
    for (kind, zh), info in MISSING.items():
        by_kind.setdefault(kind, []).append((zh, {"zh": zh, **info}))
    n = sum(mt.queue("en", kind, rows) for kind, rows in by_kind.items())
    MISSING.clear()
    return n


_CJK = re.compile(r"[぀-ヿ㐀-鿿가-힯]")

ACT6 = {"国家监督抽查不合格": "Failed national product quality spot check", "监督抽检不合格": "Failed official sampling inspection",
        "深圳市监督抽检不合格": "Failed Shenzhen official sampling inspection", "深圳市监督抽查不合格": "Failed Shenzhen product quality spot check",
        "退回或销毁": "Returned or destroyed", "该批不合格产品依规定退运或销毁。": "The lot was returned or destroyed as required.",
        "该批不合格产品依规定销毁。": "The lot was destroyed as required.", "停售": "Sale stopped", "停售、回收": "Sale stopped and recalled"}
JP_ACT = {"销毁": "Destroyed", "退回": "Returned", "责令销毁或退回（全部封存）": "Ordered destroyed or returned (entire lot held)",
          "责令销毁或退回（部分已售出、其余封存中）": "Ordered destroyed or returned (partly sold, rest held)",
          "责令销毁或退回（部分已消费、其余封存中）": "Ordered destroyed or returned (partly consumed, rest held)",
          "全部已售出": "All sold", "全部已消费": "All consumed", "全部已销毁": "All destroyed", "全部销毁": "All destroyed",
          "部分已消费、其余销毁": "Partly consumed, rest destroyed", "部分已消费、其余已召回并销毁": "Partly consumed, rest recalled and destroyed",
          "部分已售出、其余销毁": "Partly sold, rest destroyed", "部分已售出、部分已销毁、其余封存中": "Partly sold, partly destroyed, rest held",
          "部分退回、其余销毁": "Partly returned, rest destroyed", "一部退回、残余销毁": "Partly returned, rest destroyed",
          "一部退回、残销毁": "Partly returned, rest destroyed", "销毁、一部退回": "Destroyed, partly returned",
          "退回・销毁": "Returned/destroyed", "退回及销毁": "Returned and destroyed", "销毁(焚烧)": "Destroyed (incinerated)", "焚烧": "Incinerated",
          "第三国輸出": "Exported to a third country", "出口至第三国（中国香港）": "Exported to a third country (Hong Kong, China)",
          "改作非食用（飼料用）": "Diverted to non-food use (animal feed)", "改作非食用（工業用）": "Diverted to non-food use (industrial)",
          "用作非食用原料": "Used as non-food raw material", "RPF再生利用": "Recycled as RPF"}
JP_INSP = {"企业自检": "voluntary inspection", "自主検査": "voluntary inspection", "命令检查": "inspection order", "検査命令": "inspection order",
           "监测检查": "monitoring inspection", "モニタリング検査": "monitoring inspection", "行政检查": "administrative inspection",
           "行政検査": "administrative inspection", "指导检查": "guidance inspection", "入境检查": "border inspection"}
KR_IND = {"加工食品": "Processed food", "农林产品": "Agricultural and forestry products", "水产品": "Fishery products",
          "食品添加剂": "Food additives", "畜产品": "Livestock products", "健康功能食品": "Health functional foods"}
NOTE_LABEL = {"规格": "Spec", "被抽样单位": "Sampled at", "生产日期": "Production date", "承检机构": "Testing lab",
              "标称生产单位所在地": "Stated manufacturer location", "商标": "Trademark", "来源": "Source", "检疫所": "Quarantine station",
              "出口企业所在省份": "Exporter's province", "备注": "Note", "委托方": "Commissioned by", "处理机关": "Handled by",
              "异议情况": "Objection", "此日期前最佳": "Best before", "此日期或之前食用": "Use by", "品牌": "Brand", "产品品牌": "Brand",
              "经销": "Distributor", "分销": "Distributor", "原产地": "Origin", "来源地": "Origin", "标称原产地": "Stated origin",
              "抽取样本地点": "Sampled at", "淨重": "Net weight", "净重": "Net weight", "重量": "Weight", "容量": "Volume", "包装": "Pack",
              "进口": "Importer", "入口商": "Importer", "香港进口商/分销商": "Hong Kong importer/distributor", "制造": "Manufacturer",
              "出品": "Producer", "总经销": "Main distributor", "独家经销商": "Sole distributor", "分装": "Packed by", "加工": "Processed by",
              "销售": "Seller", "代理": "Agent", "总代理": "Main agent", "监制": "Supervised by", "热线": "Hotline", "网店名称": "Online shop",
              "稀释剂": "Thinner", "固化剂": "Hardener", "受影响批次的销售时间": "Affected lots sold", "备": "Reserve samples",
              "备样": "Reserve samples", "尺码": "Size", "高": "Height", "下口": "Bottom opening", "型号": "Model",
              "输入电压": "Input voltage", "输入功率": "Input power", "输出电压": "Output voltage", "输出电流": "Output current",
              "直流输出电压": "DC output voltage", "直流输出电流": "DC output current", "加热功率": "Heating power",
              "USB 模块输 出": "USB module output", "USB 总输出": "USB total output"}
NOTE_SKIP = {"产品资料如下", "有关产品资料如下", "产品详情如下"}
# labels whose values are names: kept as written (firm names stay in the original language)
NOTE_KEEP = {"被抽样单位", "委托方", "经销", "制造", "进口", "出品", "总经销", "分装", "销售", "代理", "监制", "网店名称", "总代理", "分销",
             "加工", "商标", "品牌", "产品品牌", "香港进口商/分销商", "入口商", "独家经销商", "热线"}
PROVINCE = {"北京": "Beijing", "天津": "Tianjin", "上海": "Shanghai", "重庆": "Chongqing", "河北": "Hebei", "山西": "Shanxi",
            "辽宁": "Liaoning", "吉林": "Jilin", "黑龙江": "Heilongjiang", "黑龙": "Heilongjiang", "江苏": "Jiangsu", "浙江": "Zhejiang",
            "安徽": "Anhui", "福建": "Fujian", "江西": "Jiangxi", "山东": "Shandong", "河南": "Henan", "湖北": "Hubei", "湖南": "Hunan",
            "广东": "Guangdong", "海南": "Hainan", "四川": "Sichuan", "贵州": "Guizhou", "云南": "Yunnan", "陕西": "Shaanxi", "甘肃": "Gansu",
            "青海": "Qinghai", "内蒙古": "Inner Mongolia", "内蒙": "Inner Mongolia", "广西": "Guangxi", "西藏": "Tibet", "宁夏": "Ningxia",
            "新疆": "Xinjiang", "中国台湾": "Taiwan, China", "中国香港": "Hong Kong, China", "中国内地": "Mainland China", "中国": "China",
            "俄罗斯": "Russia", "土耳其": "Turkey", "美国": "United States", "——": "—"}
JP_STATION = {"横浜": "Yokohama", "福岡": "Fukuoka", "成田空港": "Narita Airport", "広島": "Hiroshima", "仙台": "Sendai", "大阪": "Osaka",
              "川崎": "Kawasaki", "名古屋": "Nagoya", "東京": "Tokyo", "神戸二課": "Kobe (2nd division)", "門司": "Moji", "神戸": "Kobe",
              "関西空港": "Kansai Airport", "那覇": "Naha", "羽田空港": "Haneda Airport", "東京二課": "Tokyo (2nd division)", "小樽": "Otaru",
              "新潟": "Niigata", "清水": "Shimizu", "長崎": "Nagasaki", "鹿児島": "Kagoshima", "福岡空港": "Fukuoka Airport",
              "中部空港": "Chubu Airport", "下関": "Shimonoseki", "小松空港": "Komatsu Airport", "千葉": "Chiba", "四日市": "Yokkaichi",
              "博多": "Hakata", "敦賀": "Tsuruga", "苫小牧": "Tomakomai"}


def _place(v):
    v = v.strip()
    if v in PROVINCE:
        return PROVINCE[v]
    m = re.fullmatch(r"(.+?)(省|市|壮族自治区|回族自治区|维吾尔自治区|自治区)", v)
    return PROVINCE.get(m.group(1)) if m else None


def _date(v):
    """'2024年1月2日' -> '2024-01-02'; other date spellings are already free of Chinese."""
    v = re.sub(r"(\d{4})年(\d{1,2})月(\d{1,2})日", lambda m: f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}", v)
    v = re.sub(r"(\d{4})年(\d{1,2})月", lambda m: f"{m.group(1)}-{int(m.group(2)):02d}", v)
    return re.sub(r"(\d)[年月]", r"\1", v)


_CTX = {}


def _look(kind, zh, ask=True):
    """English for Chinese site text; text with no CJK is returned as it is; None when no translation
    (then, with ask, the text goes on the list for Claude Duet)."""
    zh = (zh or "").strip()
    if not zh or not _CJK.search(zh):
        return zh
    out = _tr6().get(kind, {}).get(zh)
    if out is None and ask:
        MISSING.setdefault((kind, zh), dict(_CTX))
    return out


def _note_part(part, src):
    m = re.match(r"^\s*([^：︰]{1,14})[：︰](.*)$", part)
    _CTX.pop("label", None)
    if not m:
        return _look("N", part)
    lab, val = m.group(1).strip(), m.group(2).strip()
    _CTX["label"] = lab
    if lab in NOTE_SKIP:
        return ""
    name = NOTE_LABEL.get(lab)
    if not name:
        return _look("N", part)
    if lab in NOTE_KEEP:
        out = val
    elif lab in ("标称生产单位所在地", "出口企业所在省份", "标称原产地", "原产地", "来源地"):
        out = _place(val)
    elif lab == "检疫所":
        out = JP_STATION.get(val, val)
    elif lab == "来源":
        mm = re.search(r"（(\d{4})年(\d{1,2})月）", val)
        out = ("Korea MFDS list of violations by Chinese food exports" + (f" ({_MON[int(mm.group(2)) - 1]} {mm.group(1)})" if mm else "")
               + ", as compiled in Chinese by the Guangdong WTO/SPS platform") if "广东省WTO/SPS" in val else _look("N", val)
    elif lab in ("生产日期", "此日期前最佳", "此日期或之前食用") and re.fullmatch(r"[\s\d年月日./\-–~至（）()：:]*", val):
        out = _look("N", val, ask=False) or _date(val)
    else:
        out = _look("N", val)
    if out is None or _CJK.search(out) and lab not in NOTE_KEEP:
        return None
    return f"{name}: {out}"


def _act6(src, zh):
    zh = (zh or "").strip()
    if not zh:
        return ""
    if zh in ACT6:
        return ACT6[zh]
    if src == "JP":
        m = re.fullmatch(r"(.*)（([^（）]+)）", zh, re.S)
        if m and m.group(1) in JP_ACT:
            insp = [JP_INSP.get(x.strip()) for x in re.split(r"[、\n]", m.group(2)) if x.strip()]
            if all(insp):
                return f"{JP_ACT[m.group(1)]} ({', '.join(insp)})"
        if zh in JP_ACT:
            return JP_ACT[zh]
    out = _look("A", zh)
    return out if out and not _CJK.search(out) else ""


def record6(zh_short):
    """English record for a translated source; None while its product or detail has no English yet."""
    s = zh_short
    src = s["src"]
    _CTX.clear()
    _CTX.update(src=src, product=s.get("p") or "")
    p, x = _look("P", s.get("p")), _look("D", s.get("x"))
    if not p or x is None:
        return None
    e = dict(s)
    e["p"], e["x"] = p, x
    e["p0"] = s.get("p0") or "" if src in ("KR", "JP") else ""
    e["lim"] = _look("L", s.get("lim")) or ""
    ind = (s.get("ind") or "").strip()
    e["ind"] = KR_IND.get(ind) or _look("T", ind) or ""
    e["act"] = _act6(src, s.get("act"))
    parts = [_note_part(x, src) for x in (s.get("o") or "").split("；") if x.strip()]
    e["o"] = "; ".join(x for x in parts if x)
    e["q"] = re.sub(r"\s*公斤", " kg", s.get("q") or "")
    e["mt"] = True
    e["im"] = [("/" + i) if i.startswith("img/") else i for i in s.get("im") or []]
    return e
