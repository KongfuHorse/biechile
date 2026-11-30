-- 反馈: error reports, tips and suggestions from site visitors. Written only by the edge function
-- "feedback" (Turnstile check, size limits, honeypot), read only by the admin page. No public access.
create table if not exists feedback (
  id          bigint generated always as identity primary key,
  created_at  timestamptz not null default now(),
  kind        text not null check (kind in ('error', 'tip', 'suggest')),
  message     text not null check (length(message) between 5 and 3000),
  contact     text check (length(contact) <= 200),
  ref         jsonb,                       -- the record a 报错 came from (source, date, firm, product, link)
  page        text,
  ip_hash     text,                        -- salted hash, only for rate limits; the address itself is not kept
  status      text not null default 'new' check (status in ('new', 'done', 'spam')),
  handled_by  text,
  handled_at  timestamptz
);
create index if not exists feedback_ip_time on feedback (ip_hash, created_at);
create index if not exists feedback_status_time on feedback (status, created_at desc);
alter table feedback enable row level security;      -- no policies: nobody reads or writes it directly
grant all on feedback to service_role;

-- called by the edge function only (service role); limits per visitor and overall
create or replace function feedback_submit(p_kind text, p_message text, p_contact text, p_ref jsonb, p_page text, p_ip_hash text)
returns jsonb language plpgsql security definer set search_path = public as $$
declare v_id bigint;
begin
  if (select count(*) from feedback where ip_hash = p_ip_hash and created_at > now() - interval '1 hour') >= 5 then
    return jsonb_build_object('error', '提交太频繁了，请一小时后再试');
  end if;
  if (select count(*) from feedback where ip_hash = p_ip_hash and created_at > now() - interval '1 day') >= 20 then
    return jsonb_build_object('error', '今天提交的次数已经到上限，请明天再试');
  end if;
  if (select count(*) from feedback where created_at > now() - interval '1 day') >= 300 then
    return jsonb_build_object('error', '今天收到的反馈太多，暂停接收，请明天再试');
  end if;
  insert into feedback (kind, message, contact, ref, page, ip_hash)
  values (p_kind, p_message, nullif(p_contact, ''), p_ref, p_page, p_ip_hash) returning id into v_id;
  delete from feedback where status = 'spam' and created_at < now() - interval '90 days';
  return jsonb_build_object('id', v_id);
end $$;
revoke all on function feedback_submit(text, text, text, jsonb, text, text) from public, anon, authenticated;
grant execute on function feedback_submit(text, text, text, jsonb, text, text) to service_role;

-- admin page (admin role only)
create or replace function admin_feedback(p_token text, p_status text default 'new', p_offset integer default 0, p_limit integer default 20)
returns jsonb language plpgsql security definer set search_path = public as $$
begin
  perform _admin_check_admin(p_token);
  return jsonb_build_object(
    'total', (select count(*) from feedback where p_status = 'all' or status = p_status),
    'new', (select count(*) from feedback where status = 'new'),
    'items', coalesce((select jsonb_agg(x order by x.created_at desc) from (
       select id, created_at, kind, message, contact, ref, page, status, handled_by, handled_at
       from feedback where p_status = 'all' or status = p_status
       order by created_at desc offset greatest(0, p_offset) limit greatest(1, least(p_limit, 100))) x), '[]'));
end $$;

create or replace function admin_feedback_set(p_token text, p_id bigint, p_status text)
returns void language plpgsql security definer set search_path = public as $$
declare v_user text;
begin
  v_user := _admin_check_admin(p_token);
  if p_status not in ('new', 'done', 'spam') then raise exception '参数不对'; end if;
  update feedback set status = p_status, handled_by = case when p_status = 'new' then null else v_user end,
    handled_at = case when p_status = 'new' then null else now() end where id = p_id;
end $$;

do $$
declare f text;
begin
  foreach f in array array['admin_feedback(text, text, integer, integer)', 'admin_feedback_set(text, bigint, text)'] loop
    execute format('revoke all on function %s from public', f);
    execute format('grant execute on function %s to anon, authenticated', f);
  end loop;
end $$;
