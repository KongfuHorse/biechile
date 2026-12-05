"""Build the English homepage site/en/index.html from the Chinese site/index.html.

The Chinese page is the only source of layout and logic. This file swaps its Chinese text for English,
points it at the English data (site/data/en/) and hides what has no English data yet (import hold lists,
error reports, sources without official English text). When the Chinese page gains new text, add a pair
below: the build prints every line that still has Chinese in it."""
import json
import os
import re

from . import en

URL = "https://biechile.com"

H1 = ('<h1><span class="h-en">Biechile</span><span class="h-sub">China Product Recalls &amp; Refusals</span></h1>')

LEDE = ("Notices from regulators around the world about Chinese products refused at the border, recalled, failed in "
        "official tests or reported as unsafe, updated daily. Where a regulator publishes in English, product names and "
        "details are its own English text; other records are translated by AI. The regulator's original notice is always the authority.")

METHOD = """<section class="method">
      <h2>About the data</h2>
      <ul>
        <li>For sources that publish in English, product names and details are the regulators' own English text. Records from Korea (MFDS), Japan, Taiwan, Hong Kong, mainland China (SAMR) and Shenzhen are translated by AI from the Chinese text on our <a href="/">Chinese page</a> and are marked "AI translated". Firm names stay as published. The original notice is always the authority.</li>
        <li><b>Taiwan</b> records are all results of border sampling inspections. "Food contact materials" means tableware, baking paper, chopping boards and other containers and utensils.</li>
        <li><b>Japan</b> records are the Ministry of Health, Labour and Welfare's monthly lists of imported food violations: goods that failed testing at a quarantine station.</li>
        <li><b>Korea (food)</b>: the Ministry of Food and Drug Safety (MFDS) only shows about the last six months of import failures, so we have saved them every day since May 2026. Older Korean records (October 2020 to May 2026) come from the monthly Chinese compilations of MFDS notices by the Guangdong WTO/SPS information platform, and the link goes to that platform's monthly summary. These are second-hand and some months were not published, so there are gaps.</li>
        <li><b>Mainland China</b> records are the State Administration for Market Regulation's (SAMR) notices of food that failed official sampling inspections (since 2019), one row per failed lot, with the named manufacturer, the place where the sample was taken, the result and the standard. The manufacturer is "named", meaning the firm on the label. Where the named firm objected and the provincial regulator accepted the objection, the firm is not listed and the outcome is noted. Problem types are assigned automatically from the test item. Failed products from SAMR's national product quality spot checks (since 2020, non-food) are also included.</li>
        <li><b>Shenzhen</b> records are the Shenzhen Administration for Market Regulation's notices of food sampling inspections and product quality spot checks, failed lots only. The product quality notices only say "failed" without the test item, so the items shown are the ones the notice text lists for that kind of product.</li>
        <li><b>Hong Kong</b> records are the Centre for Food Safety's food alerts and unsatisfactory sample results, only where the origin is stated as the mainland. Samples with no stated origin (mostly vegetables, fruit and cooked food from markets and restaurants) are not included.</li>
        <li><b>US FDA import refusals</b> are recorded per line of an entry; one shipment can have several lines. "Shipments" counts unique entry numbers. Refusal reasons are FDA charge codes with a short English statement; the code in brackets is FDA's own.</li>
        <li id="mel-note"><b>Melamine and Chinese dairy.</b> After the 2008 melamine incident, FDA put Chinese dairy products, dairy ingredients and foods containing dairy under a countrywide import alert (99-30). Such shipments can be detained without examination, and unless the importer provides a third-party lab report showing no melamine, they are refused under "melamine", "poisonous" or "unfit for food". So many FDA refusals that mention melamine were never tested. Even "FDA sampled shipment ✓" is recorded per entry: when one entry carries products from several firms and any one of them was sampled, every line shows ✓, and the public data does not say which product was tested, for what, or with what result.</li>
        <li>An FDA refusal is not always based on a lab test. Many are made on the basis of an import alert, labelling or registration, and FDA's wording is "appears to". The "Testing" column has two lines: "FDA sampled shipment" means FDA sampled this entry (recorded per entry, not per product); "Importer's lab" means the importer submitted results from its own lab.</li>
        <li><b>EU RASFF</b> covers border rejections found at import checks, and alerts and information notifications issued after market checks. The notice type is shown under the source. The EU does not publish firm or brand names.</li>
        <li><b>EU Safety Gate</b> is the EU alert system for dangerous non-food products such as toys, electrical appliances, cosmetics and childcare products. Records include brand, model, barcode, online marketplace and photos; photos are shown directly from the EU's official site.</li>
        <li>Some EU RASFF notifications link to public warning pages of national authorities or retailers. Product photos from those pages are shown only after a manual check, with their source named.</li>
        <li><b>Singapore</b> does not publish import refusals. These records are Singapore Food Agency recalls of Chinese food already on sale. Recalls that SFA later withdrew are marked "Recall withdrawn" with the reason. SFA publishes recalls as PDFs, so the details of these few records are translated by AI.</li>
        <li><b>US CPSC</b> records are consumer product recalls where the product was made in China (toys, furniture, appliances and more), with official photos, manufacturer, retailers and number sold.</li>
        <li><b>UK</b> records are product safety reports and recalls from the Office for Product Safety and Standards (OPSS) since 2021, only where the origin is stated as China or Hong Kong. They include brand, model, barcode, marketplace item numbers, risk level and photos taken from the PDF reports. Where OPSS's half-yearly enforcement lists name a firm (mostly Chinese online sellers), the firm is added to the record.</li>
        <li><b>Canada</b> records are Health Canada consumer product recalls since 2008 where the page states the product was made in China or Hong Kong. The firm column shows the manufacturer when the page lists one; Canadian importers and distributors are listed separately. Some recalls are joint US CPSC and Health Canada recalls, so the same product can appear under both sources.</li>
        <li><b>Australia ACCC and Korea KATS</b> consumer product recalls come from the OECD's global recalls portal, <a href="https://globalrecalls.oecd.org" target="_blank" rel="noopener">OECD GlobalRecalls</a>, used with the OECD's permission. The original publishers are the Australian Competition and Consumer Commission (since 2012) and Korea's Agency for Technology and Standards (since 2017); only recalls the portal marks as made in China are included, and Korean records use the English the portal provides. About half of Australian recalls give no country of manufacture, so there are more Chinese-made recalls than shown here. The firm column shows the recalling firm (usually a local importer or retailer); the portal does not name manufacturers.</li>
        <li><b>Australia (food)</b> records are the Department of Agriculture's monthly failing food reports (from data.gov.au): food that failed border inspection and was destroyed or re-exported.</li>
        <li>A higher count does not mean a higher failure rate. China exports a very large volume of goods; failure rates need to be read against the total number of shipments.</li>
        <li>FDA only publishes firms' English names. A Chinese name is shown only after we have checked it against company registration records; firms found to be deregistered are marked.</li>
        <li>Left colour bar: red is a health or safety hazard (residues, contaminants, microbes, choking, electric shock, fire); orange is additives, materials, hygiene and injury; grey is labelling and paperwork.</li>
      </ul>
    </section>"""

# exact Chinese text -> English; applied in order, after the block replacements in build()
PAIRS = [
    ("/* logo: 别吃了！ in Noto Sans SC Black as outlines, so it needs no web font */", "/* logo */"),
    ('aria-label="数据来源"', 'aria-label="Data sources"'),
    ('aria-label="汇总"', 'aria-label="Summary"'),
    ('<span class="lbl">通报记录</span>', '<span class="lbl">Records</span>'),
    ('<span class="lbl">货物批次</span>', '<span class="lbl">Shipments</span>'),
    ('id="t-ship-sub">美国按报关单去重，其他每条算一批</span>', 'id="t-ship-sub">US by entry number, others one per record</span>'),
    ('<span class="lbl">涉及企业</span>', '<span class="lbl">Firms</span>'),
    ('<span class="sub">生产商或出口商</span>', '<span class="sub">manufacturers or exporters</span>'),
    ('<span class="lbl">有实验室检测</span>', '<span class="lbl">Lab tested</span>'),
    ("<h2>按月份</h2>", "<h2>By month</h2>"),
    ("<h2>问题类型</h2>", "<h2>Problem types</h2>"),
    ('<p class="note">一条记录可能有多个问题。点击类型可以筛选。</p>', '<p class="note">A record can have several problems. Click a type to filter.</p>'),
    ('aria-label="通报记录"', 'aria-label="Records"'),
    ('aria-label="列表方式"', 'aria-label="List"'),
    ('aria-pressed="true">全部通报</button>', 'aria-pressed="true">All records</button>'),
    ('aria-pressed="false">企业上榜次数</button>', 'aria-pressed="false">Firms by count</button>'),
    ('aria-pressed="false">品牌上榜次数</button>', 'aria-pressed="false">Brands by count</button>'),
    ('aria-label="筛选"', 'aria-label="Filters"'),
    ('aria-label="产品范围"', 'aria-label="Products"'),
    ('aria-pressed="true">食品相关</button>', 'aria-pressed="true">Food related</button>'),
    ('aria-pressed="false">非食品</button>', 'aria-pressed="false">Non-food</button>'),
    ('data-scope="all" aria-pressed="false">全部</button>', 'data-scope="all" aria-pressed="false">All</button>'),
    ('for="f-period">时间', 'for="f-period">Period'),
    ('<select id="f-period"><option value="all">全部</option></select>', '<select id="f-period"><option value="all">All</option></select>'),
    ('for="f-src">来源', 'for="f-src">Source'),
    ('for="f-grp">类别', 'for="f-grp">Category'),
    ('for="f-prob">问题', 'for="f-prob">Problem'),
    ('for="f-q">搜索', 'for="f-q">Search'),
    ('placeholder="产品、企业、原因，多个词用空格隔开"', 'placeholder="Product, firm, reason; separate words with spaces"'),
    ('for="f-hold">国家', 'for="f-hold">Country'),
    ('<select id="f-hold"><option value="">全部</option><option value="US">美国 FDA</option><option value="AU">澳大利亚</option><option value="JP">日本</option><option value="KR">韩国</option></select>',
     '<select id="f-hold"><option value="">All</option></select>'),
    ('<input type="checkbox" id="f-lab"> 只看有实验室检测', '<input type="checkbox" id="f-lab"> Lab tested only'),
    ('id="reset">清除筛选</button>', 'id="reset">Clear filters</button>'),
    ("<th>日期</th><th>来源</th><th>产品</th><th>问题和检出情况</th><th>企业</th><th>检测</th><th>原文</th>",
     "<th>Date</th><th>Source</th><th>Product</th><th>Problem and findings</th><th>Firm</th><th>Testing</th><th>Notice</th>"),
    ('class="empty">正在加载数据…</td>', 'class="empty">Loading data…</td>'),
    ("<th>排名</th><th>企业</th><th>中文名</th><th>上榜次数</th><th>通报来源</th><th>最近一次</th><th>主要问题</th>",
     "<th>Rank</th><th>Firm</th><th>Chinese name</th><th>Records</th><th>Sources</th><th>Latest</th><th>Main problems</th>"),
    ("<th>国家</th><th>企业</th><th>中文名</th><th>产品</th><th>扣留原因</th><th>列入日期</th><th>原文</th>",
     "<th>Country</th><th>Firm</th><th>Chinese name</th><th>Products</th><th>Reason</th><th>Listed</th><th>Notice</th>"),
    ('class="empty">正在加载名单…</td>', 'class="empty">Loading…</td>'),
    ("<th>排名</th><th>品牌</th><th>上榜次数</th><th>通报来源</th><th>最近一次</th><th>产品类别</th><th>主要问题</th>",
     "<th>Rank</th><th>Brand</th><th>Records</th><th>Sources</th><th>Latest</th><th>Categories</th><th>Main problems</th>"),
    ('id="prev">上一页</button>', 'id="prev">Previous</button>'),
    ('id="next">下一页</button>', 'id="next">Next</button>'),
    ('aria-label="产品图片"', 'aria-label="Product photo"'),
    ('alt="产品图片"', 'alt="Product photo"'),
    ('id="lb-prev">上一张</button><button type="button" id="lb-next">下一张</button><a id="lb-src" target="_blank" rel="noopener">看原文</a><button type="button" id="lb-close">关闭</button>',
     'id="lb-prev">Previous</button><button type="button" id="lb-next">Next</button><a id="lb-src" target="_blank" rel="noopener">Notice</a><button type="button" id="lb-close">Close</button>'),
    # script
    ('var SOON = ["泰国 FDA", "越南"];', "var SOON = [];"),
    ('var HOLD_TAG = { US: "FDA 自动扣留中", AU: "澳大利亚扣留令中", JP: "日本检查命令中", KR: "韩国暂停进口中" };',
     'var HOLD_TAG = { US: "On FDA red list", AU: "Australian holding order", JP: "Japan inspection order", KR: "Korea import suspension" };'),
    ('var HOLD_NAME = { US: "美国 FDA ", AU: "澳大利亚 ", JP: "日本 ", KR: "韩国 " };', 'var HOLD_NAME = { US: "US FDA ", AU: "Australia ", JP: "Japan ", KR: "Korea " };'),
    ('var HOLD_LINK = { US: "进口警报 ", AU: "扣留令 ", JP: "厚生劳动省名单", KR: "食药处名单" };', 'var HOLD_LINK = { US: "Import alert ", AU: "Holding order ", JP: "MHLW list", KR: "MFDS list" };'),
    ('return n.toLocaleString("zh-CN");', 'return n.toLocaleString("en-US");'),
    ("""el.innerHTML = '<option value="">全部</option>'""", """el.innerHTML = '<option value="">All</option>'"""),
    ('(onlyCN ? "每个抽检样品算一批" : "每条通报算一批")', '(onlyCN ? "one per sample" : "one per record")'),
    (': !others ? "按报关单号去重" : "美国按报关单去重，其他每条算一批";', ': !others ? "unique entry numbers" : "US by entry number, others one per record";'),
    ('$("t-lab-sub").textContent = fmt(lab) + " 条有化验记录";', '$("t-lab-sub").textContent = fmt(lab) + " records with a lab test";'),
    ('aria-label="按月份的通报数量"', 'aria-label="Records by month"'),
    ('var lab = many ? d.k.slice(2, 4) + "/" + mo : mo + "月";',
     'var lab = many ? d.k.slice(2, 4) + "/" + mo : ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][mo - 1];'),
    ('$("month-note").textContent = "显示期间 " + range.from + " 至 " + range.to + "。当月数据还在更新。";',
     '$("month-note").textContent = "Showing " + range.from + " to " + range.to + ". The current month is still being updated.";'),
    ("""'<p class="small">没有符合条件的记录。</p>'""", """'<p class="small">No matching records.</p>'"""),
    ("""'" aria-label="查看产品图片 ' + (i + 1) + '">'""", """'" aria-label="Product photo ' + (i + 1) + '">'"""),
    ("""+ " · 图片来源：" + (r.src === "SG" ? "欧盟 Safety Gate" : r.src === "CPSC" ? "美国 CPSC" : r.src === "UK" ? "英国 OPSS" : r.src === "CA" ? "加拿大卫生部" : r.src === "AUC" ? "OECD GlobalRecalls（澳大利亚 ACCC）" : r.src === "KRC" ? "OECD GlobalRecalls（韩国 KATS）" : (r.ims || "官方警示页面"));""",
     """+ " · Photo: " + (r.src === "SG" ? "EU Safety Gate" : r.src === "CPSC" ? "US CPSC" : r.src === "UK" ? "UK OPSS" : r.src === "CA" ? "Health Canada" : r.src === "AUC" ? "OECD GlobalRecalls (Australia ACCC)" : r.src === "KRC" ? "OECD GlobalRecalls (Korea KATS)" : (r.ims || "official warning page"));"""),
    ('$("count").textContent = "共 " + fmt(firms.length) + " 家企业，按上榜次数从多到少";', '$("count").textContent = fmt(firms.length) + " firms, most records first";'),
    ("""'<tr><td colspan="7" class="empty">当前筛选条件下没有带企业名的记录。</td></tr>'""", """'<tr><td colspan="7" class="empty">No records with a firm name match the filters.</td></tr>'"""),
    ("""var zh = g.zh && g.zh !== g.name ? esc(g.zh) : g.zh ? "（原名即中文）" : g.fh ? "" : '<span class="todo">待核实</span>';""",
     """var zh = g.zh && g.zh !== g.name ? esc(g.zh) : g.zh ? "(name is in Chinese)" : g.fh ? "" : '<span class="todo">not verified</span>';"""),
    ("""if (g.fh) zh += '<span class="gone">香港</span>';""", """if (g.fh) zh += '<span class="gone">Hong Kong</span>';"""),
    ("""if (g.fd) zh += '<span class="gone">已注销</span>';""", """if (g.fd) zh += '<span class="gone">deregistered</span>';"""),
    ('data-k="排名"', 'data-k="Rank"'),
    ('data-k="企业"', 'data-k="Firm"'),
    ("""'<span class="pill np" title="按名称识别的货代或物流公司">非生产企业</span>'""", """'<span class="pill np" title="Freight forwarder or logistics firm, judged by name">not a manufacturer</span>'"""),
    ('data-k="中文名"', 'data-k="Chinese name"'),
    ('data-k="上榜次数"', 'data-k="Records"'),
    ('data-k="通报来源"', 'data-k="Sources"'),
    ('data-k="最近一次"', 'data-k="Latest"'),
    ('data-k="主要问题"', 'data-k="Main problems"'),
    ('data-k="品牌"', 'data-k="Brand"'),
    ('data-k="产品类别"', 'data-k="Categories"'),
    ('$("count").textContent = "共 " + fmt(brands.length) + " 个品牌，按上榜次数从多到少";', '$("count").textContent = fmt(brands.length) + " brands, most records first";'),
    ("""'<tr><td colspan="7" class="empty">当前筛选条件下没有带品牌的记录。品牌主要来自欧盟 Safety Gate，可以切到“非食品”或“全部”看看。</td></tr>'""",
     """'<tr><td colspan="7" class="empty">No records with a brand match the filters. Brands come mainly from EU Safety Gate; try "Non-food" or "All".</td></tr>'"""),
    ('.join("、") + "</td>', '.join(", ") + "</td>'),
    ("""'<div class="small brand">品牌：' + esc(b)""", """'<div class="small brand">Brand: ' + esc(b)"""),
    ("""// 前端提醒 from the admin page""", """// site note from the admin page"""),
    ('function holdDate(h) { return h.dm === 2 ? "2009 年以前" :', 'function holdDate(h) { return h.dm === 2 ? "before 2009" :'),
    ('$("count").textContent = "当前在名单上 " + fmt(list.length) + " 家（" + HOLD_SRC.filter(function (s) { return per[s]; }).map(function (s) { return HOLD_NAME[s] + fmt(per[s]); }).join("，") + "），按列入日期从新到旧";',
     '$("count").textContent = fmt(list.length) + " firms on the lists";'),
    ("""'<tr><td colspan="7" class="empty">没有符合条件的企业。</td></tr>'""", """'<tr><td colspan="7" class="empty">No matching firms.</td></tr>'"""),
    ("""var prods = h.p.length ? h.p.map(esc).join("、") + (h.pn ? " 等 " + h.pn + " 类" : "") : '<span class="todo">未公布</span>';""",
     """var prods = h.p.length ? h.p.map(esc).join(", ") + (h.pn ? " and " + h.pn + " more" : "") : '<span class="todo">not published</span>';"""),
    ('data-k="国家"', 'data-k="Country"'),
    ("""(h.fz ? esc(h.fz) : '<span class="todo">待核实</span>')""", """(h.fz ? esc(h.fz) : '<span class="todo">not verified</span>')"""),
    ('data-k="产品"', 'data-k="Products"'),
    ('h.g.map(esc).join("、")', 'h.g.map(function (x) { return esc(T(x)); }).join(", ")'),
    ('data-k="扣留原因"', 'data-k="Reason"'),
    ('data-k="列入日期"', 'data-k="Listed"'),
    ('data-k="原文"', 'data-k="Notice"'),
    ("""$("hold-rows").innerHTML = '<tr><td colspan="7" class="empty">名单加载失败。请刷新页面再试。</td></tr>';""",
     """$("hold-rows").innerHTML = '<tr><td colspan="7" class="empty">Could not load the lists. Please reload the page.</td></tr>';"""),
    ("""'">FDA 整票化验 ' + (r.la[0] ? "✓" : "✗")""", """'">FDA sampled shipment ' + (r.la[0] ? "✓" : "✗")"""),
    ("""'">进口商送检 ' + (r.la[1] ? "✓" : "✗")""", """'">Importer\\'s lab ' + (r.la[1] ? "✓" : "✗")"""),
    ("""return r.lab ? '<span class="lab-yes">有化验</span>' : '<span class="lab-no">未化验</span>';""",
     """return r.lab ? '<span class="lab-yes">Lab tested</span>' : '<span class="lab-no">Not tested</span>';"""),
    ("""$("count").textContent = fuzzy ? "没有完全符合“" + st.q.trim() + "”的记录，下面是 " + fmt(view.length) + " 条相近结果，按相近程度排序"
      : "共 " + fmt(view.length) + " 条，按日期从新到旧";""",
     """$("count").textContent = fuzzy ? "No exact match for \\u201c" + st.q.trim() + "\\u201d; " + fmt(view.length) + " similar records, closest first"
      : fmt(view.length) + " records, newest first";"""),
    ("""'<tr><td colspan="7" class="empty">没有符合条件的记录。可以试试清除筛选。</td></tr>'""", """'<tr><td colspan="7" class="empty">No matching records. Try clearing the filters.</td></tr>'"""),
    ("""'<div class="small">限量：' + esc(r.lim)""", """'<div class="small">Limit: ' + esc(r.lim)"""),
    ("""'<div class="small">数量：' + esc(r.q)""", """'<div class="small">Quantity: ' + esc(r.q)"""),
    ("""'<div class="small">处理：' + esc(r.act)""", """'<div class="small">Action: ' + esc(r.act)"""),
    ("""det += '<div class="small mel">关于三聚氰胺：FDA 对中国乳制品及含乳食品实行全国性进口警报，进口商拿不出第三方检测证明，就可以按“三聚氰胺”理由拒收，不一定经过化验。“FDA 整票化验”按整票货记录，不代表这一产品检出三聚氰胺。<a href="#mel-note">详细说明</a></div>';""",
     """det += '<div class="small mel">About melamine: Chinese dairy and dairy-containing foods are under a countrywide FDA import alert; without a third-party lab report from the importer, a shipment can be refused for "melamine" without being tested. "FDA sampled shipment" is recorded per entry and does not mean melamine was found in this product. <a href="#mel-note">More</a></div>';"""),
    ("""(r.f ? '<span class="small">品牌：</span>' + esc(r.f) : '<span class="small">品牌未公开</span>')""",
     """(r.f ? '<span class="small">Brand: </span>' + esc(r.f) : '<span class="small">brand not published</span>')"""),
    ("""r.src === "EU" ? '<span class="small">欧盟不公开企业名</span>'""", """r.src === "EU" ? '<span class="small">the EU does not publish firm names</span>'"""),
    ("""(r.src === "CA" ? "未列出生产商" : r.src === "UK" ? "企业未公开" : "未公布生产商")""", """(r.src === "CA" ? "manufacturer not listed" : r.src === "UK" ? "firm not published" : "manufacturer not published")"""),
    ("""'<div class="small">' + esc(r.fz || "")""", """'<div class="small">' + (r.fz ? "Chinese name: " + esc(r.fz) : "")"""),
    ("""(r.fh ? '<span class="gone">香港</span>' : "")""", """(r.fh ? '<span class="gone">Hong Kong</span>' : "")"""),
    ("""(r.fd ? '<span class="gone">已注销</span>' : "")""", """(r.fd ? '<span class="gone">deregistered</span>' : "")"""),
    ("""(r.src === "UK" ? "英国销售商：" : r.src === "CA" ? "进口/经销商：" : r.src === "AUC" || r.src === "KRC" ? "召回企业：" : "进口商：")""", """(r.src === "UK" ? "UK seller: " : r.src === "CA" ? "Importer/distributor: " : r.src === "AUC" || r.src === "KRC" ? "Recalling firm: " : "Importer: ")"""),
    ("""'<div class="small oecd">数据来源：OECD GlobalRecalls</div>'""", """'<div class="small oecd">Data: OECD GlobalRecalls</div>'"""),
    ("""var link = /gdtbt\\.org\\.cn/.test(r.u || "") ? "广东平台月报" : LINK[r.src] || "原文";""", """var link = /gdtbt\\.org\\.cn/.test(r.u || "") ? "Guangdong monthly report" : LINK[r.src] || "Notice";"""),
    ('data-k="日期"', 'data-k="Date"'),
    ('data-k="来源"', 'data-k="Source"'),
    ("""'<div><span class="pill nt" title="通报列了多个原产国">多国原产（含中国）</span></div>'""", """'<div><span class="pill nt" title="The notification lists several countries of origin">several origins incl. China</span></div>'"""),
    ("""'<span class="pill mt" title="机器翻译，待人工核对">机翻</span>'""", """'<span class="pill mt" title="Translated by AI, not yet checked">AI translated</span>'"""),
    ('data-k="检测"', 'data-k="Testing"'),
    # data sources box and the monthly chart, grouped by country
    ('var shown = CTRY.concat([{ k: "other", n: "其他", s: [] }])', 'var shown = CTRY.concat([{ k: "other", n: "Other", s: [] }])'),
    ('if (rest.length) groups.push({ k: "other", n: "其他", s: rest });', 'if (rest.length) groups.push({ k: "other", n: "Other", s: rest });'),
    ('<span class="src-lbl">数据来源</span>', '<span class="src-lbl">Data sources</span>'),
    ('" 个国家和地区，" + keys.length + " 个官方机构</span>"', '" countries and regions, " + keys.length + " official sources</span>"'),
    ("""'<span class="src-more"><span class="open">全部 ' + keys.length + ' 个</span><span class="close">收起</span></span>""",
     """'<span class="src-more"><span class="open">All ' + keys.length + '</span><span class="close">Hide</span></span>"""),
    ("""'<div class="src-row soon"><span class="src-c">准备接入</span>""", """'<div class="src-row soon"><span class="src-c">Coming soon</span>"""),
    ('"（" + parts.map(function (x) { return SRC_FULL[x] + " " + d.by[k][x]; }).join("，") + "）"',
     '" (" + parts.map(function (x) { return SRC_FULL[x] + " " + d.by[k][x]; }).join(", ") + ")"'),
    ("""$("foot").textContent = "数据更新：" + meta.built + "。本站只汇集官方公开信息，不代表对任何企业或产品的评价。";""",
     """$("foot").textContent = "Data updated " + meta.built + ". This site only collects official public notices and does not make any judgement of any firm or product.";"""),
    ("""function span(i) { return i === 1 ? need[0] : need[i - 1] + "–" + need[0]; }   // years already shown""",
     """function span(i) { return i === 1 ? need[0] : need[i - 1] + "–" + need[0]; }"""),
    ("""note.textContent = "已显示 " + span(i) + " 年的数据，正在加载 " + need[i] + " 年，上面的统计数字会随之更新…";""",
     """note.textContent = "Showing " + span(i) + "; loading " + need[i] + ". The figures above will update…";"""),
    ("""$("rows").innerHTML = '<tr><td colspan="7" class="empty">数据加载失败。请刷新页面再试。</td></tr>'; return;""",
     """$("rows").innerHTML = '<tr><td colspan="7" class="empty">Could not load the data. Please reload the page.</td></tr>'; return;"""),
    ("""note.textContent = need[i] + " 年及更早的数据加载失败，现在只显示 " + span(i) + " 年。请刷新页面再试。";""",
     """note.textContent = "Could not load " + need[i] + " and earlier; only " + span(i) + " is shown. Please reload the page.";"""),
    ("""'<option value="12m">最近 12 个月</option>'""", """'<option value="12m">Last 12 months</option>'"""),
    ("""'">' + y + " 年</option>"; }).join("")""", """'">' + y + "</option>"; }).join("")"""),
    ("""'<option value="all">全部（' + meta.from.slice(0, 4) + " 年起）</option>";""", """'<option value="all">All (since ' + meta.from.slice(0, 4) + ")</option>";"""),
    ("""$("rows").innerHTML = '<tr><td colspan="7" class="empty">数据加载失败。请刷新页面再试。</td></tr>';""",
     """$("rows").innerHTML = '<tr><td colspan="7" class="empty">Could not load the data. Please reload the page.</td></tr>';"""),
    # data from the English folder (absolute: the page lives in /en/); no hold lists and no error reports yet
    ('return fetch("data/" + y + ".json")', 'return fetch("/data/en/" + y + ".json")'),
    ('fetch("data/meta.json")', 'fetch("/data/en/meta.json")'),
    ("if (i === 0 && !holdsAsked) { holdsAsked = true; loadHolds(); }", ""),
]

# whole lines starting with these (after indentation) are replaced
LINES = {
    "var SRC = [": 'var SRC = ' + json.dumps(list(en.SOURCES)) + ';',
    "var SRC_NAME = {": 'var SRC_NAME = { US: "US FDA", EU: "EU RASFF", SG: "EU Safety Gate", SFA: "Singapore", CPSC: "US CPSC", UK: "UK", CA: "Canada", AUC: "Australia ACCC", KRC: "Korea KATS", AU: "Australia", KR: "Korea", JP: "Japan", TW: "Taiwan", HK: "Hong Kong", CN: "Mainland China", SZ: "Shenzhen" };',
    "var SRC_FULL = {": 'var SRC_FULL = { US: "US FDA", EU: "EU RASFF", SG: "EU Safety Gate", SFA: "Singapore Food Agency", CPSC: "US CPSC", UK: "UK OPSS", CA: "Health Canada", AUC: "Australia ACCC", KRC: "Korea KATS", AU: "Australia agriculture", KR: "Korea MFDS", JP: "Japan MHLW", TW: "Taiwan FDA", HK: "Hong Kong Centre for Food Safety", CN: "SAMR", SZ: "Shenzhen AMR" };',
    "var LINK = {": 'var LINK = { US: "FDA firm profile", EU: "RASFF notice", SG: "Safety Gate notice", SFA: "SFA notice", CPSC: "CPSC notice", UK: "OPSS notice", CA: "Recall notice", AUC: "ACCC notice", KRC: "KATS notice", AU: "Report", KR: "MFDS notice", JP: "MHLW list", TW: "TFDA notice", HK: "CFS notice", CN: "SAMR notice", SZ: "Shenzhen notice" };',
    "var L10N = {};": "var L10N = " + json.dumps(en.LABELS, ensure_ascii=False) + ";",
    "var CTRY = [": 'var CTRY = [{ k: "us", n: "US", s: ["US", "CPSC"] }, { k: "eu", n: "EU", s: ["EU", "SG"] }, { k: "uk", n: "UK", s: ["UK"] }, { k: "ca", n: "Canada", s: ["CA"] }, { k: "au", n: "Australia", s: ["AU", "AUC"] }, { k: "jp", n: "Japan", s: ["JP"] }, { k: "kr", n: "Korea", s: ["KR", "KRC"] }, { k: "sg", n: "Singapore", s: ["SFA"] }, { k: "tw", n: "Taiwan", s: ["TW"] }, { k: "hk", n: "Hong Kong", s: ["HK"] }, { k: "cn", n: "Mainland China", s: ["CN", "SZ"] }];',
    "function shortName(": "function shortName(name) { return name; }   // English source names read better in full",
}

SRC_OPTIONS = ('<select id="f-src">'
               '<option value="">All</option><option value="US">US FDA</option><option value="CPSC">US CPSC (consumer products)</option>'
               '<option value="EU">EU RASFF (food)</option><option value="SG">EU Safety Gate (non-food)</option><option value="UK">UK OPSS (non-food)</option>'
               '<option value="CA">Health Canada (consumer products)</option><option value="AU">Australia (food)</option><option value="AUC">Australia ACCC (consumer products)</option>'
               '<option value="JP">Japan MHLW (food)</option><option value="KR">Korea MFDS (food)</option><option value="KRC">Korea KATS (consumer products)</option>'
               '<option value="SFA">Singapore Food Agency</option><option value="TW">Taiwan FDA (food)</option><option value="HK">Hong Kong CFS (food)</option>'
               '<option value="CN">Mainland China SAMR</option><option value="SZ">Shenzhen AMR</option></select>')

HEAD_EXTRA = (f'<link rel="alternate" hreflang="zh-CN" href="{URL}/">\n<link rel="alternate" hreflang="en" href="{URL}/en/">\n'
              '<meta name="description" content="Official notices from regulators in the US, EU, UK, Canada, Australia, Singapore, Japan, Korea, Taiwan, Hong Kong and mainland China '
              'about Chinese products refused at the border, recalled or reported as unsafe. Updated daily.">\n')

HAN = re.compile(r"[㐀-鿿]")
# lines that must keep their Chinese: data codes the logic compares against, search rules, comments
KEEP = ("var L10N = ", "中文</a>", "<path ", "var FOOD = ", "var CRIT = ", "var WARN = ", "var CJK = ", "var SAME = ",
        "function norm(t)", "var ch = w.replace", "// ", "var NON_PRODUCER = ", "var NO_BRAND = ", '"召回已撤销"')


def build(site_dir):
    src = open(os.path.join(site_dir, "index.html"), encoding="utf-8").read()
    s = src.replace('<html lang="zh-CN">', '<html lang="en">', 1)
    s = re.sub(r"<title>.*?</title>", "<title>Biechile: China Product Recalls &amp; Refusals</title>\n" + HEAD_EXTRA.rstrip("\n"), s, count=1)
    s = s.replace("family=Noto+Sans+SC:wght@400;500;700&family=Noto+Serif+SC:wght@700", "family=Noto+Sans:wght@400;500;700&family=Noto+Serif:wght@700", 1)
    s = s.replace('--font-display: "Noto Serif SC", "Songti SC", serif;', '--font-display: "Noto Serif", Georgia, serif;', 1)
    s = s.replace('--font-body: "Noto Sans SC", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;', '--font-body: "Noto Sans", system-ui, sans-serif;', 1)
    s = s.replace("</style>", "h1 .h-en { font-family: var(--font-display); font-size: 34px; font-weight: 700; margin-right: 12px; }\n"
                  ".src-row { grid-template-columns: 9em 1fr; }   /* room for \"Mainland China\" */\n"
                  "@media (max-width: 600px) { .src-row { grid-template-columns: 7.8em 1fr; } }\n</style>", 1)
    s = re.sub(r"<h1>.*?</h1>", lambda m: H1, s, count=1, flags=re.S)
    s = s.replace('<a class="fb-link" href="/en/" hreflang="en" lang="en">English</a>', "", 1)
    s = s.replace('<a class="fb-link" href="/feedback.html">反馈</a>', '<a class="fb-link" href="/" hreflang="zh-CN" lang="zh-CN">中文</a>', 1)
    s = re.sub(r'<p class="lede">.*?</p>', lambda m: f'<p class="lede">{LEDE}</p>', s, count=1, flags=re.S)
    s = re.sub(r'<select id="f-src">.*?</select>', lambda m: SRC_OPTIONS, s, count=1, flags=re.S)
    s = re.sub(r'\s*<button type="button" data-tab="holds"[^>]*>.*?</button>', "", s, count=1)
    s = re.sub(r'<p class="small" id="brand-note".*?</p>', '<p class="small" id="brand-note" style="margin:8px 2px 0" hidden>Counted under the current filters, one per record; brand names are not case sensitive. Only EU Safety Gate and the Singapore Food Agency give brands; records without a brand are not counted. Some "brands" are retailers or marketplaces, listed as in the original.</p>', s, count=1, flags=re.S)
    s = re.sub(r'<p class="small" id="hold-note".*?</p>', '<p class="small" id="hold-note" style="margin:8px 2px 0" hidden></p>', s, count=1, flags=re.S)
    s = re.sub(r'<p class="small" id="firm-note".*?</p>', '<p class="small" id="firm-note" style="margin:8px 2px 0" hidden>Counted under the current filters, one per record. English names are merged regardless of case, punctuation and spellings such as CO./COMPANY. EU RASFF publishes no firm names, and EU Safety Gate and the Singapore Food Agency give brands only, so these three are not counted. Chinese names are checked one by one against company registration records; unchecked ones show "not verified". "Not a manufacturer" marks freight forwarders and logistics firms judged by name: FDA sometimes records the shipper rather than the maker.</p>', s, count=1, flags=re.S)
    s = re.sub(r'<section class="method">.*?</section>', lambda m: METHOD, s, count=1, flags=re.S)
    s = re.sub(r"""'<a class="rep" href="/feedback\.html\?'.*?'">报错</a>""", "'", s, count=1, flags=re.S)
    missing = []
    for a, b in PAIRS:
        if a not in s:
            missing.append(a[:70])
        s = s.replace(a, b)
    out = []
    for line in s.split("\n"):
        key = line.strip()
        for k, v in LINES.items():
            if key.startswith(k):
                line = line[:len(line) - len(line.lstrip())] + v
        out.append(line)
    s = "\n".join(out)
    left = [f"{i + 1}: {l.strip()[:100]}" for i, l in enumerate(s.split("\n"))
            if HAN.search(l) and not any(k in l for k in KEEP)]
    os.makedirs(os.path.join(site_dir, "en"), exist_ok=True)
    with open(os.path.join(site_dir, "en", "index.html"), "w", encoding="utf-8") as f:
        f.write(s)
    print(f"english page: {len(PAIRS) - len(missing)}/{len(PAIRS)} phrases replaced, {len(left)} lines still in Chinese")
    for a in missing:
        print("  phrase not found:", a)
    for l in left:
        print("  still Chinese:", l)
    return left
