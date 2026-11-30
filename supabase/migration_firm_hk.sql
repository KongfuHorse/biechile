-- 香港公司: a verified firm registered in Hong Kong. Its code field holds the Business Registration
-- Number (BRN, the HK unique business identifier) instead of a mainland unified social credit code.
alter table firm_zh add column if not exists hk boolean not null default false;
-- some Hong Kong companies have no Chinese name, so the name may be empty for them
alter table firm_zh alter column zh_name drop not null;

create or replace function admin_save_firm6(p_token text, p_key text, p_firm_en text, p_zh text, p_zh_address text,
  p_credit_code text, p_source_url text, p_note text, p_dissolved boolean, p_brand text, p_site_note text, p_hk boolean)
returns void language plpgsql security definer set search_path = public as $$
declare v_user text; v_role text; v_prev text;
begin
  v_user := _admin_check(p_token);
  select role into v_role from admin_users where username = v_user;
  select verified_by into v_prev from firm_zh where firm_key = p_key;
  if found and v_role <> 'admin' and v_prev is distinct from v_user then
    raise exception '这家企业由 % 审核，只有管理员能修改', coalesce(v_prev, '其他账号');
  end if;
  if coalesce(trim(p_zh), '') = '' and not coalesce(p_hk, false) then raise exception '中文名不能为空'; end if;
  if coalesce(trim(p_source_url), '') = '' and coalesce(trim(p_credit_code), '') = '' then
    raise exception '请至少填写%或来源或官网', case when p_hk then '商业登记证号码' else '统一社会信用代码' end;
  end if;
  insert into firm_zh (firm_key, firm_en, zh_name, zh_address, credit_code, source_url, note, dissolved, brand, site_note, hk, verified_by, verified_at)
  values (p_key, p_firm_en, nullif(trim(p_zh), ''), nullif(trim(p_zh_address), ''), nullif(trim(p_credit_code), ''), nullif(trim(p_source_url), ''),
          nullif(trim(p_note), ''), coalesce(p_dissolved, false), _brand_norm(p_brand), nullif(trim(p_site_note), ''), coalesce(p_hk, false), v_user, now())
  on conflict (firm_key) do update set firm_en = excluded.firm_en, zh_name = excluded.zh_name, zh_address = excluded.zh_address,
    credit_code = excluded.credit_code, source_url = excluded.source_url, note = excluded.note, dissolved = excluded.dissolved,
    brand = excluded.brand, site_note = excluded.site_note, hk = excluded.hk, verified_by = excluded.verified_by, verified_at = excluded.verified_at;
end $$;
revoke all on function admin_save_firm6(text, text, text, text, text, text, text, text, boolean, text, text, boolean) from public;
grant execute on function admin_save_firm6(text, text, text, text, text, text, text, text, boolean, text, text, boolean) to anon, authenticated;

do $$
declare v_def text;
begin
  v_def := pg_get_functiondef('admin_firms3(text, text, text, integer, integer, text)'::regprocedure);
  if position('z.hk' in v_def) = 0 then
    execute replace(v_def, 'z.site_note, ', 'z.site_note, z.hk, ');
  end if;
end $$;
