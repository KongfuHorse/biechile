-- 疑似同一企业: the daily run looks for firm names that are probably the same firm and lists them in the
-- admin page; the admin merges (writes firm_alias) or marks "not the same". Nothing is merged automatically.
create extension if not exists fuzzystrmatch with schema extensions;

create table if not exists firm_dupe (
  a_key      text not null,
  b_key      text not null,
  reason     text not null,          -- name / address / code
  detail     text,
  status     text not null default 'pending' check (status in ('pending', 'merged', 'rejected')),
  decided_by text,
  decided_at timestamptz,
  created_at timestamptz not null default now(),
  primary key (a_key, b_key),
  check (a_key < b_key)
);
alter table firm_dupe enable row level security;
grant all on firm_dupe to service_role;

-- the distinctive part of a firm name: generic words removed, and the first word (usually the place) dropped
create or replace function _firm_core(p text) returns text language sql immutable as $$
  with w as (
    select array(select x from unnest(regexp_split_to_array(btrim(upper(regexp_replace(coalesce(p, ''), '[^A-Za-z0-9]+', ' ', 'g'))), ' ')) with ordinality u(x, i)
      where x <> '' and x <> all (array['CO','COMPANY','LTD','LIMITED','LT','CORP','CORPORATION','INC','GROUP','THE','AND','OF',
        'TECHNOLOGY','TECH','SCIENCE','INDUSTRIAL','INDUSTRY','INDUSTRIES','TRADING','TRADE','IMPORT','EXPORT','FOOD','FOODS','FOODSTUFF','FOODSTUFFS',
        'BIOTECHNOLOGY','BIOTECH','BIOLOGICAL','MEDICAL','PRODUCTS','PRODUCT','AGRICULTURAL','AGRICULTURE','DEVELOPMENT','MANUFACTURING','MANUFACTURER',
        'FACTORY','INTERNATIONAL','ELECTRONIC','ELECTRONICS','PHARMACEUTICAL','PHARMACEUTICALS','HEALTH','EQUIPMENT','INSTRUMENT','PLASTIC','PLASTICS','CHINA'])
      order by i) ws)
  select array_to_string(case when cardinality(ws) >= 2 then ws[2:] else ws end, '') from w
$$;

-- run by the daily job after the firm list is rebuilt; returns how many new pairs were added
create or replace function find_firm_dupes() returns integer
language plpgsql security definer set search_path = public, extensions as $$
declare v_new integer;
begin
  drop table if exists _m; drop table if exists _c;
  create temp table _m on commit drop as
    select firm_key k, firm_en, city, split_part(coalesce(fei, ''), '、', 1) fei1, length(firm_key) l,
           left(firm_key, 10) p, right(firm_key, 10) s, _firm_core(firm_en) core
    from firm_all_mv where length(firm_key) >= 12 and firm_key not like 'UNKNOWN%';
  analyze _m;
  create temp table _c (a text, b text, reason text, detail text) on commit drop;

  -- 1. names one or two letters apart, same city (or city unknown), digits identical, distinctive part nearly identical
  insert into _c
    select distinct on (a.k, b.k) a.k, b.k, 'name', '名字只差 ' || levenshtein(a.k, b.k) || ' 个字母'
    from _m a join _m b on a.k < b.k and abs(a.l - b.l) <= 2 and (a.p = b.p or a.s = b.s)
    where levenshtein(a.k, b.k) <= 2
      and regexp_replace(a.k, '\D', '', 'g') = regexp_replace(b.k, '\D', '', 'g')
      and (a.city is null or b.city is null or upper(a.city) = upper(b.city))
      and length(a.core) >= 3 and length(b.core) >= 3
      and levenshtein(a.core, b.core) <= greatest(1, least(length(a.core), length(b.core)) / 8);

  -- 2. the same FDA profile address under different names (addresses shared by 3+ firms, like markets, are skipped)
  insert into _c
    with ad as (select _m.k, fa.address_en, regexp_replace(upper(fa.address_en), '[^A-Z0-9]', '', 'g') na
                from _m join firm_address fa on fa.fei = _m.fei1 where _m.fei1 <> ''),
         one as (select na from ad where length(na) >= 15 group by na having count(*) = 2)
    select a.k, b.k, 'address', 'FDA 档案地址相同：' || a.address_en
    from ad a join ad b on a.k < b.k and a.na = b.na join one o on o.na = a.na;

  -- 3. the same verified credit code
  insert into _c
    select a.firm_key, b.firm_key, 'code', '统一社会信用代码相同：' || a.credit_code
    from firm_zh a join firm_zh b on a.firm_key < b.firm_key and a.credit_code = b.credit_code
    where coalesce(a.credit_code, '') <> '';

  insert into firm_dupe (a_key, b_key, reason, detail)
    select distinct on (a, b) a, b, reason, detail from _c
    where not exists (select 1 from firm_alias fa where fa.alias_key in (_c.a, _c.b))
    order by a, b, case reason when 'code' then 1 when 'name' then 2 else 3 end
  on conflict (a_key, b_key) do nothing;
  get diagnostics v_new = row_count;
  return v_new;
end $$;
revoke all on function find_firm_dupes() from public, anon, authenticated;
grant execute on function find_firm_dupes() to service_role;

-- admin: pending pairs with what is known about both sides
create or replace function admin_dupes(p_token text)
returns jsonb language plpgsql security definer set search_path = public as $$
begin
  perform _admin_check_admin(p_token);
  return (select coalesce(jsonb_agg(x order by x.prio, x.created_at), '[]') from (
    select d.a_key, d.b_key, d.reason, d.detail, d.created_at,
           case d.reason when 'code' then 1 when 'name' then 2 else 3 end prio,
           (select to_jsonb(s) from (select m.firm_key, m.firm_en, m.n, m.city, m.fei, m.last_date, m.last_product, m.sources,
                   z.zh_name, z.credit_code, fa.address_en
              from firm_all_mv m left join firm_zh z on z.firm_key = m.firm_key
              left join firm_address fa on fa.fei = split_part(m.fei, '、', 1) where m.firm_key = d.a_key) s) a,
           (select to_jsonb(s) from (select m.firm_key, m.firm_en, m.n, m.city, m.fei, m.last_date, m.last_product, m.sources,
                   z.zh_name, z.credit_code, fa.address_en
              from firm_all_mv m left join firm_zh z on z.firm_key = m.firm_key
              left join firm_address fa on fa.fei = split_part(m.fei, '、', 1) where m.firm_key = d.b_key) s) b
    from firm_dupe d where d.status = 'pending') x where x.a is not null and x.b is not null);
end $$;

-- admin: p_keep = 'a' or 'b' merges the other side into it; 'no' = not the same firm
create or replace function admin_dupe_decide(p_token text, p_a text, p_b text, p_keep text)
returns void language plpgsql security definer set search_path = public as $$
declare v_user text; v_keep text; v_drop text; v_name text;
begin
  v_user := _admin_check_admin(p_token);
  if not exists (select 1 from firm_dupe where a_key = p_a and b_key = p_b and status = 'pending') then
    raise exception '这一对已经处理过了，请刷新';
  end if;
  if p_keep = 'no' then
    update firm_dupe set status = 'rejected', decided_by = v_user, decided_at = now() where a_key = p_a and b_key = p_b;
    return;
  end if;
  if p_keep not in ('a', 'b') then raise exception '参数不对'; end if;
  v_keep := case p_keep when 'a' then p_a else p_b end;
  v_drop := case p_keep when 'a' then p_b else p_a end;
  select firm_en into v_name from firm_all_mv where firm_key = v_drop;
  insert into firm_alias (alias_key, firm_key, alias_name, note, created_by)
    values (v_drop, v_keep, v_name, (select detail from firm_dupe where a_key = p_a and b_key = p_b), v_user)
    on conflict (alias_key) do update set firm_key = excluded.firm_key, note = excluded.note, created_by = excluded.created_by, created_at = now();
  update firm_alias set firm_key = v_keep where firm_key = v_drop;              -- names already merged into the dropped one follow
  -- a verified Chinese name moves over when the kept side has none yet
  if exists (select 1 from firm_zh where firm_key = v_drop) and not exists (select 1 from firm_zh where firm_key = v_keep) then
    update firm_zh set firm_key = v_keep where firm_key = v_drop;
  end if;
  update firm_dupe set status = 'merged', decided_by = v_user, decided_at = now() where a_key = p_a and b_key = p_b;
  delete from firm_dupe where status = 'pending' and (a_key = v_drop or b_key = v_drop);   -- found again next run if still relevant
  -- no refresh of firm_all_mv here: it takes ~2.5 s and the admin (anon) statement timeout is 3 s.
  -- The daily run and export-only runs ("刷新网站数据") rebuild it.
end $$;

do $$
declare f text;
begin
  foreach f in array array['admin_dupes(text)', 'admin_dupe_decide(text, text, text, text)'] loop
    execute format('revoke all on function %s from public', f);
    execute format('grant execute on function %s to anon, authenticated', f);
  end loop;
end $$;
