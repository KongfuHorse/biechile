// Visitor feedback (报错 / 线索 / 建议) from biechile.com/feedback.html.
// Checks, in order: only POST from the site's own pages, body size, a hidden honeypot field,
// time spent on the page, field lengths and link count, the Cloudflare Turnstile answer (secret
// TURNSTILE_SECRET), then per-visitor and daily limits in the database (feedback_submit).
// The visitor's IP address is never stored: only a salted hash, used for the limits.
// Optional: with RESEND_API_KEY and FEEDBACK_NOTIFY_TO set, each new item is also emailed to the admin.
const ORIGINS = ["https://biechile.com", "https://www.biechile.com"];
const KINDS: Record<string, string> = { error: "报错", tip: "线索", suggest: "建议" };

// control characters and invisible direction/zero-width marks
const hidden = (c: number) =>
  c < 9 || c === 11 || c === 12 || (c > 13 && c < 32) || c === 127 ||
  (c >= 0x200b && c <= 0x200f) || (c >= 0x2028 && c <= 0x202e) || c === 0xfeff;
const clean = (s: unknown, max: number) =>
  Array.from(String(s ?? "")).filter((ch) => !hidden(ch.codePointAt(0)!)).join("").trim().slice(0, max);

async function sha256(text: string) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(buf)).map((b) => b.toString(16).padStart(2, "0")).join("");
}

Deno.serve(async (req) => {
  const origin = req.headers.get("origin") ?? "";
  const cors = {
    "Access-Control-Allow-Origin": ORIGINS.includes(origin) ? origin : ORIGINS[0],
    "Access-Control-Allow-Headers": "content-type, apikey, authorization",
    "Access-Control-Allow-Methods": "POST, OPTIONS",
    "Vary": "Origin",
  };
  const json = (body: unknown, status = 200) =>
    new Response(JSON.stringify(body), { status, headers: { ...cors, "Content-Type": "application/json" } });
  if (req.method === "OPTIONS") return new Response(null, { headers: cors });
  if (req.method !== "POST") return json({ error: "只接受 POST" }, 405);
  if (!ORIGINS.includes(origin)) return json({ error: "请从 biechile.com 的反馈页提交" }, 403);
  if (Number(req.headers.get("content-length") || 0) > 16000) return json({ error: "内容太长" }, 413);

  const raw = await req.text();
  if (raw.length > 16000) return json({ error: "内容太长" }, 413);
  let b: Record<string, unknown>;
  try { b = JSON.parse(raw); } catch { return json({ error: "格式不对" }, 400); }

  // bots fill every field and submit at once; people leave the hidden one empty and take a few seconds
  if (clean(b.website, 200)) return json({ ok: true });
  if (Number(b.t) < 3000) return json({ error: "提交太快了，请稍等几秒再试" }, 400);

  const kind = clean(b.kind, 20);
  if (!KINDS[kind]) return json({ error: "请选择反馈类型" }, 400);
  const message = clean(b.message, 3000);
  if (message.length < 5) return json({ error: "内容至少 5 个字" }, 400);
  if ((message.match(/https?:\/\//gi) || []).length > 5) return json({ error: "链接太多了，请精简一些" }, 400);
  const contact = clean(b.contact, 200);

  // the record a 报错 came from: only known fields, short strings, https links
  let ref: Record<string, string> | null = null;
  if (b.ref && typeof b.ref === "object") {
    ref = {};
    for (const k of ["src", "d", "f", "p", "u"]) {
      const v = clean((b.ref as Record<string, unknown>)[k], 300);
      if (v && (k !== "u" || v.startsWith("https://"))) ref[k] = v;
    }
    if (!Object.keys(ref).length) ref = null;
  }
  const page = clean(b.page, 300);

  const secret = Deno.env.get("TURNSTILE_SECRET");
  if (!secret) return json({ error: "人机验证还没有设置" }, 500);
  if (!b.captcha) return json({ error: "请先完成人机验证" }, 400);
  const ip = (req.headers.get("cf-connecting-ip") || req.headers.get("x-forwarded-for") || "").split(",")[0].trim();
  const form = new FormData();
  form.append("secret", secret);
  form.append("response", String(b.captcha));
  if (ip) form.append("remoteip", ip);
  const ts = await fetch("https://challenges.cloudflare.com/turnstile/v0/siteverify", { method: "POST", body: form })
    .then((r) => r.json()).catch(() => ({ success: false }));
  if (!ts.success || (ts.hostname && !["biechile.com", "www.biechile.com"].includes(ts.hostname))) {
    return json({ error: "人机验证没有通过，请重试" }, 403);
  }

  const pepper = Deno.env.get("FEEDBACK_PEPPER") || secret;
  const ipHash = await sha256(pepper + "|" + (ip || "unknown"));
  const url = Deno.env.get("SUPABASE_URL")!;
  const key = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
  const r = await fetch(`${url}/rest/v1/rpc/feedback_submit`, {
    method: "POST",
    headers: { apikey: key, Authorization: `Bearer ${key}`, "Content-Type": "application/json" },
    body: JSON.stringify({ p_kind: kind, p_message: message, p_contact: contact, p_ref: ref, p_page: page, p_ip_hash: ipHash }),
  });
  const out = await r.json().catch(() => null);
  if (!r.ok || !out) return json({ error: "提交失败，请稍后再试" }, 500);
  if (out.error) return json({ error: out.error }, 429);

  // optional email to the admin; a failure here does not affect the visitor
  const resendKey = Deno.env.get("RESEND_API_KEY"), to = Deno.env.get("FEEDBACK_NOTIFY_TO");
  if (resendKey && to) {
    const lines = [`类型：${KINDS[kind]}`, `内容：\n${message}`, contact ? `联系方式：${contact}` : "联系方式：（未留）"];
    if (ref) lines.push(`相关记录：${[ref.src, ref.d, ref.f, ref.p].filter(Boolean).join(" · ")}${ref.u ? "\n" + ref.u : ""}`);
    lines.push("", "在后台“反馈”页处理：https://biechile.com/admin");
    await fetch("https://api.resend.com/emails", {
      method: "POST",
      headers: { Authorization: `Bearer ${resendKey}`, "Content-Type": "application/json" },
      body: JSON.stringify({ from: "biechile 反馈 <feedback@biechile.com>", to: [to], subject: `【别吃了】新${KINDS[kind]} #${out.id}`, text: lines.join("\n") }),
    }).catch(() => null);
  }
  return json({ ok: true });
});
