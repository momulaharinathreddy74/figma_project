-- Optional: remember which Figma file a design came from, so its text can be read through the Figma REST API.
-- Run in the Supabase SQL Editor. Safe to run twice. The app works without it (it then reads the saved JSON).
ALTER TABLE designs_new ADD COLUMN IF NOT EXISTS file_key text;
