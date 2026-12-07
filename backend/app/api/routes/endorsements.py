from datetime import date
from decimal import Decimal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.models import (
    Business,
    EndorsementRequest,
    Equipment,
    Policy,
    PolicyClause,
    PolicyEquipment,
    PolicyVersion,
    User,
)
from app.services.endorsements import (
    EndorsementError,
    apply_approved_endorsement,
    create_endorsement,
    endorsement_payload,
    get_endorsement_for_user,
    get_policy_for_user,
    policy_snapshot,
    preview_endorsement,
    transition_endorsement,
)

router = APIRouter(tags=["endorsements"])


class EndorsementBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    modification_type: str = Field(min_length=1, max_length=40)
    requested_changes: dict
    reason: str = Field(min_length=1, max_length=2000)
    effective_date: date | None = None


class NoteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = Field(default="", max_length=2000)


class InformationBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=2000)

    @field_validator("message")
    @classmethod
    def require_nonblank_message(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Message cannot be blank")
        return normalized


class RejectionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=2000)

    @field_validator("reason")
    @classmethod
    def require_nonblank_reason(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Rejection reason cannot be blank")
        return normalized


class ApprovalBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: bool
    note: str = Field(default="", max_length=2000)


def _policy_response(db: Session, policy: Policy) -> dict:
    snapshot = policy_snapshot(db, policy)
    clauses = db.execute(select(PolicyClause).order_by(PolicyClause.clause_id)).scalars().all()
    versions = db.execute(
        select(PolicyVersion)
        .where(PolicyVersion.policy_id == policy.id)
        .order_by(PolicyVersion.version_number.desc())
    ).scalars().all()
    covered_equipment_ids = select(PolicyEquipment.equipment_id).where(PolicyEquipment.policy_id == policy.id)
    available_equipment = db.execute(
        select(Equipment)
        .where(Equipment.business_id == policy.business_id, ~Equipment.id.in_(covered_equipment_ids))
        .order_by(Equipment.description, Equipment.id)
    ).scalars().all()
    return {
        "id": str(policy.id),
        "policy_number": policy.policy_number,
        "status": policy.status,
        "start_date": policy.start_date.isoformat(),
        "end_date": policy.end_date.isoformat(),
        "premium_amount": str(policy.premium_amount),
        "annual_premium": str(policy.premium_amount),
        "coverage_limit": str(policy.coverage_limit),
        "sum_insured": str(policy.coverage_limit),
        "coverage_level": policy.coverage_level,
        "deductible_amount": str(policy.deductible_amount),
        "current_version": policy.current_version,
        "equipment": snapshot["equipment"],
        "available_equipment": [
            {"id": str(item.id), "category": item.category, "description": item.description, "serial_number": item.serial_number}
            for item in available_equipment
        ],
        "clauses": [
            {
                "clause_id": clause.clause_id,
                "category": clause.category,
                "title": clause.title,
                "summary": clause.summary,
                "source_reference": clause.source_reference,
                "is_fictional": clause.is_fictional,
            }
            for clause in clauses
        ],
        "versions": [_version_payload(version) for version in versions],
    }


def _version_payload(version: PolicyVersion) -> dict:
    return {
        "id": str(version.id),
        "policy_id": str(version.policy_id),
        "version_number": version.version_number,
        "endorsement_id": str(version.endorsement_id) if version.endorsement_id else None,
        "snapshot": version.policy_snapshot,
        "sum_insured": str(version.sum_insured),
        "coverage_level": version.coverage_level,
        "annual_premium": str(version.annual_premium),
        "effective_from": version.effective_from.isoformat(),
        "effective_until": version.effective_until.isoformat() if version.effective_until else None,
        "created_at": version.created_at.isoformat() if version.created_at else None,
    }


def _require_request(db: Session, request_id: uuid.UUID, user: User, *, lock: bool = False) -> EndorsementRequest:
    request = get_endorsement_for_user(db, request_id, user, lock=lock)
    if request is None:
        raise HTTPException(status_code=404, detail="Endorsement request not found")
    if user.role in {"OPS", "ADMIN"} and user.business_id:
        policy = db.get(Policy, request.policy_id)
        if policy is None or policy.business_id != user.business_id:
            raise HTTPException(status_code=404, detail="Endorsement request not found")
    return request


def _service_error(db: Session, exc: Exception) -> HTTPException:
    db.rollback()
    if isinstance(exc, EndorsementError):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, IntegrityError):
        return HTTPException(status_code=409, detail="An active endorsement already exists for this policy")
    return HTTPException(status_code=409, detail="Endorsement request could not be completed")


@router.get("/policies/{policy_id}")
def policy_details(
    policy_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    policy = get_policy_for_user(db, policy_id, user)
    if policy is None:
        raise HTTPException(status_code=404, detail="Policy not found")
    return _policy_response(db, policy)


@router.post("/policies/{policy_id}/endorsements/preview")
def endorsement_preview(
    policy_id: str,
    body: EndorsementBody,
    user: User = Depends(require_roles("POLICYHOLDER")),
    db: Session = Depends(get_db),
) -> dict:
    policy = get_policy_for_user(db, policy_id, user)
    if policy is None:
        raise HTTPException(status_code=404, detail="Policy not found")
    try:
        return preview_endorsement(db, policy, body.modification_type, body.requested_changes, body.effective_date)
    except (EndorsementError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/policies/{policy_id}/endorsements", status_code=status.HTTP_201_CREATED)
def create_policy_endorsement(
    policy_id: str,
    body: EndorsementBody,
    user: User = Depends(require_roles("POLICYHOLDER")),
    db: Session = Depends(get_db),
) -> dict:
    policy = get_policy_for_user(db, policy_id, user, lock=True)
    if policy is None:
        raise HTTPException(status_code=404, detail="Policy not found")
    try:
        request = create_endorsement(
            db, policy, user, body.modification_type, body.requested_changes, body.reason, body.effective_date
        )
        db.commit()
        db.refresh(request)
        return endorsement_payload(db, request)
    except (EndorsementError, ValueError, IntegrityError) as exc:
        raise _service_error(db, exc) from exc


@router.get("/endorsements/my-requests")
def my_endorsements(
    user: User = Depends(require_roles("POLICYHOLDER")),
    db: Session = Depends(get_db),
) -> list[dict]:
    requests = db.execute(
        select(EndorsementRequest)
        .where(EndorsementRequest.requested_by_user_id == user.id)
        .order_by(EndorsementRequest.created_at.desc())
    ).scalars().all()
    return [endorsement_payload(db, row) for row in requests]


@router.get("/endorsements/{endorsement_id}")
def endorsement_detail(
    endorsement_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return endorsement_payload(db, _require_request(db, endorsement_id, user))


@router.post("/endorsements/{endorsement_id}/submit")
def submit_endorsement(
    endorsement_id: uuid.UUID,
    body: NoteBody = NoteBody(),
    user: User = Depends(require_roles("POLICYHOLDER")),
    db: Session = Depends(get_db),
) -> dict:
    request = _require_request(db, endorsement_id, user, lock=True)
    try:
        transition_endorsement(db, request, user, "SUBMITTED", body.note or "Policyholder submitted the request")
        db.commit()
        db.refresh(request)
        return endorsement_payload(db, request)
    except (EndorsementError, IntegrityError) as exc:
        raise _service_error(db, exc) from exc


@router.post("/endorsements/{endorsement_id}/withdraw")
def withdraw_endorsement(
    endorsement_id: uuid.UUID,
    body: NoteBody,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    request = _require_request(db, endorsement_id, user, lock=True)
    if user.role == "POLICYHOLDER" and request.requested_by_user_id != user.id:
        raise HTTPException(status_code=404, detail="Endorsement request not found")
    if user.role not in {"POLICYHOLDER", "OPS", "ADMIN"}:
        raise HTTPException(status_code=403, detail="Role not permitted")
    try:
        transition_endorsement(db, request, user, "WITHDRAWN", body.note or "Request withdrawn")
        db.commit()
        db.refresh(request)
        return endorsement_payload(db, request)
    except (EndorsementError, IntegrityError) as exc:
        raise _service_error(db, exc) from exc


@router.post("/endorsements/{endorsement_id}/additional-information")
def customer_additional_information(
    endorsement_id: uuid.UUID,
    body: InformationBody,
    user: User = Depends(require_roles("POLICYHOLDER")),
    db: Session = Depends(get_db),
) -> dict:
    request = _require_request(db, endorsement_id, user, lock=True)
    if request.status != "ADDITIONAL_INFORMATION_REQUIRED":
        raise HTTPException(status_code=422, detail="This request is not waiting for customer information")
    try:
        request.customer_response = body.message.strip()
        transition_endorsement(
            db, request, user, "UNDER_REVIEW",
            f"Policyholder supplied additional information: {body.message.strip()}",
        )
        db.commit()
        db.refresh(request)
        return endorsement_payload(db, request)
    except (EndorsementError, IntegrityError) as exc:
        raise _service_error(db, exc) from exc


@router.get("/ops/endorsements")
def list_endorsements_for_ops(
    status_filter: str | None = Query(default=None, alias="status"),
    query: str | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    user: User = Depends(require_roles("OPS", "ADMIN")),
    db: Session = Depends(get_db),
) -> dict:
    statement = select(EndorsementRequest).join(Policy).join(
        User, User.id == EndorsementRequest.requested_by_user_id
    )
    summary_query = select(EndorsementRequest.status, func.count()).join(Policy)
    if user.business_id:
        statement = statement.where(Policy.business_id == user.business_id)
        summary_query = summary_query.where(Policy.business_id == user.business_id)
    if status_filter:
        statement = statement.where(EndorsementRequest.status == status_filter.strip().upper())
    if query and query.strip():
        term = f"%{query.strip()}%"
        statement = statement.where(or_(
            EndorsementRequest.endorsement_reference.ilike(term),
            Policy.policy_number.ilike(term),
            User.email.ilike(term),
        ))
    total = db.execute(select(func.count()).select_from(statement.subquery())).scalar_one()
    summary_rows = db.execute(
        summary_query.group_by(EndorsementRequest.status)
    ).all()
    summary = {row[0]: row[1] for row in summary_rows}
    rows = db.execute(
        statement.order_by(EndorsementRequest.created_at.desc())
        .offset(offset).limit(limit)
    ).scalars().all()
    return {
        "items": [endorsement_payload(db, row, include_events=False) for row in rows],
        "total": total,
        "offset": offset,
        "limit": limit,
        "summary": {
            "total": sum(summary.values()),
            "submitted": summary.get("SUBMITTED", 0),
            "under_review": summary.get("UNDER_REVIEW", 0),
            "additional_information_required": summary.get("ADDITIONAL_INFORMATION_REQUIRED", 0),
            "approved": summary.get("APPROVED", 0) + summary.get("APPLIED", 0),
            "rejected": summary.get("REJECTED", 0),
            "recent": [endorsement_payload(db, row, include_events=False) for row in rows[:5]],
        },
    }


@router.post("/ops/endorsements/{endorsement_id}/review")
def start_endorsement_review(
    endorsement_id: uuid.UUID,
    body: NoteBody,
    user: User = Depends(require_roles("OPS", "ADMIN")),
    db: Session = Depends(get_db),
) -> dict:
    request = _require_request(db, endorsement_id, user, lock=True)
    if user.business_id:
        policy = db.get(Policy, request.policy_id)
        if policy is None or policy.business_id != user.business_id:
            raise HTTPException(status_code=404, detail="Endorsement request not found")
    try:
        transition_endorsement(db, request, user, "UNDER_REVIEW", body.note or "Review started")
        request.reviewer_comments = body.note.strip() or None
        db.commit()
        db.refresh(request)
        return endorsement_payload(db, request)
    except (EndorsementError, IntegrityError) as exc:
        raise _service_error(db, exc) from exc


@router.post("/ops/endorsements/{endorsement_id}/request-information")
def request_endorsement_information(
    endorsement_id: uuid.UUID,
    body: InformationBody,
    user: User = Depends(require_roles("OPS", "ADMIN")),
    db: Session = Depends(get_db),
) -> dict:
    request = _require_request(db, endorsement_id, user, lock=True)
    try:
        request.additional_information = body.message.strip()
        request.assigned_reviewer_id = user.id
        transition_endorsement(db, request, user, "ADDITIONAL_INFORMATION_REQUIRED", body.message)
        db.commit()
        db.refresh(request)
        return endorsement_payload(db, request)
    except (EndorsementError, IntegrityError) as exc:
        raise _service_error(db, exc) from exc


@router.post("/ops/endorsements/{endorsement_id}/approve")
def approve_endorsement(
    endorsement_id: uuid.UUID,
    body: ApprovalBody,
    user: User = Depends(require_roles("OPS", "ADMIN")),
    db: Session = Depends(get_db),
) -> dict:
    if not body.confirm:
        raise HTTPException(status_code=422, detail="Explicit approval confirmation is required")
    request = _require_request(db, endorsement_id, user, lock=True)
    if user.business_id:
        policy = db.get(Policy, request.policy_id)
        if policy is None or policy.business_id != user.business_id:
            raise HTTPException(status_code=404, detail="Endorsement request not found")
    try:
        request.reviewer_comments = body.note.strip() or request.reviewer_comments
        apply_approved_endorsement(db, request, user)
        db.commit()
        db.refresh(request)
        return endorsement_payload(db, request)
    except (EndorsementError, ValueError, IntegrityError) as exc:
        raise _service_error(db, exc) from exc


@router.post("/ops/endorsements/{endorsement_id}/reject")
def reject_endorsement(
    endorsement_id: uuid.UUID,
    body: RejectionBody,
    user: User = Depends(require_roles("OPS", "ADMIN")),
    db: Session = Depends(get_db),
) -> dict:
    request = _require_request(db, endorsement_id, user, lock=True)
    try:
        request.rejection_reason = body.reason.strip()
        request.reviewer_comments = body.reason.strip()
        transition_endorsement(db, request, user, "REJECTED", body.reason)
        db.commit()
        db.refresh(request)
        return endorsement_payload(db, request)
    except (EndorsementError, IntegrityError) as exc:
        raise _service_error(db, exc) from exc


@router.get("/policies/{policy_id}/versions")
def list_policy_versions(
    policy_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    policy = get_policy_for_user(db, policy_id, user)
    if policy is None:
        raise HTTPException(status_code=404, detail="Policy not found")
    versions = db.execute(
        select(PolicyVersion)
        .where(PolicyVersion.policy_id == policy.id)
        .order_by(PolicyVersion.version_number.desc())
    ).scalars().all()
    return [_version_payload(version) for version in versions]


@router.get("/policies/{policy_id}/versions/{version_id}")
def get_policy_version(
    policy_id: str,
    version_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    policy = get_policy_for_user(db, policy_id, user)
    if policy is None:
        raise HTTPException(status_code=404, detail="Policy not found")
    version = db.execute(select(PolicyVersion).where(
        PolicyVersion.id == version_id, PolicyVersion.policy_id == policy.id
    )).scalar_one_or_none()
    if version is None:
        raise HTTPException(status_code=404, detail="Policy version not found")
    return _version_payload(version)

