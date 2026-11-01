# Supabase Setup Guide

## Step 1: Create a Supabase Project

1. Go to https://supabase.com
2. Sign up or log in (free tier is sufficient)
3. Click **"New Project"**
4. Fill in:
   - **Name**: figma2code (or any name you prefer)
   - **Database Password**: Choose a strong password (save it!)
   - **Region**: Select closest to you
5. Click **"Create new project"**
6. Wait 2-3 minutes for the project to be provisioned

## Step 2: Get Your API Credentials

1. In your Supabase dashboard, go to **Settings** → **API**
2. Copy the following:
   - **Project URL**: `https://xxxxxxxxxxxxx.supabase.co`
   - **anon public key**: A long key starting with `eyJ...` (about 100-150 characters)

## Step 3: Update Your `.env` File

Edit `backend/.env` and replace the placeholder values:

```bash
SUPABASE_URL=https://your-project-id.supabase.co
SUPABASE_KEY=eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3M... (your full anon key)
```

**IMPORTANT**: The `SUPABASE_KEY` should be the **anon public** key, NOT the service_role key!

## Step 4: Create the Database Table

1. In your Supabase dashboard, go to **SQL Editor**
2. Click **"New Query"**
3. Copy the contents of `backend/setup_supabase.sql` and paste it
4. Click **"Run"** or press Cmd+Enter (Mac) / Ctrl+Enter (Windows)
5. You should see a success message

## Step 5: Verify the Setup

Run this test command to verify your connection:

```bash
cd backend
source .venv311/bin/activate
python -c "
from dotenv import load_dotenv
import os
from supabase import create_client

load_dotenv()
client = create_client(os.getenv('SUPABASE_URL'), os.getenv('SUPABASE_KEY'))
result = client.table('designs_new').select('count', count='exact').execute()
print(f'✓ Connection successful! Table has {result.count} rows')
"
```

## Step 6: Restart Your Backend

```bash
cd backend
source .venv311/bin/activate
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Now visit http://localhost:8000 - the `/api/designs` error should be gone!

## Troubleshooting

### Error: "Invalid API key"
- Make sure you copied the **anon public** key, not the service_role key
- The key should start with `eyJ` and be very long (100+ characters)

### Error: "relation 'designs_new' does not exist"
- You need to run the SQL script from `setup_supabase.sql`
- Go to SQL Editor in Supabase dashboard and run it

### Error: "Row Level Security policy violation"
- The SQL script should have created policies to allow all operations
- You can temporarily disable RLS: `ALTER TABLE designs_new DISABLE ROW LEVEL SECURITY;`

### Still having issues?
- Check that your project is fully provisioned (status should be "Active" in dashboard)
- Verify the URL doesn't have extra spaces or characters
- Make sure you restarted the backend server after updating .env

## Alternative: Use Mock Data (No Supabase)

If you want to test without setting up Supabase, you can use mock data mode.
Let me know and I can set that up for you.
