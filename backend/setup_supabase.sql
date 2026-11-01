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
