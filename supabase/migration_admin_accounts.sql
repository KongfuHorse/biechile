-- Admin accounts: an admin can rename himself, change his password and create reviewer accounts
-- (volunteers who check firm Chinese names). Reviewers only see and use the firm-name tab; the
-- database checks the role in every function, so hiding a tab is not the only guard.
-- The reviewer name stays in the backend; the public site never exports verified_by.

alter table admin_users add column if not exists role text not null default 'admin';
alter table admin_users add column if not exists disabled boolean not null default false;
alter table admin_users add column if not exists created_at timestamptz not null default now();
alter table admin_users add column if not exists created_by text;
do $$ begin
  if not exists (select 1 from pg_constraint where conname = 'admin_users_role_check') then
    alter table admin_users add constraint admin_users_role_check check (role in ('admin', 'reviewer'));
  end if;
end $$;


-- logged-in check: disabled accounts are logged out at once
create or replace function _admin_check(p_token text)
returns text language plpgsql security definer set search_path = public as $$
declare v_user text;
begin
  select s.username into v_user from admin_sessions s join admin_users u on u.username = s.username
   where s.token = p_token and s.expires_at > now() and not u.disabled;
  if v_user is null then raise exception '登录已过期，请重新登录'; end if;
  return v_user;
end $$;

-- same, but only for the admin role
create or replace function _admin_check_admin(p_token text)
returns text language plpgsql security definer set search_path = public as $$
declare v_user text;
begin
  v_user := _admin_check(p_token);
  if (select role from admin_users where username = v_user) <> 'admin' then
    raise exception '这个账号没有权限做这项操作';
  end if;
  return v_user;
end $$;
revoke all on function _admin_check_admin(text) from public, anon, authenticated;

-- translation, images, site refresh and the retired firm functions become admin-only
do $$
declare r record; v_def text;
begin
  for r in select p.oid from pg_proc p join pg_namespace n on n.oid = p.pronamespace
           where n.nspname = 'public' and p.proname in ('admin_terms', 'admin_terms_page', 'admin_save_term',
             'admin_verify_all_terms', 'admin_images', 'admin_set_images', 'admin_request_refresh',
             'admin_save_firm2', 'admin_save_firm3', 'admin_firms2')
  loop
    v_def := pg_get_functiondef(r.oid);
    if position('_admin_check(' in v_def) > 0 then
      execute replace(v_def, '_admin_check(', '_admin_check_admin(');
    end if;
  end loop;
end $$;

-- login: a disabled account cannot log in (counts as a failed try)
create or replace function admin_login2(p_username text, p_password text, p_ip text)
returns jsonb language plpgsql security definer set search_path = public, extensions as $$
declare v_hash text; v_token text; v_ip_fails int; v_user_fails int;
begin
  select count(*) into v_ip_fails from admin_login_attempts
   where ip = coalesce(p_ip, '') and not ok and at > now() - interval '15 minutes';
  if v_ip_fails >= 5 then
    return jsonb_build_object('error', '尝试次数过多，请 15 分钟后再试');
  end if;
  select count(*) into v_user_fails from admin_login_attempts
   where username = p_username and not ok and at > now() - interval '1 hour';
  if v_user_fails >= 10 then
    return jsonb_build_object('error', '尝试次数过多，该账号暂时锁定，请 1 小时后再试');
  end if;

  select password_hash into v_hash from admin_users where username = p_username and not disabled;
  if v_hash is null or crypt(p_password, v_hash) <> v_hash then
    insert into admin_login_attempts (username, ip, ok) values (p_username, coalesce(p_ip, ''), false);
    perform pg_sleep(1);
    return jsonb_build_object('error', '账号或密码错误');
  end if;

  insert into admin_login_attempts (username, ip, ok) values (p_username, coalesce(p_ip, ''), true);
  delete from admin_login_attempts where at < now() - interval '90 days';
  delete from admin_sessions where expires_at < now();
  v_token := encode(gen_random_bytes(32), 'hex');
  insert into admin_sessions values (v_token, p_username, now() + interval '12 hours');
  return jsonb_build_object('token', v_token);
end $$;
revoke all on function admin_login2(text, text, text) from public, anon, authenticated;
grant execute on function admin_login2(text, text, text) to service_role;

-- who am I
create or replace function admin_me(p_token text)
returns jsonb language plpgsql security definer set search_path = public as $$
declare v_user text;
begin
  v_user := _admin_check(p_token);
  return (select jsonb_build_object('username', username, 'role', role) from admin_users where username = v_user);
end $$;

-- firm names: a reviewer can verify new firms and change or delete only what he verified himself
create or replace function admin_save_firm4(p_token text, p_key text, p_firm_en text, p_zh text, p_zh_address text,
  p_credit_code text, p_source_url text, p_note text, p_dissolved boolean, p_brand text)
returns void language plpgsql security definer set search_path = public as $$
declare v_user text; v_role text; v_prev text;
begin
  v_user := _admin_check(p_token);
  select role into v_role from admin_users where username = v_user;
  select verified_by into v_prev from firm_zh where firm_key = p_key;
  if found and v_role <> 'admin' and v_prev is distinct from v_user then
    raise exception '这家企业由 % 审核，只有管理员能修改', coalesce(v_prev, '其他账号');
  end if;
  if coalesce(trim(p_zh), '') = '' then raise exception '中文名不能为空'; end if;
  if coalesce(trim(p_source_url), '') = '' and coalesce(trim(p_credit_code), '') = '' then
    raise exception '请至少填写统一社会信用代码或来源或官网';
  end if;
  insert into firm_zh (firm_key, firm_en, zh_name, zh_address, credit_code, source_url, note, dissolved, brand, verified_by, verified_at)
  values (p_key, p_firm_en, trim(p_zh), nullif(trim(p_zh_address), ''), nullif(trim(p_credit_code), ''), nullif(trim(p_source_url), ''),
          nullif(trim(p_note), ''), coalesce(p_dissolved, false), nullif(trim(p_brand), ''), v_user, now())
  on conflict (firm_key) do update set firm_en = excluded.firm_en, zh_name = excluded.zh_name, zh_address = excluded.zh_address,
    credit_code = excluded.credit_code, source_url = excluded.source_url, note = excluded.note, dissolved = excluded.dissolved,
    brand = excluded.brand, verified_by = excluded.verified_by, verified_at = excluded.verified_at;
end $$;

create or replace function admin_delete_firm2(p_token text, p_key text)
returns void language plpgsql security definer set search_path = public as $$
declare v_user text; v_role text; v_prev text;
begin
  v_user := _admin_check(p_token);
  select role into v_role from admin_users where username = v_user;
  select verified_by into v_prev from firm_zh where firm_key = p_key;
  if v_role <> 'admin' and v_prev is distinct from v_user then
    raise exception '这家企业由 % 审核，只有管理员能删除', coalesce(v_prev, '其他账号');
  end if;
  delete from firm_zh where firm_key = p_key;
end $$;

-- ---------- permissions page (admin only) ----------
create or replace function admin_users_list(p_token text)
returns jsonb language plpgsql security definer set search_path = public as $$
begin
  perform _admin_check_admin(p_token);
  return (select coalesce(jsonb_agg(x order by x.role, x.created_at), '[]') from (
    select u.username, u.role, u.disabled, u.created_at, u.created_by,
           (select max(a.at) from admin_login_attempts a where a.username = u.username and a.ok) as last_login,
           (select count(*) from firm_zh z where z.verified_by = u.username) as n_verified
    from admin_users u) x);
end $$;

create or replace function admin_create_user(p_token text, p_username text, p_password text)
returns void language plpgsql security definer set search_path = public, extensions as $$
declare v_user text; v_name text := trim(coalesce(p_username, ''));
begin
  v_user := _admin_check_admin(p_token);
  if v_name !~ '^[A-Za-z0-9_.-]{3,32}$' then raise exception '用户名要 3 到 32 位，只能用英文字母、数字和 _ . -'; end if;
  if exists (select 1 from admin_users where lower(username) = lower(v_name)) then raise exception '这个用户名已经有人用了'; end if;
  if length(coalesce(p_password, '')) < 8 then raise exception '密码至少 8 位'; end if;
  insert into admin_users (username, password_hash, role, created_by)
  values (v_name, crypt(p_password, gen_salt('bf')), 'reviewer', v_user);
end $$;

create or replace function admin_reset_password(p_token text, p_username text, p_password text)
returns void language plpgsql security definer set search_path = public, extensions as $$
declare v_user text;
begin
  v_user := _admin_check_admin(p_token);
  if not exists (select 1 from admin_users where username = p_username and role = 'reviewer') then
    raise exception '只能重设审核员账号的密码';
  end if;
  if length(coalesce(p_password, '')) < 8 then raise exception '密码至少 8 位'; end if;
  update admin_users set password_hash = crypt(p_password, gen_salt('bf')) where username = p_username;
  delete from admin_sessions where username = p_username;
end $$;

create or replace function admin_set_disabled(p_token text, p_username text, p_disabled boolean)
returns void language plpgsql security definer set search_path = public as $$
declare v_user text;
begin
  v_user := _admin_check_admin(p_token);
  if not exists (select 1 from admin_users where username = p_username and role = 'reviewer') then
    raise exception '只能停用审核员账号';
  end if;
  update admin_users set disabled = coalesce(p_disabled, false) where username = p_username;
  if p_disabled then delete from admin_sessions where username = p_username; end if;
end $$;

-- the admin renames himself; his past verifications and login history follow the new name
create or replace function admin_rename_self(p_token text, p_password text, p_new text)
returns void language plpgsql security definer set search_path = public, extensions as $$
declare v_user text; v_hash text; v_name text := trim(coalesce(p_new, ''));
begin
  v_user := _admin_check_admin(p_token);
  select password_hash into v_hash from admin_users where username = v_user;
  if crypt(coalesce(p_password, ''), v_hash) <> v_hash then raise exception '密码不对'; end if;
  if v_name = v_user then raise exception '新用户名和现在的一样'; end if;
  if v_name !~ '^[A-Za-z0-9_.-]{3,32}$' then raise exception '用户名要 3 到 32 位，只能用英文字母、数字和 _ . -'; end if;
  if exists (select 1 from admin_users where lower(username) = lower(v_name)) then raise exception '这个用户名已经有人用了'; end if;
  -- copy the account under the new name, move the sessions over, then drop the old row
  insert into admin_users (username, password_hash, role, disabled, created_at, created_by)
    select v_name, password_hash, role, disabled, created_at, created_by from admin_users where username = v_user;
  update admin_sessions set username = v_name where username = v_user;
  update admin_users set created_by = v_name where created_by = v_user;
  update firm_zh set verified_by = v_name where verified_by = v_user;
  update firm_names set verified_by = v_name where verified_by = v_user;
  update record_images set reviewed_by = v_name where reviewed_by = v_user;
  update admin_login_attempts set username = v_name where username = v_user;
  update admin_refresh_log set username = v_name where username = v_user;
  delete from admin_users where username = v_user;
end $$;

do $$
declare f text;
begin
  foreach f in array array['admin_me(text)', 'admin_users_list(text)', 'admin_create_user(text, text, text)',
    'admin_reset_password(text, text, text)', 'admin_set_disabled(text, text, boolean)', 'admin_rename_self(text, text, text)']
  loop
    execute format('revoke all on function %s from public', f);
    execute format('grant execute on function %s to anon, authenticated', f);
  end loop;
end $$;
