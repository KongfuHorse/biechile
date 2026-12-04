-- Dec 2026: translation moves from the Anthropic API to Claude Duet (see docs/duet.md).
-- Applied in Supabase as migration "duet_translation_queue"; grants added afterwards.
-- translation_queue: texts the daily run could not translate, and SFA articles to read.
--   The daily run fills it; Duet answers through duet_answer(); the next run applies the answers to the
--   records (pipeline/run.py apply_translations) and deletes the answered rows.
-- sfa_extract: product lists read from SFA articles, so each article is read once.
-- duet_answer(jsonb), duet_image_check(jsonb): the only writes Duet makes. Not callable by anon/authenticated.

create table if not exists public.translation_queue (
  id bigserial primary key,
  task text not null,            -- item | term | en | sfa
  src text not null,
  key text not null,
  payload jsonb not null,
  answer jsonb,
  answered_at timestamptz,
  created_at timestamptz not null default now(),
  unique (task, src, key)
);
alter table public.translation_queue enable row level security;

create table if not exists public.sfa_extract (
  url text not null,
  published text not null,
  products jsonb not null,
  model text,
  created_at timestamptz not null default now(),
  primary key (url, published)
);
alter table public.sfa_extract enable row level security;

grant select, insert, update, delete on public.translation_queue, public.sfa_extract to service_role;
grant usage, select on sequence public.translation_queue_id_seq to service_role;

-- duet_answer(answers jsonb): [{id, ...}] -> term_translations (status machine, model claude-duet) or sfa_extract;
--   item: product_zh, detail_zh, types[]; term: zh; en: en (refused if it still has CJK); sfa: products[]
-- duet_image_check(checks jsonb): [{id, ok, note}] -> record_images.ai_ok / ai_note (candidates only)
-- (full function bodies: see the Supabase migration "duet_translation_queue")
