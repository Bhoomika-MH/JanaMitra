# CivicSense AI — Production Deployment Guide

## 1. Environment Variables
Copy `.env.example` to `.env` before deployment:
- `CIVICSENSE_ENV=production`: Disables `/api/auth/demo-accounts` credentials output and disables `/api/admin/demo-reset`.
- `JWT_SECRET_KEY`: Must be a strong random secret (>= 32 bytes). Never commit real `.env` secrets to Git.
- `CORS_ORIGINS`: Exact comma-separated HTTPS origins of your deployed frontend (e.g. `https://app.civicsense.org`).
- `DATABASE_URL`: PostgreSQL connection string (`postgresql://user:pass@host:5432/civicsense`). Leave empty only for local single-node SQLite evaluation.
- `VITE_API_BASE_URL`: Set at frontend build time if frontend and backend live on separate domains (e.g. `https://api.civicsense.org`). Leave blank when served behind the included Nginx reverse proxy or Vite dev proxy.

## 2. Cloud PostgreSQL + PostGIS + pgvector Setup
Ensure your managed PostgreSQL 15/16 instance has both extensions available:
```sql
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS vector;
```
Run the idempotent schema migration & verification script:
```bash
DATABASE_URL="postgresql://user:pass@host:5432/civicsense" python backend/scripts/migrate.py
```
Migrations applied in order:
1. `backend/migrations/001_initial_postgis_pgvector.sql`
2. `backend/migrations/002_realtime_tracking.sql`
3. `backend/migrations/003_sla_field_verification.sql`

## 3. Docker Compose Full-Stack Deployment
`docker-compose.yml` packages:
- `postgres`: PostGIS-enabled PostgreSQL 16 initializing `backend/migrations/`.
- `backend`: Hardened non-root Python 3.12 container running `uvicorn app.main:app` with healthcheck (`/api/health`) and persistent volumes for `uploads`, `backups`, and `data`.
- `frontend`: Multi-stage Node 20 -> Nginx 1.27 static bundle + `/api/`, `/api/ws/` (WebSocket Upgrade), and `/api/tracking/stream` (SSE unbuffered) proxy.

```bash
cp .env.example .env
# Update JWT_SECRET_KEY, POSTGRES_PASSWORD, CORS_ORIGINS, and CIVICSENSE_ENV=production
docker compose up -d --build
```
Place a TLS terminator (Cloudflare, AWS ALB, Caddy, or Certbot Nginx) in front to terminate HTTPS (`wss://` and `https://`) and forward `X-Forwarded-Proto: https`.

## 4. Split Cloud Deployment (Vercel / Netlify + Render / Railway / Cloud Run)
- **Backend**: Build using `Dockerfile.backend` with persistent disk mounted at `/app/backend/uploads` and `/app/backend/backups` (or mount object storage / S3-compatible FUSE for multi-replica deployments).
- **Frontend**: Deploy Vite static build (`npm run build` -> `dist/`) using `vercel.json` (configured with SPA fallback rewrite and security headers) with build env `VITE_API_BASE_URL=https://<backend-domain>`.

## 5. Database Backups & Restore
- **API Snapshot**: Admins can trigger `POST /api/admin/backup` (or use Admin Console -> **Create Backup Snapshot**) to write a timestamped, SHA-256 hashed JSON snapshot under `backend/backups/`.
- **PostgreSQL Logical Dump**:
```bash
pg_dump --format=custom --no-owner "$DATABASE_URL" -f "civicsense_$(date +%Y%m%d).dump"
# Restore:
pg_restore --clean --if-exists --no-owner -d "$DATABASE_URL" civicsense_20261203.dump
```
