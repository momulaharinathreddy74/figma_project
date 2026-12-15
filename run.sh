#!/bin/bash

# Figma2Code Project Launcher
# Starts both backend and frontend servers

set -e

echo "🚀 Starting Figma2Code Project..."
echo ""

# Check if backend virtual environment exists
if [ ! -d "backend/.venv311" ]; then
    echo "❌ Backend virtual environment not found!"
    echo "Please run: cd backend && python3.11 -m venv .venv311 && source .venv311/bin/activate && pip install -r requirements.txt"
    exit 1
fi

# Check if frontend dependencies are installed
if [ ! -d "frontend/node_modules" ]; then
    echo "❌ Frontend dependencies not found!"
    echo "Installing frontend dependencies..."
    cd frontend
    npm install
    cd ..
fi

# Function to kill background processes on exit
cleanup() {
    echo ""
    echo "🛑 Stopping servers..."
    kill $BACKEND_PID 2>/dev/null || true
    kill $FRONTEND_PID 2>/dev/null || true
    exit 0
}

trap cleanup SIGINT SIGTERM EXIT

# Start Backend
echo "📦 Starting Backend Server..."
cd backend
source .venv311/bin/activate
uvicorn main:app --host 0.0.0.0 --port 8000 &
BACKEND_PID=$!
cd ..

# Wait for backend to start
echo "⏳ Waiting for backend to start..."
sleep 3

# Start Frontend
echo "🎨 Starting Frontend Server..."
cd frontend
npm run dev &
FRONTEND_PID=$!
cd ..

echo ""
echo "✅ Project is running!"
echo ""
echo "🔗 Backend:  http://localhost:8000"
echo "🔗 Backend API Docs: http://localhost:8000/docs"
echo "🔗 Frontend: http://localhost:5173"
echo ""
echo "Press Ctrl+C to stop all servers"
echo ""

# Wait for processes
wait
