"""One-off: for every SAMR national quality spot-check notice, the date we use now and the dates on the page."""
import json, re
from pipeline import cn_more as m

out = []
for url, html, docs in m.downloads():
    if not m.program(url):
        continue
    text = m._text(html)
    title = m._title(html)
    cur = m._date(html, text)
    meta = re.search(r'<meta name="PubDate" content="([\d-]+)', html)
    first = re.search(r'<meta name="firstpublishedtime" content="([\d-]+)', html)
    body = re.search(r"发布时间[:：]\s*(\d{4}-\d{2}-\d{2})", text) or re.search(r"发布时间[:：]\s*(\d{4}-\d{2}-\d{2})", html)
    pubd = re.search(r"发布日期[:：]\s*(\d{4})年(\d{1,2})月(\d{1,2})日", text)
    signed = [f"{y}-{int(a):02d}-{int(b):02d}" for y, a, b in re.findall(r"(20\d{2})年(\d{1,2})月(\d{1,2})日", text)]
    used = cur
    if cur:
        s2 = [x for x in signed if x <= cur]
        if s2:
            used = s2[-1]
    out.append({"prog": m.program(url), "url": url, "title": title, "used": used, "meta": meta and meta.group(1), "first": first and first.group(1),
                "body": body and body.group(1), "pubd": pubd and "%s-%02d-%02d" % (pubd.group(1), int(pubd.group(2)), int(pubd.group(3))),
                "signed": signed[-4:], "tail": text[-160:]})
json.dump(out, open("out/dates.json", "w"), ensure_ascii=False, indent=0)
print(len(out), "notices")

from pipeline import cn_samr as s
food = []
for it in s.notices():
    url, title, text = it[0], it[1], it[2]
    h = s.header(text)
    body = re.search(r"发布时间[:：]\s*(\d{4}-\d{2}-\d{2})", text)
    food.append({"prog": "samr_food", "url": url, "title": title, "used": h.get("date"), "body": body and body.group(1)})
json.dump(food, open("out/dates_food.json", "w"), ensure_ascii=False, indent=0)
print(len(food), "food notices")
