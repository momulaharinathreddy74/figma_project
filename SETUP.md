# Figma2Code Setup Guide

This project converts Figma dashboard designs into Vista page.json format using AI-powered component classification.

## Prerequisites

- **Python 3.11+** (for backend)
- **Node.js 18+** (for frontend)
- **Supabase Account** (for database)
- **API Keys:**
  - TypeSafe AI (Jev) API key for classification
  - Groq API key for AI explanations (optional)
  - Figma personal access token (optional, for REST API import)

---

## Quick Start

### 1. Clone the Repository

```bash
git clone https://github.com/momulaharinathreddy74/figma_project.git
cd figma_project
```

### 2. Backend Setup

```bash
cd backend

# Create virtual environment
python3.11 -m venv .venv311

# Activate virtual environment
source .venv311/bin/activate  # On Windows: .venv311\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

### 3. Configure Environment Variables

Create `backend/.env` file:

```bash
# Supabase Configuration
SUPABASE_URL=your_supabase_project_url
SUPABASE_KEY=your_supabase_anon_key

# TypeSafe AI (Jev) API Key
JEV_API_KEY=your_jev_api_key

# Figma Token (optional)
FIGMA_TOKEN=your_figma_token

# Groq API Key (optional - for AI explanations)
GROQ_API_KEY=your_groq_api_key
```

**Important:** Never commit the `.env` file to git!

### 4. Setup Supabase Database

1. Go to your Supabase project dashboard
2. Navigate to SQL Editor
3. Run the SQL script from `backend/setup_supabase.sql`

### 5. Frontend Setup

```bash
cd frontend

# Install dependencies
npm install
```

---

## Running the Project

### Option 1: Run Both Servers (2 Terminals)

**Terminal 1 - Backend:**
```bash
cd backend
source .venv311/bin/activate
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

**Terminal 2 - Frontend:**
```bash
cd frontend
npm run dev
```

Then open: http://localhost:5173

### Option 2: Use Quick Start Script

```bash
./run.sh
```

### Option 3: Backend Only (Serves Built Frontend)

```bash
cd backend
source .venv311/bin/activate
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Then open: http://localhost:8000/app

---

## Access URLs

- **Frontend (Dev):** http://localhost:5173
- **Backend API:** http://localhost:8000
- **API Documentation:** http://localhost:8000/docs
- **Built Frontend:** http://localhost:8000/app

---

## Project Structure

```
figma2code/
├── backend/              # FastAPI backend
│   ├── main.py          # API endpoints
│   ├── classifier.py    # Jev AI classification
│   ├── component_info.py # AI explanations (Groq)
│   ├── normalizer.py    # Figma JSON processing
│   ├── generator/       # Vista page.json generation
│   ├── figma_rest/      # Figma REST API import
│   └── ml/              # ML classifier (alternative)
├── frontend/            # React + TypeScript frontend
│   ├── src/
│   │   ├── components/
│   │   ├── api/
│   │   └── App.tsx
│   └── dist/            # Built frontend (served by backend)
└── figma-plugin/        # Figma plugin for design extraction
```

---

## Features

### 1. Design Import
- **Figma Plugin:** Extract designs directly from Figma
- **REST API:** Import via Figma frame URL

### 2. Component Classification
- **Jev AI:** TypeSafe AI model for component identification
- **ML Model:** Trained classifier (alternative)
- Supports 22+ component types: KPI cards, charts, tables, etc.

### 3. AI Explanations
- Hover over components for AI-powered explanations
- Uses Groq API (fast, free tier available)
- Fallback to Anthropic Claude

### 4. Vista Generation
- Converts classified designs to Vista page.json
- 12×12 grid layout
- Chart values and configurations
- Validation reports

---

## API Keys Setup

### Supabase
1. Sign up at https://supabase.com
2. Create a new project
3. Go to Settings → API
4. Copy Project URL and anon key

### TypeSafe AI (Jev)
1. Visit TypeSafe AI dashboard
2. Generate an API key
3. Add to `.env` as `JEV_API_KEY`

### Groq (Optional)
1. Sign up at https://console.groq.com
2. Create an API key
3. Add to `.env` as `GROQ_API_KEY`

### Figma Token (Optional)
1. Go to Figma Settings → Security
2. Create a Personal Access Token
3. Scope: File content (read)
4. Add to `.env` as `FIGMA_TOKEN`

---

## Development

### Backend Tests
```bash
cd backend
source .venv311/bin/activate
pytest
```

### Frontend Tests
```bash
cd frontend
npm test
```

### Build Frontend
```bash
cd frontend
npm run build
```

Built files go to `frontend/dist/` and are served by backend at `/app`

---

## Troubleshooting

### Port Already in Use
```bash
# Kill backend
lsof -ti:8000 | xargs kill -9

# Kill frontend
lsof -ti:5173 | xargs kill -9
```

### Module Not Found
```bash
# Backend
cd backend
source .venv311/bin/activate
pip install -r requirements.txt

# Frontend
cd frontend
rm -rf node_modules package-lock.json
npm install
```

### Supabase Connection Error
- Verify credentials in `.env`
- Ensure Supabase project is active
- Run `backend/setup_supabase.sql` to create tables

---

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Test thoroughly
5. Submit a pull request

---

## License

See LICENSE file for details.

---

## Support

For issues and questions:
- Open an issue on GitHub
- Check the documentation in `README_RUN.md`
- Review API docs at http://localhost:8000/docs
