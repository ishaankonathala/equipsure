import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    BigInteger,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at_column, uuid_pk


class EndorsementRequest(Base):
    __tablename__ = "endorsement_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('DRAFT','SUBMITTED','UNDER_REVIEW',"
            "'ADDITIONAL_INFORMATION_REQUIRED','APPROVED','REJECTED','WITHDRAWN','APPLIED')",
            name="ck_endorsement_requests_status",
        ),
        CheckConstraint(
            "modification_type IN ('INCREASE_SUM_INSURED','DECREASE_SUM_INSURED',"
            "'UPGRADE_COVERAGE','DOWNGRADE_COVERAGE','UPDATE_EQUIPMENT',"
            "'ADD_EQUIPMENT','REMOVE_EQUIPMENT')",
            name="ck_endorsement_requests_type",
        ),
        CheckConstraint("original_premium >= 0", name="ck_endorsements_original_premium_nonneg"),
        CheckConstraint("indicative_revised_premium >= 0", name="ck_endorsements_indicative_nonneg"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    endorsement_reference: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    policy_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("policies.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    requested_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    assigned_reviewer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    modification_type: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, server_default="DRAFT", index=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    requested_changes: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    premium_inputs: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    current_policy_version: Mapped[int] = mapped_column(Integer, nullable=False)
    original_premium: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    indicative_revised_premium: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    final_revised_premium: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    premium_adjustment: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    reviewer_comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    additional_information: Mapped[str | None] = mapped_column(Text, nullable=True)
    customer_response: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = created_at_column()


class PolicyVersion(Base):
    __tablename__ = "policy_versions"
    __table_args__ = (
        UniqueConstraint("policy_id", "version_number", name="uq_policy_versions_policy_version"),
        CheckConstraint("version_number > 0", name="ck_policy_versions_number_positive"),
        CheckConstraint("sum_insured >= 0", name="ck_policy_versions_sum_insured_nonneg"),
        CheckConstraint("annual_premium >= 0", name="ck_policy_versions_premium_nonneg"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    policy_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("policies.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    endorsement_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("endorsement_requests.id", ondelete="RESTRICT"), nullable=True
    )
    policy_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    sum_insured: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    coverage_level: Mapped[str] = mapped_column(String(30), nullable=False)
    annual_premium: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    created_at: Mapped[datetime] = created_at_column()


class EndorsementEvent(Base):
    __tablename__ = "endorsement_events"
    __table_args__ = (
        CheckConstraint(
            "new_status IN ('DRAFT','SUBMITTED','UNDER_REVIEW',"
            "'ADDITIONAL_INFORMATION_REQUIRED','APPROVED','REJECTED','WITHDRAWN','APPLIED')",
            name="ck_endorsement_events_status",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    endorsement_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("endorsement_requests.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    previous_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    new_status: Mapped[str] = mapped_column(String(40), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = created_at_column()
