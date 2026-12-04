"""Daily job.
  python -m pipeline.run                     # daily update: new TW notices + FDA last 30 days, then export
  python -m pipeline.run --since 2023-01-01  # backfill from a date
  python -m pipeline.run --export-only       # only rebuild the website JSON files
  python -m pipeline.run --fetch-only        # fetch and store, no export (Claude Duet translates, then an export runs)
  python -m pipeline.run --skip tw us        # skip sources: tw us jp eu kr sg sfa cpsc au uk ca img
"""
import argparse
import os
import sys
import traceback

import requests
from datetime import date, timedelta
from urllib.parse import quote

from . import au, cn_daily, cpsc, db, eu, export, fda_address, firms, hk, holds, images, jp, kr, mt, normalize, oecd, sfa, sg, sources, uk, ca

SITE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "site")


def translate_new_terms():
    """Ask Claude for terms missing from the reference tables, save them, and add them to normalize.MT."""
    examples = {
        "fda_product": normalize._fda_product_zh,
        "fda_industry": normalize.IND_ZH,
        "fda_code": {normalize.CODE_TEXT[c]: zh for c, (zh, _) in normalize.FDA_CODE.items() if c in normalize.CODE_TEXT},
    }
    total = 0
    for kind, terms in normalize.untranslated.items():
        terms = sorted(t for t in terms if t)
        if not terms:
            continue
        if kind == "fda_code":  # translate the statement text, store under the code
            by_text = {f"{c}: {normalize.CODE_TEXT.get(c, c)}": c for c in terms}
            got = mt.translate(kind, list(by_text), examples[kind])
            mapping = {by_text[t]: zh for t, zh in got.items()}
        else:
            mapping = mt.translate(kind, terms, examples[kind])
        mt.save(kind, mapping)
        normalize.MT[kind].update(mapping)
        total += len(mapping)
    for v in normalize.untranslated.values():
        v.clear()
    return total


def queue_new_terms():
    """Without the API: FDA terms missing from the reference tables go to the queue for Claude Duet."""
    examples = {
        "fda_product": normalize._fda_product_zh,
        "fda_industry": normalize.IND_ZH,
        "fda_code": {normalize.CODE_TEXT[c]: zh for c, (zh, _) in normalize.FDA_CODE.items() if c in normalize.CODE_TEXT},
    }
    n = 0
    for kind, terms in normalize.untranslated.items():
        rows = []
        for t in sorted(x for x in terms if x):
            text = f"{t}: {normalize.CODE_TEXT.get(t, t)}" if kind == "fda_code" else t
            rows.append((t, {"term": text, "style": mt.STYLE[kind], "examples": mt._examples(kind, examples[kind])}))
        n += mt.queue("term", kind, rows)
    return n


# How to rebuild a stored record from its raw data once Claude Duet has translated its text:
# source -> (product text, problem text, normalize(raw, translations)). Same functions as the daily fetch uses.
def _apply_rules():
    return {
        "JP": (lambda r: r["product"], lambda r: r.get("violation"), jp.normalize),
        "EU": (lambda r: eu.product_text(r) or eu.subject(r), eu.subject, eu.normalize),
        "KR": (kr.product_text, lambda r: r["violation"], kr.normalize),
        "CPSC": (cpsc.product_text, cpsc.detail_text, cpsc.normalize),
        "AU": (lambda r: r.get("product", ""), au.detail_text, au.normalize),
        "SG": (sg.product_text, sg.detail_text, sg.normalize),
        "UK": (uk.product_text, uk.detail_text, lambda r, tr: uk.normalize(r, tr, r.get("_biz"))),
        "CA": (ca.product_text, ca.detail_text, lambda r, tr: ca.normalize(r, tr, uk.problems_text)),
        "AUC": (oecd.product_text, oecd.detail_text, lambda r, tr: oecd.normalize("AUC", r, tr, uk.problems_text)),
        "KRC": (oecd.product_text, oecd.detail_text, lambda r, tr: oecd.normalize("KRC", r, tr, uk.problems_text)),
    }


def apply_translations():
    """Put the answers Claude Duet gave (translation_queue rows with answered_at) into the stored records,
    then delete those queue rows. Returns the number of records changed."""
    if not db.using_supabase():
        return 0
    rows = db.fetch_table("translation_queue", "id,task,src,key,payload", "&answered_at=not.is.null&order=id")
    if not rows:
        return 0
    cache = mt.load_cache()
    for kind, m in cache.items():
        normalize.MT.setdefault(kind, {}).update(m)
    rules, done, changed, sfa_answered = _apply_rules(), [], 0, False
    fields = ("product", "detail", "problems", "machine_translated")
    for q in rows:
        try:
            if q["task"] == "item" and q["src"] in rules:
                pf, df, norm = rules[q["src"]]
                match = (q["payload"] or {}).get("match") or ""
                if match:  # every record with this product text: the answer may be for its product or only its problem text
                    recs = db.fetch_table("records", "id,raw," + ",".join(fields),
                                          f"&src=eq.{q['src']}&product_orig=eq.{quote(match, safe='')}")
                    for x in recs:
                        n = norm(x["raw"], mt.lookup(q["src"], pf(x["raw"]) or "", df(x["raw"]) or "", cache))
                        new = {f: n[f] for f in fields}
                        if n["machine_translated"] and any(new[f] != x.get(f) for f in fields):
                            db.update(x["id"], new)
                            changed += 1
            elif q["task"] == "term":
                col = {"fda_product": "product", "fda_industry": "ind"}.get(q["src"])
                cond = f"&{col}=eq.{quote(q['key'], safe='')}" if col else f"&detail=like.*{quote(q['key'] + ' [' + q['key'] + ']', safe='')}*"
                for x in db.fetch_table("records", "id,raw", "&src=eq.US" + cond):
                    n = normalize.normalize_fda(x["raw"])
                    db.update(x["id"], {f: n[f] for f in ("product", "detail", "ind", "problems", "machine_translated")})
                    changed += 1
            elif q["task"] == "sfa":
                sfa_answered = True
            done.append(q["id"])
        except Exception:
            db.log_run("apply", 0, 0, "error", f"queue row {q['id']}: " + traceback.format_exc())
    if sfa_answered:  # the SFA articles Duet read are now stored; this run turns them into records
        try:
            run_sfa(None, cache)
        except Exception:
            db.log_run("SFA", 0, 0, "error", traceback.format_exc())
            done = [i for i in done if i not in {q["id"] for q in rows if q["task"] == "sfa"}]
    for i in range(0, len(done), 100):
        requests.delete(f"{db.URL}/rest/v1/translation_queue?id=in.({','.join(map(str, done[i:i + 100]))})",
                        headers=db._h(), timeout=60).raise_for_status()
    for v in normalize.untranslated.values():
        v.clear()
    db.log_run("apply", len(done), changed, "ok", "answers from Claude Duet applied (queue rows / records changed)")
    return changed


def open_queue():
    try:
        return len(db.fetch_table("translation_queue", "id", "&answered_at=is.null"))
    except Exception:
        return -1


# Japan, EU and Korea: fetch, translate new text with Claude, store
INTL = {
    "jp": {"days": 60, "fetch": lambda since: jp.fetch(since), "norm": jp.normalize,
           "product": lambda r: r["product"], "detail": lambda r: r.get("violation")},
    "eu": {"days": 30, "fetch": lambda since: eu.fetch(since), "norm": eu.normalize,
           "product": lambda r: eu.product_text(r) or eu.subject(r), "detail": eu.subject},
    "kr": {"days": None, "fetch": lambda since: kr.fetch(), "norm": kr.normalize,
           "product": kr.product_text, "detail": lambda r: r["violation"]},
    "cpsc": {"days": 60, "fetch": lambda since: cpsc.fetch(since), "norm": cpsc.normalize,
             "product": cpsc.product_text, "detail": cpsc.detail_text},
    "au": {"days": 180, "fetch": lambda since: au.fetch(since), "norm": au.normalize,
           "product": lambda r: r.get("product", ""), "detail": au.detail_text},
}


def run_eu(since_arg, cache):
    cfg = INTL["eu"]
    since = since_arg or (date.today() - timedelta(days=cfg["days"])).isoformat()
    # in a backfill, skip what is stored; in the daily run, refresh recent ones (follow-ups add measures)
    have = {i[3:] for i in db.ids("EU")} if since_arg else set()
    fetched = stored = 0
    for _, raw in eu.fetch_month_batches(since, skip_refs=have):
        tr = mt.prepare("EU", raw, cfg["product"], cfg["detail"], cache)
        recs = [eu.normalize(r, tr(r)) for r in raw]
        fetched += len(raw)
        stored += db.upsert(recs) if recs else 0
    db.log_run("EU", fetched, stored, "ok", f"since={since} skipped_existing={len(have)}")


def run_sg(since_arg, cache):
    """EU Safety Gate. Weekly reports are grouped so translation runs in bigger parallel rounds.
    Daily run looks at the last 3 weeks."""
    since = since_arg or (date.today() - timedelta(days=21)).isoformat()
    have = db.ids("SG") if since_arg else set()
    fetched = stored = 0
    pending, refs = [], []

    def flush():
        nonlocal fetched, stored, pending, refs
        if not pending:
            return
        tr = mt.prepare("SG", pending, sg.product_text, sg.detail_text, cache)
        recs = list({x["id"]: x for x in (sg.normalize(r, tr(r)) for r in pending)}.values())
        fetched += len(pending)
        stored += db.upsert(recs)
        print(f"  SG {refs[0]}..{refs[-1]}: {len(recs)} records", flush=True)
        pending, refs = [], []

    for ref, raw in sg.fetch_reports(since):
        pending += [r for r in raw if sg.rec_id(r) not in have]
        refs.append(ref)
        if len(pending) >= 300:
            flush()
    flush()
    db.log_run("SG", fetched, stored, "ok", f"since={since} skipped_existing={len(have)}")


def run_sfa(since_arg, cache):
    """Singapore Food Agency recalls. Daily run looks at the last 45 days.
    If SFA later says a recall was wrong or lifted, the earlier record is marked, not deleted."""
    since = since_arg or (date.today() - timedelta(days=45)).isoformat()
    stored = db.fetch_table("records", "id,product,product_orig,ntype,note", "&src=eq.SFA&order=pub_date")
    by_key = {sfa.key({"name_en": r["product_orig"], "name_zh": r["product"]}): r for r in stored}
    recs, marked = {}, 0
    for a, prods in sfa.fetch(since, known=by_key.keys()):
        for i, p in prods:
            k = sfa.key(p)
            rec = sfa.normalize(a, i, p)
            if p.get("withdrawn"):
                why = "新加坡食品局已撤销召回：" + (p.get("withdrawn_zh") or "原检测结果不成立")
                base = lambda note: "；".join(x for x in (note or "").split("；") if x and not x.startswith("新加坡食品局已撤销召回"))
                old = by_key.get(k)
                if old and old["id"] != rec["id"]:
                    old["ntype"] = "召回已撤销"
                    old["note"] = why + f"（{a['lastPublished'][:10]} 更新）；" + base(old.get("note"))
                    if old["id"] in recs:
                        recs[old["id"]].update(ntype=old["ntype"], note=old["note"])
                    else:
                        db.update(old["id"], {"ntype": old["ntype"], "note": old["note"]})
                    marked += 1
                    continue
                rec["ntype"] = "召回已撤销"
                rec["note"] = why + "；" + base(rec["note"])
            recs[rec["id"]] = rec
            by_key[k] = rec
    n = db.upsert(list(recs.values())) if recs else 0
    print(f"  SFA: {n} records, {marked} earlier recalls marked as withdrawn", flush=True)
    db.log_run("SFA", len(recs), n, "ok", f"since={since} withdrawn_marked={marked}")


def run_uk(since_arg, cache):
    """UK OPSS product safety reports and recalls, origin China/Hong Kong. Daily run looks at the last
    30 days; records already stored are not fetched again. Business names from the OPSS enforcement
    lists fill in the firm, also for records stored earlier when a new list comes out."""
    since = since_arg or (date.today() - timedelta(days=30)).isoformat()
    have = db.ids("UK")
    biz = uk.enforcement_map()
    raw = uk.fetch(since, skip=have)
    stored = 0
    for i in range(0, len(raw), 300):
        part = raw[i:i + 300]
        tr = mt.prepare("UK", part, uk.product_text, uk.detail_text, cache)
        recs = list({x["id"]: x for x in (uk.normalize(r, tr(r), biz.get(r["psd"])) for r in part)}.values())
        stored += db.upsert(recs)
        print(f"  UK: {stored} records stored", flush=True)
    # enforcement lists published after a record was stored
    changed = 0
    for x in db.fetch_table("records", "id,psd:raw->>psd,b:raw->_biz", "&src=eq.UK&order=id"):
        new = biz.get(x.get("psd") or "") or []
        if new and new != (x.get("b") or []):
            full = db.fetch_table("records", "id,raw", f"&id=eq.{x['id']}")[0]
            n = uk.normalize(full["raw"], {}, new)
            db.update(x["id"], {"firm": n["firm"], "importer": n["importer"], "note": n["note"],
                                "raw": {**full["raw"], "_biz": new}})
            changed += 1
    # backfill runs also re-check the problem types of stored records (after a change to uk.PROB_RULES)
    fixed = 0
    if since_arg:
        for x in db.fetch_table("records", "id,problems,raw", "&src=eq.UK&order=id"):
            p = uk.problems(x["raw"])
            if p != x["problems"]:
                db.update(x["id"], {"problems": p})
                fixed += 1
    db.log_run("UK", len(raw), stored, "ok", f"since={since} skipped_existing={len(have)} firms_from_enforcement_lists={changed} problem_types_fixed={fixed}")


def run_ca(since_arg, cache):
    """Health Canada consumer product recalls made in China/Hong Kong. The daily run opens the pages of
    recalls updated in the last 60 days that we don't have; a backfill (--since) opens every consumer
    recall page updated since that date (not before 2008), four at a time."""
    since = since_arg or (date.today() - timedelta(days=60)).isoformat()
    since = max(since, ca.FIRST_YEAR)
    have = db.ids("CA")
    rows = [r for r in ca.listing(since[:4]) if r["Last updated"] >= since and f"CA-{r['NID']}" not in have]
    raw = []
    if rows:
        from concurrent.futures import ThreadPoolExecutor
        parts = [rows[i::4] for i in range(4)]
        with ThreadPoolExecutor(4) as ex:
            for got in ex.map(lambda p: ca.fetch(p, pause=0.2), parts):
                raw += got
    stored = 0
    for i in range(0, len(raw), 300):
        part = raw[i:i + 300]
        tr = mt.prepare("CA", part, ca.product_text, ca.detail_text, cache)
        recs = list({x["id"]: x for x in (ca.normalize(r, tr(r), uk.problems_text) for r in part)}.values())
        stored += db.upsert(recs)
        print(f"  CA: {stored} records stored", flush=True)
    # backfill runs also re-check category and problem types of stored records (after a rule change)
    fixed = 0
    if since_arg:
        for x in db.fetch_table("records", "id,grp,problems,raw", "&src=eq.CA&order=id"):
            n = ca.normalize(x["raw"], {}, uk.problems_text)
            if n["grp"] != x["grp"] or n["problems"] != x["problems"]:
                db.update(x["id"], {"grp": n["grp"], "problems": n["problems"]})
                fixed += 1
    db.log_run("CA", len(raw), stored, "ok", f"since={since} pages_opened={len(rows)} skipped_existing={len(have)} regrouped={fixed}")


def run_oecd(since_arg, cache):
    """Australia (ACCC) and Korea (KATS) consumer product recalls of products made in China, from the OECD
    GlobalRecalls portal. The daily run lists the last 30 days; a backfill (--since) lists everything since
    that date. Either way at most oecd.MAX_DETAILS records are opened per run (OECD's limit is 1,000), so a
    long backfill finishes over several runs. Backfills do not use the translation API: their text is
    translated in tables and imported (see tmp-import), and shows in English until then."""
    since = since_arg or (date.today() - timedelta(days=30)).isoformat()
    left = oecd.MAX_DETAILS
    for src in oecd.COUNTRIES:
        have = db.ids(src)
        todo = [x for x in oecd.listing(src, since) if oecd.record_id(src, x["id"]) not in have][:left]
        left -= len(todo)
        raw = []
        for x in todo:
            try:
                rec = oecd.detail(x["uri"])
                if rec.get("id") and rec.get("date"):
                    raw.append(rec)
            except Exception as e:
                print(f"  {src} {x.get('id')}: {type(e).__name__}: {e}"[:200], flush=True)
        stored = 0
        for i in range(0, len(raw), 200):
            part = raw[i:i + 200]
            if since_arg:
                kp, kd = cache.get(f"{src.lower()}_product", {}), cache.get(f"{src.lower()}_detail", {})
                tr = lambda r: {"product": kp.get(oecd.product_text(r)), "detail": kd.get(oecd.detail_text(r))}
            else:
                tr = mt.prepare(src, part, oecd.product_text, oecd.detail_text, cache)
            recs = list({x["id"]: x for x in (oecd.normalize(src, r, tr(r), uk.problems_text) for r in part)}.values())
            stored += db.upsert(recs)
            print(f"  {src}: {stored} records stored", flush=True)
        db.log_run(src, len(raw), stored, "ok", f"since={since} listed_new={len(todo)} have={len(have)}")


def run_intl(key, since_arg, cache):
    if key == "oecd":
        return run_oecd(since_arg, cache)
    if key == "uk":
        return run_uk(since_arg, cache)
    if key == "ca":
        return run_ca(since_arg, cache)
    if key == "sfa":
        return run_sfa(since_arg, cache)
    if key == "eu":
        return run_eu(since_arg, cache)
    if key == "sg":
        return run_sg(since_arg, cache)
    cfg = INTL[key]
    since = since_arg or (date.today() - timedelta(days=cfg["days"] or 0)).isoformat()
    raw = cfg["fetch"](since)
    tr = mt.prepare(key.upper(), raw, cfg["product"], cfg["detail"], cache)
    recs = [cfg["norm"](r, tr(r)) for r in raw]
    recs = list({r["id"]: r for r in recs}.values())
    if since_arg:
        recs = [r for r in recs if r["pub_date"] >= since_arg]
    n = db.upsert(recs)
    print(f"  {key.upper()}: {len(recs)} records stored", flush=True)
    untranslated = sum(1 for r in recs if not r["machine_translated"])
    db.log_run(key.upper(), len(raw), n, "ok", f"since={since} untranslated={untranslated}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", help="backfill start date YYYY-MM-DD")
    ap.add_argument("--export-only", action="store_true")
    ap.add_argument("--fetch-only", action="store_true", help="fetch and store, no export")
    ap.add_argument("--skip", nargs="*", default=[], help="sources to skip: tw us jp eu kr sg sfa cpsc au uk ca oecd hk cn holds img firms")
    a = ap.parse_args()
    print("storage:", "Supabase" if db.using_supabase() else "local file")
    failed = False

    if not a.export_only:
        # Taiwan
        if "tw" not in a.skip:
            try:
                since = a.since or (date.today() - timedelta(days=60)).isoformat()
                stop = 0 if a.since else db.max_tw_id()
                start = None
                if a.since:  # going further back: start below the oldest notice already stored
                    oid, odate = db.oldest_tw()
                    if odate and a.since < odate:
                        start = oid
                raw = sources.fetch_tw(since, stop_id=stop, start_id=start)
                n = db.upsert([normalize.normalize_tw(r) for r in raw])
                db.log_run("TW", len(raw), n, "ok", f"since={since} stop_id={stop}")
            except Exception:
                failed = True
                db.log_run("TW", 0, 0, "error", traceback.format_exc())
        # US FDA
        if "us" not in a.skip:
            try:
                since = a.since or (date.today() - timedelta(days=30)).isoformat()
                raw = sources.fetch_fda(since)
                for kind, m in mt.load_cache().items():
                    normalize.MT.setdefault(kind, {}).update(m)
                recs = [normalize.normalize_fda(r) for r in raw]
                note = f"since={since}"
                if any(normalize.untranslated.values()) and mt.available():
                    done = translate_new_terms()
                    note += f" machine_translated={done}"
                    recs = [normalize.normalize_fda(r) for r in raw]
                elif any(normalize.untranslated.values()):
                    note += f" queued_for_duet={queue_new_terms()}"
                n = db.upsert(recs)
                try:
                    note += f" addresses={fda_address.save(raw)}"
                except Exception as e:  # addresses only help the admin page; never fail the run for them
                    note += f" addresses_failed={str(e)[:80]}"
                db.log_run("US", len(raw), n, "ok", note)
            except Exception:
                failed = True
                db.log_run("US", 0, 0, "error", traceback.format_exc())

        # Japan, EU, Korea
        cache = None
        for key in ("jp", "eu", "kr", "sg", "sfa", "cpsc", "au", "uk", "ca", "oecd"):
            if key in a.skip:
                continue
            try:
                if cache is None:
                    cache = mt.load_cache()
                run_intl(key, a.since, cache)
            except sfa.Blocked as e:
                # not a failure of the daily job: this server cannot reach SFA, another machine fetches it
                print(f"  SFA skipped: {e}", flush=True)
                db.log_run("SFA", 0, 0, "blocked", str(e))
            except au.Blocked as e:
                print(f"  AU skipped: {e}", flush=True)
                db.log_run("AU", 0, 0, "blocked", str(e))
            except Exception:
                failed = True
                db.log_run(key.upper(), 0, 0, "error", traceback.format_exc())

        # Hong Kong CFS food alerts and unsatisfactory samples (mainland-origin products only)
        if "hk" not in a.skip:
            try:
                year = int(a.since[:4]) if a.since else (date.today() - timedelta(days=40)).year
                recs = hk.fetch(year, known=db.ids("HK"))
                n = db.upsert(recs) if recs else 0
                db.log_run("HK", len(recs), n, "ok", f"since_year={year} via_db={hk.VIA_DB[0]}")
            except Exception:
                failed = True
                db.log_run("HK", 0, 0, "error", traceback.format_exc())

        # mainland notices downloaded by the NAS in China (SAMR, Shenzhen)
        if "cn" not in a.skip:
            try:
                n, asked = cn_daily.run()
                db.log_run("CN", n, n, "ok", f"new notices asked from the NAS: {asked}")
            except Exception:
                db.log_run("CN", 0, 0, "error", traceback.format_exc())  # the NAS being away must not fail the run

        # import hold lists: FDA import alert red list (daily) and Australian holding orders (file refreshed by hand)
        if "holds" not in a.skip:
            try:
                holds.run()
                db.log_run("HOLDS", 0, 0, "ok", "")
            except Exception:
                db.log_run("HOLDS", 0, 0, "error", traceback.format_exc())  # a list page failing must not fail the run

        # product photos for EU RASFF records (admin approves them before they show)
        if "img" not in a.skip:
            try:
                p, n = images.run()
                db.log_run("IMG", p, n, "ok", "pages opened / candidate images")
            except Exception:
                db.log_run("IMG", 0, 0, "error", traceback.format_exc())
            # UK records: official photos taken from the attached PDF (shown without review, like Safety Gate)
            try:
                p, n = images.run_uk()
                db.log_run("IMG_UK", p, n, "ok", "PDFs opened / photos stored")
            except Exception:
                db.log_run("IMG_UK", 0, 0, "error", traceback.format_exc())
            # Canada records: photos from the recall page
            try:
                p, n = images.run_ca()
                db.log_run("IMG_CA", p, n, "ok", "records checked / photos stored")
            except Exception:
                db.log_run("IMG_CA", 0, 0, "error", traceback.format_exc())
            # Australia and Korea records from the OECD portal: photos the portal keeps
            try:
                p, n = images.run_oecd()
                db.log_run("IMG_OECD", p, n, "ok", "records checked / photos stored")
            except Exception:
                db.log_run("IMG_OECD", 0, 0, "error", traceback.format_exc())

        # AI Chinese names for firms: paused (Nov 2026, not accurate enough). Names already made stay in firm_ai.
        # firms.generate_candidates2() is kept for a later decision.

        # the admin firm list reads a precomputed copy of firm_all; rebuild it after the records changed
        try:
            r = requests.post(f"{db.URL}/rest/v1/rpc/refresh_firm_all", headers=db._h(), json={}, timeout=120)
            r.raise_for_status()
        except Exception:
            db.log_run("firm_list", 0, 0, "error", traceback.format_exc())
        # 疑似同一企业: new pairs of probably-identical firm names go to the admin page for a decision
        try:
            r = requests.post(f"{db.URL}/rest/v1/rpc/find_firm_dupes", headers=db._h(), json={}, timeout=180)
            r.raise_for_status()
            db.log_run("DUPES", 0, int(r.json() or 0), "ok", "new suspected duplicate firm pairs")
        except Exception:
            db.log_run("DUPES", 0, 0, "error", traceback.format_exc())

        new_terms = {k: sorted(v) for k, v in normalize.untranslated.items() if v}
        if new_terms:
            db.log_run("terms", 0, 0, "review", f"untranslated: {new_terms}")
        # answers Claude Duet gave since the last run (if any), then tell Duet the fetch is done
        try:
            apply_translations()
        except Exception:
            db.log_run("apply", 0, 0, "error", traceback.format_exc())
        db.log_run("FETCH", 0, 0, "error" if failed else "ok", f"open queue for Claude Duet: {open_queue()}")
        if a.fetch_only:
            sys.exit(1 if failed else 0)
    elif db.using_supabase():
        # export-only runs ("刷新网站数据" in admin, pushes) also rebuild the admin firm list,
        # so firms merged on the 疑似同一企业 page disappear from it without waiting for the daily run
        try:
            r = requests.post(f"{db.URL}/rest/v1/rpc/refresh_firm_all", headers=db._h(), json={}, timeout=120)
            r.raise_for_status()
        except Exception:
            print("firm list refresh skipped:", traceback.format_exc().splitlines()[-1])
        # translations Claude Duet finished after the morning fetch
        try:
            print("records changed by Claude Duet's translations:", apply_translations())
        except Exception:
            db.log_run("apply", 0, 0, "error", traceback.format_exc())

    export.run(SITE)
    db.log_run("EXPORT", 0, 0, "ok", f"open queue for Claude Duet: {open_queue()}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
