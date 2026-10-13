# One image: Node builds the single front end (landing at /, Vista UI at /app) into dist/, Python serves it with the API.
#
# FOR LOCAL USE ONLY. Do not put this image on a public host: the backend holds the Supabase, Jev and Figma keys, reads
# real designs and has no login. Only the landing site is meant to be deployed, as a static site (frontend: npm run build:landing).
#
#   docker build -t vista-poc .
#   docker run --rm -p 8000:8000 --env-file backend/.env vista-poc
#
# No secret is baked in: SUPABASE_URL, SUPABASE_KEY, SUPABASE_TABLE, JEV_API_KEY and FIGMA_TOKEN are read from the
# environment at run time (.dockerignore keeps every .env out of the build context).

# ---- 1. build the front end -------------------------------------------------------------------------------------
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# package.test.ts imports ../../backend/fixtures/package_payloads.json — copy it so tsc can resolve the path
COPY backend/fixtures/ /backend/fixtures/
RUN npm run build

# ---- 2. run the backend, serving dist/ --------------------------------------------------------------------------
FROM python:3.11-slim AS app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /srv/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
# main.py looks for the build at ../frontend/dist, which is /srv/frontend/dist here.
COPY --from=web /web/dist /srv/frontend/dist
# The classifier cache and the run summaries are written to backend/.cache: mount a volume there to keep them.
RUN useradd --create-home --uid 10001 vista && mkdir -p /srv/backend/.cache && chown -R vista /srv/backend/.cache
USER vista
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
