-- Vista POC: the `designs` table, as the code actually uses it. To use another name, create the table under that name and set
-- SUPABASE_TABLE in backend/.env (the plugin posts to /rest/v1/designs_new; change the table name in its code.ts too).
-- Run once in the Supabase SQL Editor of YOUR project. Not applied by anything in this repo.
--
-- Writers:  the Figma plugin (POST /rest/v1/designs) and backend POST /figma/import.
-- Readers:  backend GET /designs, /designs/{id}, normalize, classify, generate, /health?deep=true.
-- The README's older schema (uuid id, design_json column) does not match the code; this one does.

create table if not exists public.designs (
  id             bigint generated always as identity primary key,  -- integer: the front end and tests expect numbers
  created_at     timestamptz not null default now(),
  name           text,          -- frame name
  figma_node_id  text,          -- e.g. "12:345"; /figma/import looks designs up by it
  file_name      text,          -- Figma file name
  page_name      text,          -- Figma page name
  extracted_at   timestamptz,   -- when the plugin / REST import read the frame
  raw_json       jsonb          -- the full extracted node tree (large)
);

create index if not exists designs_figma_node_id_idx on public.designs (figma_node_id);
create index if not exists designs_created_at_idx    on public.designs (created_at desc);

-- POC access: the plugin and the backend both use the project's publishable (anon) key.
-- Open policies are NOT safe for real data: tighten them (auth, or a service key kept only on the server) before then.
alter table public.designs enable row level security;

create policy "allow anon insert" on public.designs for insert to anon with check (true);
create policy "allow anon select" on public.designs for select to anon using (true);
