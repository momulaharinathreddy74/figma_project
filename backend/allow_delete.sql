-- Let the backend delete designs (the Delete button in /app).
-- The backend uses the publishable (anon) key, so Row Level Security decides what it may do. Without a DELETE
-- policy Supabase silently deletes nothing. Run this once: Supabase dashboard -> SQL Editor -> New query -> Run.

DROP POLICY IF EXISTS "Enable delete access for all users" ON designs_new;

CREATE POLICY "Enable delete access for all users"
ON designs_new
FOR DELETE
USING (true);

-- Check: this should list a row with cmd = DELETE.
SELECT policyname, cmd FROM pg_policies WHERE tablename = 'designs_new';
