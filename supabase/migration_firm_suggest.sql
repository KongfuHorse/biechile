-- AI 识别的企业中文名候选（百度搜索 + 企查查核实），等管理员在后台"AI中文名审核"页确认。
-- 通过后照常写进 firm_zh（admin_save_firm6），这里只记录候选和审核结果。
create table if not exists firm_suggest (
  firm_key     text primary key,
  firm_en      text not null,          -- 通报或扣留名单里的英文原名
  zh_name      text,                   -- 候选中文全称
  credit_code  text,                   -- 统一社会信用代码（香港公司为空或 BRN）
  zh_address   text,                   -- 企查查登记的注册地址
  reg_en       text,                   -- 企查查登记的英文名，用来和 FDA 英文名比对
  hk           boolean not null default false,
  brand        text,
  note         text,                   -- 预填到"后台备注"
  method       text,                   -- 怎么找到的，如"百度摘要 + 企查查"
  evidence     text,                   -- 比对说明，给审核时参考
  confidence   text check (confidence in ('高', '中', '低')),
  status       text not null default 'pending' check (status in ('pending', 'accepted', 'rejected')),
  created_at   timestamptz not null default now(),
  decided_by   text,
  decided_at   timestamptz
);
alter table firm_suggest enable row level security;   -- 只能通过下面的函数读写
grant all on firm_suggest to service_role;
alter table firm_suggest add column if not exists dissolved boolean not null default false;   -- 工商登记已注销，审核表单里预先勾上

create or replace function _admin_only(p_token text) returns text
language plpgsql security definer set search_path = public as $$
declare v_user text;
begin
  v_user := _admin_check(p_token);
  if (select role from admin_users where username = v_user) <> 'admin' then raise exception '只有管理员能用这个功能'; end if;
  return v_user;
end $$;

-- 候选列表，带上通报次数、来源、FDA 地址、扣留名单信息，方便核对
create or replace function admin_suggest_list(p_token text, p_status text default 'pending')
returns jsonb language plpgsql security definer set search_path = public as $$
begin
  perform _admin_only(p_token);
  return coalesce((
    select jsonb_agg(to_jsonb(x) order by x.confidence_rank, x.created_at, x.firm_key) from (
      select s.*,
             case s.confidence when '高' then 1 when '中' then 2 else 3 end as confidence_rank,
             m.n, m.last_date, m.last_product, m.sources, m.city, m.fei, m.profile_url,
             coalesce(fa.address_en, h.address) as fda_address,
             h.refs as hold_refs, h.listed as hold_listed,
             z.zh_name as current_zh, z.verified_by as current_by
      from firm_suggest s
      left join firm_all_mv m on m.firm_key = s.firm_key
      left join firm_address fa on fa.fei = m.fei
      left join lateral (
        select string_agg(distinct src || ' ' || ref, '、') as refs, max(listed_on) as listed, max(address) as address
        from holds where firm_key = s.firm_key and removed_on is null
      ) h on true
      left join firm_zh z on z.firm_key = s.firm_key
      where s.status = coalesce(p_status, 'pending') or p_status = 'all'
    ) x), '[]'::jsonb);
end $$;

-- 通过或驳回。通过时前端先用 admin_save_firm6 保存中文名，再调这里记一笔
create or replace function admin_suggest_decide(p_token text, p_key text, p_status text)
returns void language plpgsql security definer set search_path = public as $$
declare v_user text;
begin
  v_user := _admin_only(p_token);
  if p_status not in ('accepted', 'rejected', 'pending') then raise exception '状态不对'; end if;
  update firm_suggest set status = p_status, decided_by = case when p_status = 'pending' then null else v_user end,
         decided_at = case when p_status = 'pending' then null else now() end
  where firm_key = p_key;
end $$;

revoke all on function _admin_only(text) from public, anon, authenticated;
revoke all on function admin_suggest_list(text, text) from public;
revoke all on function admin_suggest_decide(text, text, text) from public;
grant execute on function admin_suggest_list(text, text) to anon, authenticated;
grant execute on function admin_suggest_decide(text, text, text) to anon, authenticated;
