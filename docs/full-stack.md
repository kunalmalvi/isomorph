# Full stack (optional, UNVERIFIED)

Moved from the README. Most people want the quick start in the README instead.

## Optional advanced path: full stack with Docker (UNVERIFIED)
For a multi-user deployment with PostgreSQL. Most people want the quick start above. A single-container variant with SQLite is `docker compose -f docker-compose.simple.yml up --build` (also UNVERIFIED).

```bash
cp .env.example .env                 # set POSTGRES_PASSWORD and ISOMORPH_SECRET_KEY
docker compose up --build
```
Open http://localhost:3000, register an account, and start with New Discovery. API docs are at http://localhost:8000/api/v1/docs. The backend container runs `alembic upgrade head` before starting. `NEXT_PUBLIC_API_URL` is baked into the frontend image at build time and must be reachable from your browser.

## Optional advanced path: full stack without Docker (UNVERIFIED)
Backend (Python 3.12 recommended, PostgreSQL 16 with pgvector recommended):
```bash
python -m venv .venv && . .venv/bin/activate
pip install -r backend/requirements-dev.txt
export DATABASE_URL=postgresql+psycopg://isomorph:change-me@localhost:5432/isomorph
export ISOMORPH_DATA_DIR=$PWD/data
cd backend
alembic upgrade head                 # set USE_PGVECTOR=false if the extension is not installed
uvicorn api.main:create_app --factory --reload
```
Frontend (Node 20 or newer):
```bash
cd frontend
npm ci            # or npm install if no lock file exists yet
npm run dev       # http://localhost:3000, expects the API at http://localhost:8000/api/v1
```
Set `NEXT_PUBLIC_API_URL` to point the frontend at a different API. Set `CORS_ORIGINS` on the backend to the frontend origin.

