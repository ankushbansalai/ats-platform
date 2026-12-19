from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers import auth, evals, jobs, prompts, resumes, scores


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield


app = FastAPI(title="ATS Platform API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(jobs.router)
app.include_router(resumes.router)
app.include_router(scores.router)
app.include_router(evals.router)
app.include_router(prompts.router)


@app.get("/health")
async def health():
    return {"status": "ok"}
