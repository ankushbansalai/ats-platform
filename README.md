# ATS Platform

An enterprise-grade Applicant Tracking System powered by Google Gemini. Upload a job posting and your resume to get a Workday-level match score with skills analysis, keyword gaps, and tailored cover letter hints.

[![Tests](https://github.com/ankushbansalai/ats-platform/actions/workflows/test.yml/badge.svg)](https://github.com/ankushbansalai/ats-platform/actions/workflows/test.yml)

---

## Features

- **Job parser** — paste text or drop a URL; Gemini extracts role, company, seniority, skills, remote policy
- **Resume enricher** — upload a PDF or paste text; extracts work history, skill recency (`current` / `recent` / `stale`), and inferred skills
- **3-call ATS pipeline** — Workday-level scoring using skills normalization → resume enrichment → weighted scoring
  - Required skills weighted 3× over nice-to-have
  - Stale skills (5+ years) penalized 50%
  - Partial credit for adjacent/related skills
- **Async scoring** — score requests return immediately (`status: pending`); a Celery worker runs the pipeline in the background
- **JWT auth** — register/login, all endpoints protected
- **Streamlit UI** — polls the API every 3s, shows a live progress bar while scoring runs

---

## Architecture

```
┌────────────┐    httpx     ┌──────────────┐    task.delay()   ┌──────────────┐
│ Streamlit  │ ──────────▶ │  FastAPI      │ ────────────────▶ │ Celery       │
│ ui/app.py  │             │  :8000        │                   │ Worker       │
└────────────┘             └──────┬────────┘                   └──────┬───────┘
                                  │                                    │
                           SQLAlchemy                           3-call Gemini
                                  │                             pipeline
                           ┌──────▼────────┐                          │
                           │  PostgreSQL   │◀─────────────────────────┘
                           │  :5432        │   writes result back
                           └───────────────┘

                    Redis :6379  ←  Celery broker + result backend
```

**Stack:**
| Layer | Technology |
|---|---|
| API | FastAPI + Uvicorn |
| Auth | JWT (python-jose + passlib bcrypt) |
| ORM | SQLAlchemy 2.0 async |
| Migrations | Alembic |
| Database | PostgreSQL 16 |
| Task queue | Celery 5 + Redis 7 |
| AI | Google Gemini (`gemini-2.0-flash-lite`) |
| UI | Streamlit |
| Tests | pytest + pytest-asyncio (SQLite in-memory) |
| Container | Docker Compose |

---

## Scoring Pipeline

```
POST /scores
  → Score row created (status = pending)
  → Celery task enqueued

Celery worker:
  Call 1 — Skill normalization
    Canonicalizes skill names (ReactJS → React, k8s → Kubernetes)
    Finds adjacent matches (JavaScript ↔ React, Django ↔ FastAPI)

  Call 2 — Resume enrichment
    Extracts work history with dates
    Classifies each skill: current (<2yr) / recent (2–5yr) / stale (5+yr)
    Infers implied skills from job titles

  Call 3 — ATS scoring
    overall_score (0–100), verdict, skills/experience/seniority sub-scores
    matched_skills (exact / adjacent / inferred), missing_skills, stale_skills
    keyword_gaps, strengths, gaps, cover_letter_hints, recommendation

  → Score row updated (status = completed, result = JSON)

GET /scores/{id}  ← polled by UI every 3s
```

---

## API Reference

All endpoints except `/auth/*` require `Authorization: Bearer <token>`.

| Method | Path | Description |
|---|---|---|
| `POST` | `/auth/register` | Register, returns JWT |
| `POST` | `/auth/login` | Login, returns JWT |
| `POST` | `/jobs` | Parse job from `text` or `url` |
| `GET` | `/jobs/{id}` | Get parsed job |
| `POST` | `/resumes` | Upload resume (PDF file or text form field) |
| `GET` | `/resumes/{id}` | Get enriched resume |
| `POST` | `/scores` | Enqueue async ATS scoring (`job_id` + `resume_id`) |
| `GET` | `/scores/{id}` | Poll for result |
| `GET` | `/health` | Health check |

Interactive docs available at `http://localhost:8000/docs` when running locally.

---

## Quickstart

### Prerequisites
- Docker + Docker Compose
- A [Google Gemini API key](https://aistudio.google.com/app/apikey) (free tier works)

### 1. Clone and configure

```bash
git clone https://github.com/ankushbansalai/ats-platform.git
cd ats-platform
cp env.example .env
```

Edit `.env`:
```
DATABASE_URL=postgresql+asyncpg://ats:ats@postgres:5432/ats
REDIS_URL=redis://redis:6379/0
GEMINI_API_KEY=your-key-here
SECRET_KEY=your-random-32-char-secret
```

### 2. Start all services

```bash
docker compose up --build
```

> **Note:** Always use `--build` after pulling new code — Docker caches images and won't pick up Python changes otherwise. Use `docker compose down -v` first to also wipe the database volume if migrations changed.

This starts 5 services in order:
1. `postgres` — database
2. `redis` — Celery broker
3. `migrate` — runs Alembic migrations, then exits
4. `api` — FastAPI on port 8000
5. `worker` — Celery worker (runs scoring pipeline)
6. `ui` — Streamlit on port 8501

### 3. Open the UI

Go to `http://localhost:8501`

1. Register an account
2. Paste a job description (or enter a job posting URL)
3. Upload your resume PDF (or paste text)
4. Click **Run ATS Scoring** — result loads within ~30s

---

## Running Tests

Tests use SQLite in-memory — no Postgres or Gemini key needed.

```bash
pip install -r requirements.txt aiosqlite
pytest tests/ -v
```

Expected output: **18 passed**

---

## Project Structure

```
ats-platform/
├── app/
│   ├── main.py              # FastAPI app factory + CORS + router registration
│   ├── config.py            # pydantic-settings (reads .env)
│   ├── database.py          # Async SQLAlchemy engine + session
│   ├── auth.py              # JWT create/verify, bcrypt hashing
│   ├── dependencies.py      # get_current_user FastAPI dependency
│   ├── models/              # SQLAlchemy ORM models (User, Job, Resume, Score)
│   ├── schemas/             # Pydantic request/response models
│   ├── routers/             # auth, jobs, resumes, scores
│   ├── services/
│   │   ├── gemini.py        # call_gemini() with 503/429 retry
│   │   ├── prompts.py       # All schemas and system prompts for Gemini
│   │   ├── job_parser.py    # parse_job() — text or URL via Jina Reader
│   │   ├── resume_enricher.py
│   │   ├── skill_normalizer.py
│   │   └── ats_scorer.py    # 3-call pipeline orchestration
│   └── workers/
│       ├── celery_app.py    # Celery app configuration
│       └── tasks.py         # run_ats_pipeline Celery task
├── alembic/                 # DB migrations
├── tests/
│   ├── conftest.py          # SQLite test DB, AsyncClient fixtures
│   ├── test_routers/        # auth, jobs, scores router tests (mocked Gemini)
│   └── test_services/       # job_parser, ats_scorer unit tests
├── ui/
│   └── app.py               # Streamlit UI (calls FastAPI, polls /scores)
├── docker-compose.yml
├── Dockerfile               # multi-stage: base / api / worker / ui
└── env.example
```

---

## Security

- Passwords hashed with bcrypt (passlib)
- JWT tokens: HS256, 24h expiry, stored only in Streamlit session state
- API keys read from environment only — never logged or stored in DB
- All resume/job text sanitized before Gemini interpolation (system/user role separation)
- Pydantic v2 strict validation on all request bodies

---

## Roadmap

- [ ] S3 storage for resume files
- [ ] Redis-backed per-user rate limiting (10 scores/hour on free tier)
- [ ] Fly.io deployment config
- [ ] Resume version history
- [ ] Batch scoring (multiple resumes vs. one job)
- [ ] Webhook notifications when async score completes
