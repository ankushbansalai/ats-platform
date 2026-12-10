import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_user
from app.models.resume import Resume
from app.models.user import User
from app.schemas.resume import ResumeResponse
from app.services.resume_enricher import enrich_resume

router = APIRouter(prefix="/resumes", tags=["resumes"])


def _extract_pdf_text(data: bytes) -> str:
    from pypdf import PdfReader
    import io
    reader = PdfReader(io.BytesIO(data))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


@router.post("", response_model=ResumeResponse, status_code=status.HTTP_201_CREATED)
async def create_resume(
    file: UploadFile = File(None),
    text: str = Form(default=""),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if file:
        raw_bytes = await file.read()
        raw_text = _extract_pdf_text(raw_bytes)
    elif text:
        raw_text = text
    else:
        raise HTTPException(status_code=400, detail="Provide either file or text")

    if not raw_text.strip():
        raise HTTPException(status_code=422, detail="Could not extract text from resume")

    try:
        enriched_data = enrich_resume(raw_text)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Failed to enrich resume: {exc}")

    resume = Resume(
        user_id=current_user.id,
        raw_text=raw_text,
        enriched_data=enriched_data,
    )
    db.add(resume)
    await db.commit()
    await db.refresh(resume)
    return resume


@router.get("/{resume_id}", response_model=ResumeResponse)
async def get_resume(
    resume_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Resume).where(Resume.id == resume_id, Resume.user_id == current_user.id)
    )
    resume = result.scalar_one_or_none()
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")
    return resume
