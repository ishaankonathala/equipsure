from datetime import date
from decimal import Decimal
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.database import get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.main import app
from app.models import EndorsementEvent, Notification, PolicyEquipment, PolicyVersion, User


@pytest.fixture
def client(session):
    def override_get_db():
        yield session
    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def _token(user: User) -> str:
    return create_access_token(
        user_id=str(user.id), role=user.role,
        business_id=str(user.business_id) if user.business_id else None,
    )


def test_endorsement_preview_reuses_existing_pricing_and_prorates(policyholder_user, policy, equipment, session, client):
    session.add(PolicyEquipment(policy_id=policy.id, equipment_id=equipment.id, sum_insured=policy.coverage_limit, age_years=0))
    response = client.post(
        f"/api/policies/{policy.id}/endorsements/preview",
        headers={"Authorization": f"Bearer {_token(policyholder_user)}"},
        json={
            "modification_type": "INCREASE_SUM_INSURED",
            "requested_changes": {"sum_insured": "75000.00"},
            "effective_date": "2026-12-05",
            "reason": "Testing preview",
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["current_annual_premium"] == "100.00"
    assert Decimal(data["revised_annual_premium"]) > Decimal("0")
    assert data["indicative_only"] is True
    assert data["proration_method"] == "REMAINING_DAYS"
    assert Decimal(data["estimated_endorsement_adjustment"]) < Decimal(data["annual_premium_difference"])


def test_endorsement_approval_applies_version_and_keeps_snapshot(session, client, business, policyholder_user, policy, equipment):
    session.add(PolicyEquipment(policy_id=policy.id, equipment_id=equipment.id, sum_insured=policy.coverage_limit, age_years=1))
    ops = User(
        id=uuid.uuid4(), email="endorsement.ops@example.com", password_hash=hash_password("test-password"),
        full_name="Endorsement Ops", role="OPS", business_id=None, is_active=True,
    )
    session.add(ops)
    session.flush()
    owner_headers = {"Authorization": f"Bearer {_token(policyholder_user)}"}
    ops_headers = {"Authorization": f"Bearer {_token(ops)}"}

    created = client.post(
        f"/api/policies/{policy.id}/endorsements",
        headers=owner_headers,
        json={
            "modification_type": "INCREASE_SUM_INSURED",
            "requested_changes": {"sum_insured": "75000.00"},
            "reason": "Replacement equipment has a higher value",
            "effective_date": date.today().isoformat(),
        },
    )
    assert created.status_code == 201, created.text
    request = created.json()
    assert request["status"] == "DRAFT"

    submitted = client.post(
        f"/api/endorsements/{request['id']}/submit", headers=owner_headers,
        json={"note": "Confirmed"},
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["status"] == "SUBMITTED"

    reviewed = client.post(
        f"/api/ops/endorsements/{request['id']}/review", headers=ops_headers,
        json={"note": "Review started"},
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["status"] == "UNDER_REVIEW"

    approved = client.post(
        f"/api/ops/endorsements/{request['id']}/approve", headers=ops_headers,
        json={"confirm": True, "note": "Verified and approved"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPLIED"
    assert approved.json()["final_revised_premium"] is not None

    session.refresh(policy)
    assert policy.coverage_limit == Decimal("75000.00")
    assert policy.current_version == 2
    versions = session.execute(
        select(PolicyVersion).where(PolicyVersion.policy_id == policy.id).order_by(PolicyVersion.version_number)
    ).scalars().all()
    assert [version.version_number for version in versions] == [1, 2]
    assert versions[0].policy_snapshot["sum_insured"] == "50000.00"
    assert versions[1].policy_snapshot["sum_insured"] == "75000.00"
    events = session.execute(
        select(EndorsementEvent).where(EndorsementEvent.endorsement_id == uuid.UUID(request["id"]))
    ).scalars().all()
    assert [event.new_status for event in events] == ["DRAFT", "SUBMITTED", "UNDER_REVIEW", "APPROVED", "APPLIED"]
    assert session.execute(
        select(Notification).where(Notification.endorsement_id == uuid.UUID(request["id"]))
    ).scalars().all()


def test_policyholder_cannot_access_another_business_endorsement(session, client, business, policy, equipment, policyholder_user):
    from app.models import Business

    other_business = Business(id=uuid.uuid4(), name="Other Business")
    session.add(other_business)
    other_owner = User(
        id=uuid.uuid4(), email="other.owner@example.com", password_hash=hash_password("test-password"),
        full_name="Other Owner", role="POLICYHOLDER", business_id=other_business.id, is_active=True,
    )
    session.add(other_owner)
    session.add(PolicyEquipment(policy_id=policy.id, equipment_id=equipment.id, sum_insured=policy.coverage_limit, age_years=0))
    session.flush()
    created = client.post(
        f"/api/policies/{policy.id}/endorsements",
        headers={"Authorization": f"Bearer {_token(policyholder_user)}"},
        json={"modification_type": "UPGRADE_COVERAGE", "requested_changes": {"coverage_level": "STANDARD"}, "reason": "Need improved cover"},
    )
    assert created.status_code == 201, created.text
    response = client.get(
        f"/api/endorsements/{created.json()['id']}",
        headers={"Authorization": f"Bearer {_token(other_owner)}"},
    )
    assert response.status_code == 404


def test_rejection_requires_reason_and_policyholder_cannot_approve(session, client, policyholder_user, policy, equipment):
    session.add(PolicyEquipment(policy_id=policy.id, equipment_id=equipment.id, sum_insured=policy.coverage_limit, age_years=0))
    session.flush()
    headers = {"Authorization": f"Bearer {_token(policyholder_user)}"}
    created = client.post(
        f"/api/policies/{policy.id}/endorsements", headers=headers,
        json={"modification_type": "UPGRADE_COVERAGE", "requested_changes": {"coverage_level": "STANDARD"}, "reason": "Need wider coverage"},
    )
    assert created.status_code == 201, created.text
    endorsement_id = created.json()["id"]
    assert client.post(f"/api/endorsements/{endorsement_id}/submit", headers=headers, json={}).status_code == 200
    assert client.post(
        f"/api/ops/endorsements/{endorsement_id}/approve", headers=headers,
        json={"confirm": True},
    ).status_code == 403


def test_additional_information_then_rejection_preserves_policy(session, client, policyholder_user, policy, equipment):
    session.add(PolicyEquipment(policy_id=policy.id, equipment_id=equipment.id, sum_insured=policy.coverage_limit, age_years=0))
    ops = User(
        id=uuid.uuid4(), email="review.ops@example.com", password_hash=hash_password("test-password"),
        full_name="Review Ops", role="OPS", business_id=None, is_active=True,
    )
    session.add(ops)
    session.flush()
    owner_headers = {"Authorization": f"Bearer {_token(policyholder_user)}"}
    ops_headers = {"Authorization": f"Bearer {_token(ops)}"}
    created = client.post(
        f"/api/policies/{policy.id}/endorsements", headers=owner_headers,
        json={"modification_type": "UPGRADE_COVERAGE", "requested_changes": {"coverage_level": "STANDARD"}, "reason": "Expanded equipment use"},
    )
    endorsement_id = created.json()["id"]
    client.post(f"/api/endorsements/{endorsement_id}/submit", headers=owner_headers, json={})
    assert client.post(f"/api/ops/endorsements/{endorsement_id}/review", headers=ops_headers, json={}).status_code == 200
    requested = client.post(
        f"/api/ops/endorsements/{endorsement_id}/request-information", headers=ops_headers,
        json={"message": "Please provide the equipment service record."},
    )
    assert requested.status_code == 200
    assert requested.json()["status"] == "ADDITIONAL_INFORMATION_REQUIRED"
    response = client.post(
        f"/api/endorsements/{endorsement_id}/additional-information", headers=owner_headers,
        json={"message": "The equipment was serviced last month."},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "UNDER_REVIEW"
    assert response.json()["customer_response"] == "The equipment was serviced last month."
    missing_reason = client.post(
        f"/api/ops/endorsements/{endorsement_id}/reject", headers=ops_headers,
        json={"reason": "   "},
    )
    assert missing_reason.status_code == 422
    rejected = client.post(
        f"/api/ops/endorsements/{endorsement_id}/reject", headers=ops_headers,
        json={"reason": "Requested information did not support the change."},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "REJECTED"
    assert rejected.json()["rejection_reason"]
    session.refresh(policy)
    assert policy.coverage_level == "BASIC"
    assert policy.current_version == 1


def test_add_existing_business_equipment_uses_existing_record(session, client, business, policyholder_user, policy, equipment):
    from app.models import Equipment

    session.add(PolicyEquipment(policy_id=policy.id, equipment_id=equipment.id, sum_insured=policy.coverage_limit, age_years=0))
    spare = Equipment(
        id=uuid.uuid4(), business_id=business.id, category="COOKING",
        description="Commercial oven", serial_number="OVEN-EXISTING-1",
    )
    ops = User(
        id=uuid.uuid4(), email="add-equipment.ops@example.com", password_hash=hash_password("test-password"),
        full_name="Equipment Ops", role="OPS", business_id=None, is_active=True,
    )
    session.add_all([spare, ops])
    session.flush()
    customer_headers = {"Authorization": f"Bearer {_token(policyholder_user)}"}
    ops_headers = {"Authorization": f"Bearer {_token(ops)}"}
    preview = client.post(
        f"/api/policies/{policy.id}/endorsements/preview", headers=customer_headers,
        json={"modification_type": "ADD_EQUIPMENT", "requested_changes": {
            "existing_equipment_id": str(spare.id), "age_years": 2, "sum_insured": "10000.00",
        }, "reason": "Add the spare oven to the policy"},
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["revised_sum_insured"] == "60000.00"

    created = client.post(
        f"/api/policies/{policy.id}/endorsements", headers=customer_headers,
        json={"modification_type": "ADD_EQUIPMENT", "requested_changes": {
            "existing_equipment_id": str(spare.id), "age_years": 2, "sum_insured": "10000.00",
        }, "reason": "Add the spare oven to the policy"},
    )
    endorsement_id = created.json()["id"]
    client.post(f"/api/endorsements/{endorsement_id}/submit", headers=customer_headers, json={})
    client.post(f"/api/ops/endorsements/{endorsement_id}/review", headers=ops_headers, json={})
    result = client.post(
        f"/api/ops/endorsements/{endorsement_id}/approve", headers=ops_headers,
        json={"confirm": True},
    )
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "APPLIED"
    association = session.get(PolicyEquipment, (policy.id, spare.id))
    assert association is not None
    assert association.sum_insured == Decimal("10000.00")
    assert session.get(Equipment, spare.id) is not None

