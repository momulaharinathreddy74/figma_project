# Running the Figma2Code Project

## Quick Start

### Option 1: Run Everything at Once (Recommended)

```bash
./run.sh
```

This single command will start:
- ✅ Backend API server on http://localhost:8000
- ✅ Frontend dev server on http://localhost:5173

Press **Ctrl+C** to stop both servers.

---

### Option 2: Run Backend and Frontend Separately

#### Terminal 1 - Backend:
```bash
cd backend
source .venv311/bin/activate
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Backend will be available at:
- http://localhost:8000 (Backend Manager UI)
- http://localhost:8000/docs (API Documentation)
- http://localhost:8000/app (Main App - requires frontend build)

#### Terminal 2 - Frontend (Development):
```bash
cd frontend
npm run dev
```

Frontend dev server will be available at:
- http://localhost:5173

---

## First Time Setup

### Backend Setup:
```bash
cd backend

# Create virtual environment with Python 3.11
python3.11 -m venv .venv311

# Activate virtual environment
source .venv311/bin/activate

# Install dependencies
pip install -r requirements.txt

# Configure environment variables
# Edit backend/.env with your credentials:
# - SUPABASE_URL
# - SUPABASE_KEY
# - JEV_API_KEY
# - FIGMA_TOKEN
# - GROQ_API_KEY
```

### Frontend Setup:
```bash
cd frontend

# Install dependencies
npm install
```

---

## What Each Server Does

### Backend (Port 8000)
- FastAPI REST API
- Design classification using Jev AI
- Component extraction and analysis
- Figma design import
- AI explanations (Groq/Anthropic)
- Database integration (Supabase)

**Key Endpoints:**
- `GET /` - Backend Manager UI (legacy)
- `GET /app` - Main Application (serves built frontend)
- `GET /docs` - Interactive API documentation
- `POST /api/designs` - Upload design
- `POST /api/designs/{id}/classify` - Classify components
- `POST /api/designs/{id}/generate` - Generate Vista page.json

### Frontend (Port 5173 - Development Only)
- React + TypeScript + Vite
- Modern UI for design management
- Component classification visualization
- AI explanation hover tooltips
- Vista page.json preview

**In production**, the frontend is built and served by the backend at `/app`.

---

## Building Frontend for Production

```bash
cd frontend
npm run build
```

The built files go to `frontend/dist/` and are automatically served by the backend at `/app`.

Then access the full app at: http://localhost:8000/app

---

## Environment Variables

### Required:
- `SUPABASE_URL` - Your Supabase project URL
- `SUPABASE_KEY` - Supabase anon/public key
- `JEV_API_KEY` - TypeSafe AI Jev API key (for classification)

### Optional:
- `FIGMA_TOKEN` - Figma personal access token (for REST API import)
- `GROQ_API_KEY` - Groq API key (for AI explanations on hover)
- `ANTHROPIC_API_KEY` - Anthropic API key (fallback for AI explanations)
- `CLASSIFIER_BACKEND` - `jev` (default), `ml`, or `labels`
- `GROQ_MODEL` - `openai/gpt-oss-120b` (default)

See `backend/.env` for the full configuration.

---

## Troubleshooting

### Port Already in Use

**Backend (8000):**
```bash
lsof -ti:8000 | xargs kill -9
```

**Frontend (5173):**
```bash
lsof -ti:5173 | xargs kill -9
```

### Module Not Found Errors

**Backend:**
```bash
cd backend
source .venv311/bin/activate
pip install -r requirements.txt
```

**Frontend:**
```bash
cd frontend
rm -rf node_modules package-lock.json
npm install
```

### Supabase Connection Errors

1. Check your `.env` file has valid credentials
2. Verify your Supabase project is active
3. Ensure the `designs_new` table exists (run `backend/setup_supabase.sql`)

### Frontend Can't Connect to Backend

- Make sure backend is running on port 8000
- Check that `frontend/src/api/client.ts` points to the correct backend URL
- Verify no CORS errors in browser console

---

## Development Workflow

1. **Start both servers** (using `./run.sh` or separately)
2. **Make changes** to frontend or backend code
3. **Auto-reload** - Both servers watch for changes:
   - Backend: uvicorn `--reload` flag
   - Frontend: Vite HMR (Hot Module Replacement)
4. **Test in browser** at http://localhost:5173 (dev) or http://localhost:8000/app (production)

---

## Testing

### Backend Tests:
```bash
cd backend
source .venv311/bin/activate
pytest
```

### Frontend Tests:
```bash
cd frontend
npm test
```

---

## Architecture

```
┌─────────────────────────────────────────────────┐
│  Frontend (React + Vite)                        │
│  http://localhost:5173 (dev)                    │
│  http://localhost:8000/app (production)         │
└─────────────────┬───────────────────────────────┘
                  │ API Calls
                  │
┌─────────────────▼───────────────────────────────┐
│  Backend (FastAPI)                              │
│  http://localhost:8000                          │
├─────────────────────────────────────────────────┤
│  • Design normalization                         │
│  • Component classification (Jev AI)            │
│  • AI explanations (Groq)                       │
│  • Vista page.json generation                   │
└─────────────────┬───────────────────────────────┘
                  │
    ┌─────────────┼─────────────┐
    │             │             │
    ▼             ▼             ▼
┌────────┐  ┌──────────┐  ┌──────────┐
│Supabase│  │TypeSafe  │  │  Groq    │
│Database│  │Jev API   │  │  API     │
└────────┘  └──────────┘  └──────────┘
```

---

## Quick Reference

| Action | Command |
|--------|---------|
| Run everything | `./run.sh` |
| Backend only | `cd backend && source .venv311/bin/activate && uvicorn main:app --reload --host 0.0.0.0 --port 8000` |
| Frontend only | `cd frontend && npm run dev` |
| Build frontend | `cd frontend && npm run build` |
| Run tests | `cd backend && pytest` or `cd frontend && npm test` |
| Stop all servers | Press **Ctrl+C** |

---

**Happy Coding! 🚀**
