from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models import PolicyClause, User

router = APIRouter(tags=["clauses"])


class ClauseItem(BaseModel):
    clause_id: str
    category: str
    title: str
    summary: str
    source_reference: str
    is_fictional: bool


@router.get("", response_model=list[ClauseItem])
@router.get("/", response_model=list[ClauseItem], include_in_schema=False)
def list_clauses(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    clauses = db.execute(
        select(PolicyClause).order_by(PolicyClause.clause_id.asc())
    ).scalars().all()
    return [
        {
            "clause_id": c.clause_id,
            "category": c.category,
            "title": c.title,
            "summary": c.summary,
            "source_reference": c.source_reference,
            "is_fictional": c.is_fictional,
        }
        for c in clauses
    ]

