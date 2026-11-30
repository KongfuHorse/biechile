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

-- the firm list follows the aliases; FEI and profile link now come from the most common record, not the largest value
create or replace view firm_all as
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
        )
 SELECT k AS firm_key,
    mode() WITHIN GROUP (ORDER BY name) AS firm_en,
    count(*) AS n,
    array_agg(DISTINCT src) AS sources,
    max(pub_date) AS last_date,
    (array_agg(product ORDER BY pub_date DESC))[1] AS last_product,
    max(city) AS city,
    mode() WITHIN GROUP (ORDER BY fei) AS fei,
    mode() WITHIN GROUP (ORDER BY us_url) AS profile_url
   FROM f
  WHERE (k <> ALL (ARRAY[''::text, 'UNKNOWN'::text, 'N A'::text, 'NA'::text, 'NONE'::text, '-'::text]))
  GROUP BY k;

refresh materialized view firm_all_mv;
