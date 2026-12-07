"""Add policy endorsements and immutable policy version history.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-05
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0009"
down_revision: Union[str, None] = "0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "policies",
        sa.Column("coverage_level", sa.String(30), server_default="BASIC", nullable=False),
    )
    op.add_column(
        "policies",
        sa.Column("current_version", sa.Integer(), server_default="1", nullable=False),
    )
    op.create_check_constraint(
        "ck_policies_coverage_level", "policies", "coverage_level IN ('BASIC','STANDARD','COMPREHENSIVE')"
    )
    op.add_column(
        "policy_equipment",
        sa.Column("sum_insured", sa.Numeric(12, 2), server_default="0", nullable=False),
    )
    op.add_column(
        "policy_equipment",
        sa.Column("age_years", sa.Integer(), server_default="0", nullable=False),
    )
    op.execute(
        """
        WITH shares AS (
            SELECT pe.policy_id, pe.equipment_id,
                   p.coverage_limit / count(*) OVER (PARTITION BY pe.policy_id) AS share
            FROM policy_equipment pe JOIN policies p ON p.id = pe.policy_id
        )
        UPDATE policy_equipment pe
        SET sum_insured = round(shares.share, 2)
        FROM shares
        WHERE pe.policy_id = shares.policy_id AND pe.equipment_id = shares.equipment_id
        """
    )
    op.create_check_constraint(
        "ck_policy_equipment_sum_insured_nonneg", "policy_equipment", "sum_insured >= 0"
    )
    op.create_check_constraint(
        "ck_policy_equipment_age_nonneg", "policy_equipment", "age_years >= 0"
    )

    op.create_table(
        "endorsement_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("endorsement_reference", sa.String(30), nullable=False),
        sa.Column("policy_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("requested_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assigned_reviewer_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("modification_type", sa.String(40), nullable=False),
        sa.Column("status", sa.String(40), server_default="DRAFT", nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("requested_changes", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("premium_inputs", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("current_policy_version", sa.Integer(), nullable=False),
        sa.Column("original_premium", sa.Numeric(12, 2), nullable=False),
        sa.Column("indicative_revised_premium", sa.Numeric(12, 2), nullable=False),
        sa.Column("final_revised_premium", sa.Numeric(12, 2), nullable=True),
        sa.Column("premium_adjustment", sa.Numeric(12, 2), nullable=True),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("reviewer_comments", sa.Text(), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("additional_information", sa.Text(), nullable=True),
        sa.Column("customer_response", sa.Text(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('DRAFT','SUBMITTED','UNDER_REVIEW','ADDITIONAL_INFORMATION_REQUIRED','APPROVED','REJECTED','WITHDRAWN','APPLIED')",
            name="ck_endorsement_requests_status",
        ),
        sa.CheckConstraint(
            "modification_type IN ('INCREASE_SUM_INSURED','DECREASE_SUM_INSURED','UPGRADE_COVERAGE','DOWNGRADE_COVERAGE','UPDATE_EQUIPMENT','ADD_EQUIPMENT','REMOVE_EQUIPMENT')",
            name="ck_endorsement_requests_type",
        ),
        sa.CheckConstraint("original_premium >= 0", name="ck_endorsements_original_premium_nonneg"),
        sa.CheckConstraint("indicative_revised_premium >= 0", name="ck_endorsements_indicative_nonneg"),
        sa.ForeignKeyConstraint(["policy_id"], ["policies.id"], name="fk_endorsements_policy", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["requested_by_user_id"], ["users.id"], name="fk_endorsements_requester", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["assigned_reviewer_id"], ["users.id"], name="fk_endorsements_reviewer", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("endorsement_reference", name="uq_endorsement_reference"),
    )
    op.create_index("ix_endorsement_requests_policy_id", "endorsement_requests", ["policy_id"])
    op.create_index("ix_endorsement_requests_requested_by_user_id", "endorsement_requests", ["requested_by_user_id"])
    op.create_index("ix_endorsement_requests_status", "endorsement_requests", ["status"])
    op.create_index(
        "uq_endorsements_one_active_per_policy",
        "endorsement_requests",
        ["policy_id"],
        unique=True,
        postgresql_where=sa.text(
            "status IN ('DRAFT','SUBMITTED','UNDER_REVIEW','ADDITIONAL_INFORMATION_REQUIRED','APPROVED')"
        ),
    )

    op.create_table(
        "policy_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("policy_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("endorsement_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("policy_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("sum_insured", sa.Numeric(12, 2), nullable=False),
        sa.Column("coverage_level", sa.String(30), nullable=False),
        sa.Column("annual_premium", sa.Numeric(12, 2), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_until", sa.Date(), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("version_number > 0", name="ck_policy_versions_number_positive"),
        sa.CheckConstraint("sum_insured >= 0", name="ck_policy_versions_sum_insured_nonneg"),
        sa.CheckConstraint("annual_premium >= 0", name="ck_policy_versions_premium_nonneg"),
        sa.ForeignKeyConstraint(["policy_id"], ["policies.id"], name="fk_policy_versions_policy", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["endorsement_id"], ["endorsement_requests.id"], name="fk_policy_versions_endorsement", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], name="fk_policy_versions_creator", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("policy_id", "version_number", name="uq_policy_versions_policy_version"),
    )
    op.create_index("ix_policy_versions_policy_id", "policy_versions", ["policy_id"])
    op.execute(
        """
        INSERT INTO policy_versions
            (id, policy_id, version_number, endorsement_id, policy_snapshot,
             sum_insured, coverage_level, annual_premium, effective_from, effective_until)
        SELECT gen_random_uuid(), p.id, 1, NULL,
               jsonb_build_object(
                   'policy_number', p.policy_number, 'status', p.status,
                   'start_date', p.start_date::text, 'end_date', p.end_date::text,
                   'sum_insured', p.coverage_limit::text,
                   'coverage_level', p.coverage_level,
                   'annual_premium', p.premium_amount::text,
                   'deductible_amount', p.deductible_amount::text,
                   'equipment', COALESCE(jsonb_agg(jsonb_build_object(
                       'id', e.id::text, 'category', e.category,
                       'description', e.description, 'serial_number', e.serial_number,
                       'purchase_date', e.purchase_date::text,
                       'sum_insured', pe.sum_insured::text, 'age_years', pe.age_years
                   )) FILTER (WHERE e.id IS NOT NULL), '[]'::jsonb)
               ),
               p.coverage_limit, p.coverage_level, p.premium_amount,
               p.start_date, NULL
        FROM policies p
        LEFT JOIN policy_equipment pe ON pe.policy_id = p.id
        LEFT JOIN equipment e ON e.id = pe.equipment_id
        GROUP BY p.id
        """
    )
    op.execute(
        """
        CREATE FUNCTION prevent_policy_versions_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'policy versions are immutable';
        END;
        $$ LANGUAGE plpgsql;
        CREATE TRIGGER trg_policy_versions_immutable
        BEFORE UPDATE OR DELETE ON policy_versions
        FOR EACH ROW EXECUTE FUNCTION prevent_policy_versions_mutation();
        """
    )

    op.create_table(
        "endorsement_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("endorsement_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("previous_status", sa.String(40), nullable=True),
        sa.Column("new_status", sa.String(40), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "new_status IN ('DRAFT','SUBMITTED','UNDER_REVIEW','ADDITIONAL_INFORMATION_REQUIRED','APPROVED','REJECTED','WITHDRAWN','APPLIED')",
            name="ck_endorsement_events_status",
        ),
        sa.ForeignKeyConstraint(["endorsement_id"], ["endorsement_requests.id"], name="fk_endorsement_events_request", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], name="fk_endorsement_events_actor", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_endorsement_events_endorsement_id", "endorsement_events", ["endorsement_id"])
    op.execute(
        """
        CREATE FUNCTION prevent_endorsement_events_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'endorsement events are append-only';
        END;
        $$ LANGUAGE plpgsql;
        CREATE TRIGGER trg_endorsement_events_append_only
        BEFORE UPDATE OR DELETE ON endorsement_events
        FOR EACH ROW EXECUTE FUNCTION prevent_endorsement_events_mutation();
        """
    )

    op.add_column("notifications", sa.Column("endorsement_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_notifications_endorsement_id_endorsement_requests",
        "notifications", "endorsement_requests", ["endorsement_id"], ["id"], ondelete="RESTRICT"
    )
    op.create_index("ix_notifications_endorsement_id", "notifications", ["endorsement_id"])
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint(
        "ck_notifications_kind", "notifications",
        "kind IN ('CLAIM_STATUS_CHANGED', 'ENDORSEMENT_STATUS_CHANGED')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", "kind IN ('CLAIM_STATUS_CHANGED')")
    op.drop_index("ix_notifications_endorsement_id", table_name="notifications")
    op.drop_constraint("fk_notifications_endorsement_id_endorsement_requests", "notifications", type_="foreignkey")
    op.drop_column("notifications", "endorsement_id")
    op.execute("DROP TRIGGER IF EXISTS trg_endorsement_events_append_only ON endorsement_events")
    op.execute("DROP FUNCTION IF EXISTS prevent_endorsement_events_mutation()")
    op.drop_index("ix_endorsement_events_endorsement_id", table_name="endorsement_events")
    op.drop_table("endorsement_events")
    op.execute("DROP TRIGGER IF EXISTS trg_policy_versions_immutable ON policy_versions")
    op.execute("DROP FUNCTION IF EXISTS prevent_policy_versions_mutation()")
    op.drop_index("ix_policy_versions_policy_id", table_name="policy_versions")
    op.drop_table("policy_versions")
    op.drop_index("ix_endorsement_requests_status", table_name="endorsement_requests")
    op.drop_index("uq_endorsements_one_active_per_policy", table_name="endorsement_requests")
    op.drop_index("ix_endorsement_requests_requested_by_user_id", table_name="endorsement_requests")
    op.drop_index("ix_endorsement_requests_policy_id", table_name="endorsement_requests")
    op.drop_table("endorsement_requests")
    op.drop_constraint("ck_policy_equipment_age_nonneg", "policy_equipment", type_="check")
    op.drop_constraint("ck_policy_equipment_sum_insured_nonneg", "policy_equipment", type_="check")
    op.drop_column("policy_equipment", "age_years")
    op.drop_column("policy_equipment", "sum_insured")
    op.drop_column("policies", "current_version")
    op.drop_constraint("ck_policies_coverage_level", "policies", type_="check")
    op.drop_column("policies", "coverage_level")
