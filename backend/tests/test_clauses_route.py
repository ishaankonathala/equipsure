import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import Business, User
from app.services.clause_seed import seed_demo_clauses

PASSWORD = "test-clauses-password"


@pytest.fixture
def client(session):
    def override_get_db():
        yield session

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def _make_business(session, name: str = "Test Bakery") -> Business:
    biz = Business(
        id=uuid.uuid4(),
        name=name,
    )
    session.add(biz)
    session.flush()
    return biz


def _make_user(session, email: str = "policyholder@example.com", role: str = "POLICYHOLDER", business: Business | None = None) -> User:
    user = User(
        id=uuid.uuid4(),
        email=email,
        password_hash=hash_password(PASSWORD),
        full_name="Portal Tester",
        role=role,
        business_id=business.id if business else None,
        is_active=True,
    )
    session.add(user)
    session.flush()
    return user


def test_unauthenticated_clauses_returns_401(client):
    response = client.get("/api/clauses")
    assert response.status_code == 401


def test_signed_in_user_can_list_clauses(client, session):
    inserted_first = seed_demo_clauses(session)
    assert inserted_first == 6

    # Repeated seed is idempotent and does not create duplicates
    inserted_second = seed_demo_clauses(session)
    assert inserted_second == 0

    biz = _make_business(session)
    user = _make_user(session, business=biz)
    token = create_access_token(
        str(user.id),
        user.role,
        str(user.business_id) if user.business_id else None,
    )

    response = client.get(
        "/api/clauses",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    clauses = response.json()
    assert isinstance(clauses, list)
    assert len(clauses) == 6

    expected_ids = [
        "DEMO-COV-01",
        "DEMO-EXC-01",
        "DEMO-EXC-02",
        "DEMO-EXC-03",
        "DEMO-LIM-01",
        "DEMO-REP-01",
    ]
    clause_ids = [c["clause_id"] for c in clauses]
    assert clause_ids == expected_ids

    # Check fields of all clauses match frontend expectations
    for c in clauses:
        assert isinstance(c["clause_id"], str)
        assert isinstance(c["category"], str)
        assert isinstance(c["title"], str)
        assert isinstance(c["summary"], str)
        assert isinstance(c["source_reference"], str)
        assert c["is_fictional"] is True

    # Check demo cov clause details
    demo_cov = clauses[0]
    assert demo_cov["clause_id"] == "DEMO-COV-01"
    assert demo_cov["category"] == "COVERAGE"
    assert "Sudden physical damage" in demo_cov["title"]
    assert len(demo_cov["summary"]) > 0
    assert len(demo_cov["source_reference"]) > 0
    assert demo_cov["is_fictional"] is True
