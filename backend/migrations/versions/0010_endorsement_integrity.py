"""Tighten endorsement integrity for in-place installs.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-05
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0010"
down_revision: Union[str, None] = "0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE endorsement_requests ADD COLUMN IF NOT EXISTS customer_response TEXT")
    op.execute("ALTER TABLE endorsement_requests ALTER COLUMN status SET DEFAULT 'DRAFT'")
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_endorsements_one_active_per_policy
        ON endorsement_requests (policy_id)
        WHERE status IN ('DRAFT','SUBMITTED','UNDER_REVIEW','ADDITIONAL_INFORMATION_REQUIRED','APPROVED')
        """
    )
    op.execute(
        """
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_policies_coverage_level') THEN
            ALTER TABLE policies ADD CONSTRAINT ck_policies_coverage_level
              CHECK (coverage_level IN ('BASIC','STANDARD','COMPREHENSIVE'));
          END IF;
          IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_policy_equipment_sum_insured_nonneg') THEN
            ALTER TABLE policy_equipment ADD CONSTRAINT ck_policy_equipment_sum_insured_nonneg
              CHECK (sum_insured >= 0);
          END IF;
          IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_policy_equipment_age_nonneg') THEN
            ALTER TABLE policy_equipment ADD CONSTRAINT ck_policy_equipment_age_nonneg
              CHECK (age_years >= 0);
          END IF;
        END $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_policy_versions_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'policy versions are immutable';
        END;
        $$ LANGUAGE plpgsql;
        DROP TRIGGER IF EXISTS trg_policy_versions_immutable ON policy_versions;
        CREATE TRIGGER trg_policy_versions_immutable
        BEFORE UPDATE OR DELETE ON policy_versions
        FOR EACH ROW EXECUTE FUNCTION prevent_policy_versions_mutation();
        """
    )


def downgrade() -> None:
    # These safeguards are part of revision 0009 in a fresh install. This
    # revision also repairs databases that received an earlier in-progress 0009.
    # Leave the converged schema intact; revision 0009 owns its teardown.
    pass
