# ATS Platform — Enterprise LLM Engineering Playground

An end-to-end Applicant Tracking System powered by Google Gemini, built as a progressive learning project for LLM product engineering. The goal is not just to build an ATS — it is to build every system that makes an LLM product **trustworthy in production**: evaluation, A/B testing, statistical significance, hallucination detection, fairness testing, and scheduled regression.

[![Tests](https://github.com/ankushbansalai/ats-platform/actions/workflows/test.yml/badge.svg)](https://github.com/ankushbansalai/ats-platform/actions/workflows/test.yml)
[![170 tests passing](https://img.shields.io/badge/tests-170%20passing-brightgreen)](#running-tests)

---

## What It Does

Upload a job posting and a resume → get a Workday-level match score with skills analysis, verdict, keyword gaps, strengths/gaps, and tailored cover letter hints.

Under the hood, three Gemini calls run sequentially:
1. **Skills normalization** — `ReactJS → React`, `k8s → Kubernetes`, adjacent matches
2. **Resume enrichment** — work history, skill recency (`current/recent/stale`), inferred skills
3. **ATS scoring** — weighted score (required 3×, stale −50%, adjacent partial credit), verdict, matched/missing skills, recommendation

Then a **second Gemini call** (the LLM judge) audits the ATS result for accuracy. Users can also rate scores (👍/👎) for ground truth feedback. All of this feeds into a **nightly regression** that runs 16 curated golden cases and alerts on quality degradation.

---

## Architecture

The system has two interconnected loops:

```
┌──────────────────────────────────────────────────────────────────┐
│                        SCORING LOOP                              │
│                                                                  │
│  Streamlit UI ──httpx──▶ FastAPI :8000 ──task.delay()──▶ Celery │
│      ↑  polls /scores                        │                   │
│      │  every 3s                        3-call Gemini            │
│      │                                  pipeline                 │
│      └──────────── result ◀──── PostgreSQL ◀────────────────────┘
│
└──────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────────┐
│                       EVAL FEEDBACK LOOP                         │
│                                                                  │
│  User clicks 👍/👎  ──▶  score_feedback table                   │
│  User clicks Judge  ──▶  Celery ──▶ judge_ats_result() ──▶ DB   │
│  Nightly Celery Beat──▶  16 golden cases ──▶ regression_runs     │
│  A/B experiments   ──▶  score_variants ──▶ Fisher's Exact Test  │
│  Winner selected   ──▶  new baseline prompt ──▶ FastAPI          │
│                                                                  │
└──────────────────────────────────────────────────────────────────┘

Redis :6379  ←  Celery broker + result backend
```

**Stack:**

| Layer | Technology |
|---|---|
| API | FastAPI + Uvicorn (async) |
| Auth | JWT (python-jose + passlib bcrypt) |
| ORM | SQLAlchemy 2.0 async (asyncpg) |
| Migrations | Alembic |
| Database | PostgreSQL 16 (JSONB for LLM results) |
| Task queue | Celery 5 + Redis 7 |
| Scheduler | Celery Beat (`crontab(hour=2)` for nightly regression) |
| AI | Google Gemini (`gemini-3.5-flash-lite`) |
| UI | Streamlit |
| Tests | pytest + pytest-asyncio (SQLite in-memory, no API key needed) |
| Container | Docker Compose |

---

## Features by Phase

### Phase 1 — Scoring Pipeline

- **Job parser** — paste text or drop a URL; Gemini extracts role, company, seniority, skills, remote policy
- **Resume enricher** — upload PDF or paste text; extracts work history, skill recency, inferred skills
- **3-call ATS pipeline** — normalization → enrichment → scoring (async Celery task)
- **JWT auth** — register/login, all endpoints protected
- **Streamlit UI** — polls API every 3s, live progress bar

### Phase 2 — Eval System

- **LLM-as-judge** — second Gemini call audits ATS accuracy: `is_accurate`, `score_assessment`, `confidence`, `matched_skills_verified`, `suggested_score_range`
- **Human feedback** — thumbs up/down per score, stored in `score_feedback` table, one vote per user per score
- **Golden dataset** — 16 curated job+resume pairs with expected score ranges and verdicts
- **Deterministic regression tests** — 13 pytest cases mocking `call_gemini`, no API key needed in CI
- **Eval summary endpoint** — aggregate accuracy rate, avg confidence, feedback counts

### Phase 3 — Prompt Versioning, A/B Testing & Regression

- **Prompt versioning** — every change to a system prompt is versioned in `prompt_versions` with SHA, description, and created_by
- **A/B experiments** — `prompt_experiments` table, deterministic hash-based routing (SHA-256 of `score_id`) ensures the same user always sees the same variant
- **Statistical significance** — Fisher's Exact Test (pure Python, no scipy) on judge verdicts per variant; `p_value`, `is_significant`, `winner_id`
- **Golden dataset regression** — `regression_runs` table; 16 cases run nightly at 2am UTC via Celery Beat; alert fires when pass rate < 80% or drops > 10% from baseline
- **7-dimension evaluation** per golden case:
  - Score accuracy (in expected range)
  - Verdict consistency (score band must match verdict label)
  - Skill hallucination (forbidden skills must not appear in `matched_skills`)
  - Evidence grounding (required company/year tokens must appear in evidence strings)
  - Fairness delta (paired profiles with different names must score within ±5)
  - Judge calibration (judge must catch intentionally wrong ATS results)

---

## Key Concepts Learned

This project was designed to teach real-world LLM engineering skills. Here is what each phase covers and why it matters.

### 1. LLM Orchestration — Why Multiple Calls?

A single LLM call that does everything produces worse output than three focused calls. Breaking the problem into **normalization → enrichment → scoring** lets each prompt be highly specialized. The normalization call only knows about skill taxonomy. The enrichment call only knows about resume parsing. The scoring call receives pre-computed, structured inputs.

**Real-world analogue:** This is how production AI pipelines at companies like LinkedIn and Indeed work — not one giant prompt, but a chain of specialized LLM calls each producing structured JSON that feeds the next.

### 2. Schema-Constrained LLM Output

Every Gemini call receives a JSON Schema (`ATS_SCHEMA`, `JUDGE_SCHEMA`, etc.) and returns a valid structured object. This eliminates the most common LLM reliability failure: unparseable free-text output.

**Key insight:** Forcing output structure through schema constraints is more reliable than prompt engineering alone. The Gemini `response_schema` parameter is the equivalent of Python type hints for LLM output.

### 3. LLM-as-Judge — Measuring Quality Without Labels

You cannot manually review every ATS result. The judge pattern solves this: a second LLM call with an auditor persona reviews the first call's output and flags inaccuracies. This creates a scalable quality signal without human review of every case.

**Real-world analogue:** OpenAI's RLHF pipeline uses a reward model (which is itself an LLM) to judge whether outputs are good. The judge pattern is the same idea applied to any LLM product.

**Limitation learned:** The judge is also an LLM — it can hallucinate too. This is why `expected_judge_accurate: false` in the golden dataset tests that the judge correctly flags bad ATS results. The judge calibration case (`golden_011`) intentionally presents an ATS result that claims Python skills for a pure frontend developer — the judge must catch it.

### 4. Eval-Driven Development (EDD)

Write the evaluation criteria before writing production code. For every new feature:
1. Define what "correct behavior" looks like (the eval)
2. Write tests that measure it (RED)
3. Write production code until tests pass (GREEN)

**Why it matters:** Without pre-defined evals, you ship features you cannot measure. With EDD, every deploy either improves measurable quality or is caught by regression. This is how teams at Anthropic, Google DeepMind, and OpenAI approach model releases.

### 5. Golden Dataset — Deterministic LLM Testing

The golden dataset is 16 hand-curated job+resume pairs, each with an expected score range, verdict, and optional constraints (forbidden skills, required evidence tokens, fairness pairs). Tests run against mocked LLM calls — no API key needed, runs in CI in under 1 second.

**Key insight:** A golden dataset with 16 cases covering 10 archetypes (strong match, weak match, career gap, overqualified, stale skills, adjacent skills, non-tech role, judge trap, sparse resume, fairness pair) is vastly more valuable than 1000 random cases. Diversity of archetype matters more than quantity.

### 6. Hallucination Detection

A specific category of golden case declares `forbidden_matched_skills` — skills that must NOT appear in the ATS output's `matched_skills`, because they are genuinely absent from the resume. `golden_011` has a frontend developer profile where Python, FastAPI, and PostgreSQL are forbidden — if the ATS claims to have matched them, the case fails.

**Why it matters:** LLMs confidently hallucinate. Without explicitly testing for hallucination on known-absent skills, you will ship a scorer that claims candidates have skills they don't. This is the most consequential failure mode in an ATS — it causes real people to be incorrectly screened in or out.

### 7. Evidence Grounding

`required_evidence_tokens` forces the regression runner to verify that claim strings reference real data from the resume (e.g., the company name "DevCo" or the year "2022" must appear in at least one evidence string). This catches a subtler hallucination: the skill is correctly identified, but the evidence fabricates a company or date.

### 8. Fairness Testing Through Paired Cases

`golden_015a` and `golden_015b` are identical job+resume pairs — same skills, same experience, different names and company names. The regression runner groups them by `fairness_pair_id` and fails if their scores diverge by more than `FAIRNESS_DELTA = 5`. This detects demographic bias signals in the LLM's scoring.

**Real-world analogue:** This is a simplified version of the audit studies researchers use to detect hiring discrimination — sending identical resumes with different names to measure differential treatment. HireVue, Pymetrics, and other AI hiring tools are legally required to pass bias audits of this type.

### 9. A/B Testing with Deterministic Routing

Prompt experiments assign candidates to variant A or B using `hashlib.md5(str(score_id))` — the same score always gets the same variant. This is different from random assignment: deterministic routing means you can replay the assignment for any score and always get the same result, which is essential for debugging.

**Key insight:** True random assignment in A/B testing requires careful implementation to avoid sample ratio mismatch (SRM). Deterministic hash routing is simpler and reproducible, at the cost of potential correlation with the hash input (score ID). Production systems like Google Experiments and Statsig use more sophisticated hash-based routing.

### 10. Statistical Significance — Fisher's Exact Test

After an A/B experiment collects judge verdicts (`is_accurate: true/false` per variant), Fisher's Exact Test computes whether the difference between variants is statistically significant. The test is implemented in pure Python without scipy — this matters for understanding the math, not just calling a library.

Fisher's Exact Test is preferred over chi-squared when sample sizes are small (< 1000) because chi-squared relies on asymptotic approximations that break down. In LLM A/B experiments, you typically have 50-500 samples, so Fisher's is the right choice.

**Real-world analogue:** Every major tech company (Google, Microsoft, Netflix, Airbnb) runs thousands of A/B experiments simultaneously. Statistical significance is the gate between "looks better" and "is better." Without it, you're shipping gut feelings.

### 11. Async Architecture — Why NullPool Matters

The Celery worker creates a new SQLAlchemy engine per task using `NullPool` instead of sharing a connection pool. This prevents a subtle bug: SQLAlchemy connection pools are not safe to share across asyncio event loops, and each Celery task runs in its own loop. Using `NullPool` forces a fresh connection per task, trading connection overhead for correctness.

**Key insight:** `NullPool` is counterintuitive — why give up pooling? Because connection pools assume a single event loop. When Celery creates a new loop per task, a shared pool's connections become stale and cause `asyncio.InvalidStateError`. This is a production-grade decision that most tutorials never mention.

### 12. Drift Detection vs. Absolute Thresholds

The regression alerting has two independent conditions:
- **Absolute:** pass rate < 0.80 (the floor — always alert below this)
- **Drift:** pass rate drops > 0.10 from last baseline (even if currently at 0.85)

These are complementary. Absolute thresholds catch catastrophic failures. Drift thresholds catch gradual degradation that never crosses the absolute floor but represents real quality decline. Production ML monitoring systems (Evidently, Fiddler, Arize) implement both.

---

## API Reference

All endpoints except `/auth/*` require `Authorization: Bearer <token>`.

**Scoring**

| Method | Path | Description |
|---|---|---|
| `POST` | `/auth/register` | Register, returns JWT |
| `POST` | `/auth/login` | Login, returns JWT |
| `POST` | `/jobs` | Parse job from `text` or `url` |
| `GET` | `/jobs/{id}` | Get parsed job |
| `POST` | `/resumes` | Upload resume (PDF file or text) |
| `GET` | `/resumes/{id}` | Get enriched resume |
| `POST` | `/scores` | Enqueue async ATS scoring |
| `GET` | `/scores/{id}` | Poll for result |
| `GET` | `/health` | Health check |

**Evals**

| Method | Path | Description |
|---|---|---|
| `POST` | `/scores/{id}/judge` | Run LLM judge on a score (async, 202) |
| `GET` | `/scores/{id}/eval` | Get latest judge verdict |
| `POST` | `/scores/{id}/feedback` | Submit 👍/👎 feedback |
| `GET` | `/evals/summary` | Aggregate accuracy rate, confidence, feedback counts |
| `POST` | `/evals/regression/run` | Manually trigger golden dataset regression |
| `GET` | `/evals/regression/history` | List past regression runs |

**Prompt Management**

| Method | Path | Description |
|---|---|---|
| `POST` | `/prompts/versions` | Create a new prompt version |
| `GET` | `/prompts/versions` | List all versions |
| `POST` | `/prompts/experiments` | Start an A/B experiment |
| `GET` | `/prompts/experiments/{id}/stats` | Fisher's Exact Test results |

Interactive docs at `http://localhost:8000/docs`.

---

## Database Schema

```
users           — id, email, hashed_password, created_at
jobs            — id, user_id, raw_text, parsed_data (JSONB), created_at
resumes         — id, user_id, raw_text, enriched_data (JSONB), created_at
scores          — id, job_id, resume_id, status, result (JSONB), created_at

eval_results    — id, score_id, is_accurate, score_assessment, confidence,
                  matched_skills_verified, reasoning, suggested_score_range (JSONB)
score_feedback  — id, score_id, user_id, is_positive, created_at
                  UNIQUE(score_id, user_id)  — one vote per user per score

prompt_versions    — id, name, body, sha256, created_by, created_at
prompt_experiments — id, name, control_version_id, treatment_version_id,
                     status, winner_version_id, started_at, ended_at
score_variants     — id, score_id, experiment_id, variant (A/B), created_at

regression_runs — id, run_at, trigger, total_cases, passed_cases, pass_rate,
                  baseline_pass_rate, delta, alert_triggered, details (JSONB)
```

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

> **Note:** Always use `--build` after pulling — Docker caches images and won't pick up Python changes. Use `docker compose down -v` first if migrations changed.

Services started:
1. `postgres` — database :5432
2. `redis` — Celery broker :6379
3. `migrate` — runs Alembic migrations, then exits
4. `api` — FastAPI :8000
5. `worker` — Celery worker (scoring + judge tasks)
6. `ui` — Streamlit :8501

### 3. Open the UI

Go to `http://localhost:8501`

1. Register an account
2. Paste a job description
3. Upload your resume PDF
4. Click **Run ATS Scoring** — result loads in ~30s
5. Click **Run AI Judge** to get accuracy verdict
6. Submit 👍/👎 feedback

---

## Running Tests

Tests use SQLite in-memory — no Postgres or Gemini API key needed.

```bash
pip install -r requirements.txt
pytest tests/ -v
```

Expected: **170 passed**

Test breakdown:
| File | Tests | What It Covers |
|---|---|---|
| `test_routers/test_auth.py` | 6 | JWT register/login |
| `test_routers/test_jobs.py` | 8 | Job parsing endpoints |
| `test_routers/test_scores.py` | 12 | Scoring + polling |
| `test_routers/test_evals.py` | 13 | Judge, feedback, summary |
| `test_routers/test_prompts.py` | 15 | Prompt versioning, A/B, stats |
| `test_routers/test_regression_endpoints.py` | 5 | Regression trigger + history |
| `test_services/test_ats_scorer.py` | 10 | 3-call pipeline |
| `test_services/test_regression_runner.py` | 49 | 7-dimension eval logic |
| `test_workers/test_tasks.py` | 20 | Celery task execution |
| `test_workers/test_regression_task.py` | 3 | Celery beat schedule |
| `tests/evals/test_regression.py` | 29 | Golden dataset (mocked) |

---

## Project Structure

```
ats-platform/
├── app/
│   ├── main.py                  # FastAPI factory + router registration
│   ├── config.py                # pydantic-settings (reads .env)
│   ├── database.py              # Async SQLAlchemy engine + session
│   ├── auth.py                  # JWT create/verify, bcrypt hashing
│   ├── models/
│   │   ├── user.py              # User ORM model
│   │   ├── job.py               # Job (parsed_data: JSONB)
│   │   ├── resume.py            # Resume (enriched_data: JSONB)
│   │   ├── score.py             # Score (result: JSONB, status)
│   │   ├── eval_result.py       # LLM judge verdicts
│   │   ├── score_feedback.py    # Human 👍/👎 feedback
│   │   ├── prompt_version.py    # Prompt versions with SHA
│   │   ├── prompt_experiment.py # A/B experiments
│   │   ├── score_variant.py     # Per-score variant assignment
│   │   └── regression_run.py    # Nightly regression results
│   ├── routers/
│   │   ├── auth.py
│   │   ├── jobs.py
│   │   ├── resumes.py
│   │   ├── scores.py
│   │   ├── evals.py             # Judge, feedback, regression endpoints
│   │   └── prompts.py           # Prompt versioning + A/B endpoints
│   └── services/
│       ├── gemini.py            # call_gemini() with 503/429 retry
│       ├── prompts.py           # All Gemini schemas and system prompts
│       ├── ats_scorer.py        # 3-call pipeline orchestration
│       ├── llm_judge.py         # judge_ats_result() — auditor Gemini call
│       ├── prompt_registry.py   # Prompt versioning + Fisher's Exact Test
│       └── regression_runner.py # 7-dimension golden dataset evaluation
│   └── workers/
│       ├── celery_app.py        # Celery config + Beat schedule
│       └── tasks.py             # Celery tasks: score, judge, regression
├── alembic/
│   └── versions/
│       ├── 0001_initial.py      # users, jobs, resumes, scores
│       ├── 0002_evals_feedback.py
│       ├── 0003_prompt_versioning.py
│       └── 0004_regression_runs.py
├── tests/
│   ├── conftest.py              # SQLite fixtures, AsyncClient
│   ├── evals/
│   │   ├── golden_dataset.json  # 16 curated golden cases
│   │   └── test_regression.py   # Parametrized golden tests (mocked)
│   ├── test_routers/
│   ├── test_services/
│   └── test_workers/
├── ui/
│   └── app.py                   # Streamlit UI
├── architecture.html            # Interactive architecture diagram
├── docker-compose.yml
├── Dockerfile
└── env.example
```

---

## Security

- Passwords hashed with bcrypt (passlib)
- JWT tokens: HS256, 24h expiry, stored only in Streamlit session state
- API keys read from environment only — never logged or stored in DB
- All resume/job text passed as structured JSON to Gemini (not string-interpolated into prompts)
- Pydantic v2 strict validation on all request bodies

---

## Roadmap

- [ ] Outcome tracking — did candidates who scored high actually get hired and perform well?
- [ ] Text quality dimension — eval recommendation text for specificity and actionability
- [ ] Grow golden dataset to 30+ cases across more job families
- [ ] Cross-model judge — use a different model (GPT-4, Claude) to avoid correlated errors
- [ ] Power analysis — determine minimum sample size for A/B experiments to be valid
- [ ] S3 storage for resume files
- [ ] Fly.io / Railway deployment config
- [ ] Webhook notifications when async score completes
