-- Supabase Database Setup for Figma2Code
-- Run this in your Supabase SQL Editor: Dashboard → SQL Editor → New Query

-- Create the designs_new table
CREATE TABLE IF NOT EXISTS designs_new (
    id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
    name TEXT NOT NULL,
    figma_node_id TEXT NOT NULL,
    file_name TEXT,
    page_name TEXT,
    extracted_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    design_json JSONB NOT NULL,
    raw_json JSONB,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Create indexes for better query performance
CREATE INDEX IF NOT EXISTS idx_designs_new_figma_node_id ON designs_new(figma_node_id);
CREATE INDEX IF NOT EXISTS idx_designs_new_created_at ON designs_new(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_designs_new_name ON designs_new(name);

-- Enable Row Level Security (RLS)
ALTER TABLE designs_new ENABLE ROW LEVEL SECURITY;

-- Create policy to allow all operations (for development)
-- IMPORTANT: In production, you should restrict these policies!
CREATE POLICY "Enable all operations for authenticated users" 
ON designs_new 
FOR ALL 
USING (true)
WITH CHECK (true);

-- Alternatively, for public access (less secure):
CREATE POLICY "Enable read access for all users" 
ON designs_new 
FOR SELECT 
USING (true);

CREATE POLICY "Enable insert access for all users" 
ON designs_new 
FOR INSERT 
WITH CHECK (true);

CREATE POLICY "Enable update access for all users" 
ON designs_new 
FOR UPDATE 
USING (true)
WITH CHECK (true);

CREATE POLICY "Enable delete access for all users" 
ON designs_new 
FOR DELETE 
USING (true);

-- Verify the table was created
SELECT 
    table_name, 
    column_name, 
    data_type 
FROM information_schema.columns 
WHERE table_name = 'designs_new'
ORDER BY ordinal_position;


-- ===========================================================================
-- Mapping and sample data (backend/data_synth/, PROJECT.md section 22)
-- One metric per classified widget (widget_metric_map), the generated values behind it (metric_values) and when each of
-- the three steps last ran per design (mapping_runs).  Every value is generated sample data, never real data.
--
-- SAFE TO RE-RUN, and it upgrades older versions of these tables: nothing is dropped, every column the code writes is
-- added if it is missing, and the last line makes the Supabase API reload its schema so new columns are seen at once.
-- Run it in the Supabase project of SUPABASE_URL in backend/.env (the project id is the first part of that URL).
-- ===========================================================================

create table if not exists widget_metric_map (
  id bigserial primary key,
  design_id text not null,
  widget_id text not null,
  metric_id text not null,
  definition jsonb not null default '{}'::jsonb,
  unique (design_id, widget_id)
);
alter table widget_metric_map add column if not exists tile_id text;
alter table widget_metric_map add column if not exists label text;            -- classifier label (kpi_card, bar_chart, ...)
alter table widget_metric_map add column if not exists widget_type text;      -- Vista widget type (column2d, line, ...)
alter table widget_metric_map add column if not exists definition jsonb not null default '{}'::jsonb;   -- data_synth/schema.py
alter table widget_metric_map add column if not exists confidence real;
alter table widget_metric_map add column if not exists reviewed boolean default false;
alter table widget_metric_map add column if not exists created_at timestamptz default now();

create table if not exists metric_values (
  id bigserial primary key,
  metric_id text not null,
  label text not null,              -- "North", "Jan", "total", "1|Units"
  value double precision not null
);
alter table metric_values add column if not exists design_id text;
alter table metric_values add column if not exists ts timestamptz default now();
create index if not exists metric_values_metric_ts_idx on metric_values (metric_id, ts desc);
create index if not exists metric_values_design_ts_idx on metric_values (design_id, ts desc);

create table if not exists mapping_runs (
  design_id text primary key
);
alter table mapping_runs add column if not exists understood_at timestamptz;  -- step 1: the model described the metrics
alter table mapping_runs add column if not exists generated_at timestamptz;   -- step 2: values were generated
alter table mapping_runs add column if not exists applied_at timestamptz;     -- step 3: the page was built with them
alter table mapping_runs add column if not exists steps integer;              -- time steps per time series (default 12)
alter table mapping_runs add column if not exists bucket bigint;             -- the last time bucket values were made for
alter table mapping_runs add column if not exists updated_at timestamptz default now();

-- Same open access as designs_new (proof of concept; tighten before any real use).
alter table widget_metric_map enable row level security;
alter table metric_values enable row level security;
alter table mapping_runs enable row level security;
drop policy if exists "Enable read access for all users"   on widget_metric_map;
drop policy if exists "Enable insert access for all users" on widget_metric_map;
drop policy if exists "Enable update access for all users" on widget_metric_map;
drop policy if exists "Enable delete access for all users" on widget_metric_map;
create policy "Enable read access for all users"   on widget_metric_map for select using (true);
create policy "Enable insert access for all users" on widget_metric_map for insert with check (true);
create policy "Enable update access for all users" on widget_metric_map for update using (true) with check (true);
create policy "Enable delete access for all users" on widget_metric_map for delete using (true);
drop policy if exists "Enable read access for all users"   on metric_values;
drop policy if exists "Enable insert access for all users" on metric_values;
drop policy if exists "Enable delete access for all users" on metric_values;
create policy "Enable read access for all users"   on metric_values for select using (true);
create policy "Enable insert access for all users" on metric_values for insert with check (true);
create policy "Enable delete access for all users" on metric_values for delete using (true);
drop policy if exists "Enable read access for all users"   on mapping_runs;
drop policy if exists "Enable insert access for all users" on mapping_runs;
drop policy if exists "Enable update access for all users" on mapping_runs;
create policy "Enable read access for all users"   on mapping_runs for select using (true);
create policy "Enable insert access for all users" on mapping_runs for insert with check (true);
create policy "Enable update access for all users" on mapping_runs for update using (true) with check (true);

notify pgrst, 'reload schema';
