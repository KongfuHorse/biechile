-- Firm aliases: notices that spell the same firm differently (typos, a dropped letter) are merged
-- under one firm key. Only the key mapping is stored; the original names in the notices stay as published.
create table if not exists firm_alias (
  alias_key  text primary key,
  firm_key   text not null,
  alias_name text,
  note       text,
  created_by text,
  created_at timestamptz not null default now(),
  check (alias_key <> firm_key)
);
alter table firm_alias enable row level security;   -- no policies: only the backend (service role) reads it
grant all on firm_alias to service_role;

insert into firm_alias (alias_key, firm_key, alias_name, note, created_by) values
  ('ZHEJIANGSANJIANGYUANGAGRICULTURALDEVELOPMENTCOLTD', 'ZHEJIANGSANJIANGYUANAGRICULTURALDEVELOPMENTCOLTD',
   'ZHEJIANG SANJIANGYUANG AGRICULTURAL DEVELOPMENT CO LTD', 'FDA 拼写多了一个 G（FEI 3031470626），同一企业', 'admin')
on conflict (alias_key) do nothing;

-- the firm list follows the aliases. A merged firm keeps every FDA FEI number: "fei" holds them all,
-- most frequent first, joined by "、" (one FEI for almost every firm, so nothing changes for those).
create or replace view firm_all with (security_invoker = true) as
 WITH f AS (
         SELECT coalesce(fa.firm_key, firm_key(btrim(x.x))) AS k,
            btrim(x.x) AS name,
            r.src,
            r.pub_date,
            r.product,
            (r.raw ->> 'City'::text) AS city,
            (r.raw ->> 'FEINumber'::text) AS fei,
                CASE
                    WHEN (r.src = 'US'::text) THEN r.url
                    ELSE NULL::text
                END AS us_url
           FROM records r
             CROSS JOIN LATERAL unnest(string_to_array(r.firm, '；'::text)) x(x)
             LEFT JOIN firm_alias fa ON fa.alias_key = firm_key(btrim(x.x))
          WHERE ((r.src <> ALL (ARRAY['EU'::text, 'SG'::text, 'SFA'::text])) AND (btrim(COALESCE(x.x, ''::text)) <> ''::text) AND (x.x !~ '[一-龥]'::text))
        ),
      fe AS (SELECT k, fei, count(*) AS c FROM f WHERE coalesce(fei, '') <> '' GROUP BY k, fei),
      fl AS (SELECT k, string_agg(fei, '、' ORDER BY c DESC, fei) AS feis FROM fe GROUP BY k)
 SELECT f.k AS firm_key,
    mode() WITHIN GROUP (ORDER BY f.name) AS firm_en,
    count(*) AS n,
    array_agg(DISTINCT f.src) AS sources,
    max(f.pub_date) AS last_date,
    (array_agg(f.product ORDER BY f.pub_date DESC))[1] AS last_product,
    max(f.city) AS city,
    max(fl.feis) AS fei,
    mode() WITHIN GROUP (ORDER BY f.us_url) AS profile_url
   FROM f LEFT JOIN fl ON fl.k = f.k
  WHERE (f.k <> ALL (ARRAY[''::text, 'UNKNOWN'::text, 'N A'::text, 'NA'::text, 'NONE'::text, '-'::text]))
  GROUP BY f.k;

-- the FDA address lookup uses the main (most frequent) FEI
do $$
declare v_def text;
begin
  v_def := pg_get_functiondef('admin_firms3(text, text, text, integer, integer, text)'::regprocedure);
  if position('fa.fei = a.fei' in v_def) > 0 then
    execute replace(v_def, 'fa.fei = a.fei', 'fa.fei = split_part(a.fei, ''、'', 1)');
  end if;
end $$;

refresh materialized view firm_all_mv;
