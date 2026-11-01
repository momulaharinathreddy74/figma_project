# Running Backend with HTTPS

## Quick Start

To run the backend with HTTPS (secure connection):

```bash
cd backend
./run_https.sh
```

Then access the application at:
- **https://localhost:8000** (Backend Manager UI)
- **https://localhost:8000/docs** (API Documentation)

## First Time Setup

The first time you access https://localhost:8000, your browser will show a security warning because the certificate is self-signed. This is normal for local development.

### Chrome/Edge:
1. Click "Advanced"
2. Click "Proceed to localhost (unsafe)"

### Firefox:
1. Click "Advanced"
2. Click "Accept the Risk and Continue"

### Safari:
1. Click "Show Details"
2. Click "visit this website"
3. Enter your Mac password if prompted

## Manual Setup

If you want to generate certificates manually:

```bash
cd backend

# Generate self-signed certificate (valid for 365 days)
openssl req -x509 -newkey rsa:4096 -nodes \
  -out cert.pem -keyout key.pem -days 365 \
  -subj "/CN=localhost"

# Run with HTTPS
source .venv311/bin/activate
uvicorn main:app --reload --host 0.0.0.0 --port 8000 \
  --ssl-keyfile=./key.pem --ssl-certfile=./cert.pem
```

## Standard HTTP (Development)

If you don't need HTTPS, you can run the standard HTTP server:

```bash
cd backend
source .venv311/bin/activate
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Access at: http://localhost:8000

**Note:** Using http://localhost:8000 (instead of 0.0.0.0) is treated as secure by modern browsers for local development.

## Certificate Files

The SSL certificates are:
- `cert.pem` - Public certificate
- `key.pem` - Private key

These files are automatically ignored by git (listed in .gitignore).
