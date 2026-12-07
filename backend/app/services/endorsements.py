"""Policy endorsement domain rules and transactional application.

Endorsement premium adjustments are demonstration estimates only. The supported
REMAINING_DAYS rule prorates an annual premium difference by calendar days from
the requested effective date through policy expiry; it is not a real billing or
refund calculation.
"""

from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from decimal import InvalidOperation
import secrets
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import (
    Business,
    EndorsementEvent,
    EndorsementRequest,
    Equipment,
    Notification,
    Policy,
    PolicyClause,
    PolicyEquipment,
    PolicyVersion,
    PremiumRate,
    User,
)
from app.services.premium import calculate_premium

CENT = Decimal("0.01")
ACTIVE_STATUSES = (
    "DRAFT", "SUBMITTED", "UNDER_REVIEW", "ADDITIONAL_INFORMATION_REQUIRED", "APPROVED"
)
TRANSITIONS = {
    "DRAFT": {"SUBMITTED", "WITHDRAWN"},
    "SUBMITTED": {"UNDER_REVIEW", "WITHDRAWN"},
    "UNDER_REVIEW": {"ADDITIONAL_INFORMATION_REQUIRED", "APPROVED", "REJECTED", "WITHDRAWN"},
    "ADDITIONAL_INFORMATION_REQUIRED": {"UNDER_REVIEW", "REJECTED", "WITHDRAWN"},
    "APPROVED": {"APPLIED"},
    "REJECTED": set(), "WITHDRAWN": set(), "APPLIED": set(),
}
MODIFICATION_TYPES = {
    "INCREASE_SUM_INSURED", "DECREASE_SUM_INSURED", "UPGRADE_COVERAGE",
    "DOWNGRADE_COVERAGE", "UPDATE_EQUIPMENT", "ADD_EQUIPMENT", "REMOVE_EQUIPMENT",
}
SUPPORTED_COVERS = ("BASIC", "STANDARD", "COMPREHENSIVE")


class EndorsementError(ValueError):
    pass


def _money(value: Decimal | str | int | float) -> Decimal:
    try:
        return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise EndorsementError("A valid monetary amount is required") from exc


def _rates(session: Session) -> dict[tuple[str, str], Decimal]:
    return {
        (row.kind, row.code): row.value
        for row in session.execute(select(PremiumRate)).scalars().all()
    }


def get_policy_for_user(session: Session, policy_id: uuid.UUID | str, user: User, *, lock: bool = False) -> Policy | None:
    try:
        parsed = policy_id if isinstance(policy_id, uuid.UUID) else uuid.UUID(str(policy_id))
    except (ValueError, TypeError, AttributeError):
        return None
    query = select(Policy).where(Policy.id == parsed)
    if user.role == "POLICYHOLDER":
        query = query.where(Policy.business_id == user.business_id)
    if lock:
        query = query.with_for_update()
    return session.execute(query).scalar_one_or_none()


def _equipment_rows(session: Session, policy_id: uuid.UUID, *, lock: bool = False) -> list[tuple[PolicyEquipment, Equipment]]:
    query = (
        select(PolicyEquipment, Equipment)
        .join(Equipment, Equipment.id == PolicyEquipment.equipment_id)
        .where(PolicyEquipment.policy_id == policy_id)
        .order_by(Equipment.id)
    )
    if lock:
        query = query.with_for_update()
    return list(session.execute(query).all())


def policy_snapshot(session: Session, policy: Policy) -> dict[str, Any]:
    equipment = [
        {
            "id": str(item.id), "category": item.category, "description": item.description,
            "serial_number": item.serial_number,
            "purchase_date": item.purchase_date.isoformat() if item.purchase_date else None,
            "sum_insured": str(link.sum_insured), "age_years": link.age_years,
        }
        for link, item in _equipment_rows(session, policy.id)
    ]
    return {
        "policy_number": policy.policy_number,
        "status": policy.status,
        "start_date": policy.start_date.isoformat(),
        "end_date": policy.end_date.isoformat(),
        "sum_insured": str(policy.coverage_limit),
        "coverage_level": policy.coverage_level,
        "annual_premium": str(policy.premium_amount),
        "deductible_amount": str(policy.deductible_amount),
        "equipment": equipment,
    }


def _updated_equipment_set(
    session: Session,
    policy: Policy,
    modification_type: str,
    changes: dict[str, Any],
) -> tuple[list[dict[str, Any]], Decimal, str, Decimal, list[dict[str, Any]], dict[str, str]]:
    kind = modification_type.strip().upper()
    if kind not in MODIFICATION_TYPES:
        raise EndorsementError("Unsupported modification type")
    allowed_fields = {
        "INCREASE_SUM_INSURED": {"sum_insured"},
        "DECREASE_SUM_INSURED": {"sum_insured"},
        "UPGRADE_COVERAGE": {"coverage_level"},
        "DOWNGRADE_COVERAGE": {"coverage_level"},
        "UPDATE_EQUIPMENT": {"equipment_id", "category", "description", "age_years", "serial_number"},
        "ADD_EQUIPMENT": {"category", "description", "age_years", "sum_insured", "serial_number", "existing_equipment_id"},
        "REMOVE_EQUIPMENT": {"equipment_id"},
    }
    unknown = set(changes) - allowed_fields[kind]
    if unknown:
        raise EndorsementError("Requested changes contain unsupported or protected fields")
    equipment = [
        {
            "id": str(item.id), "category": item.category, "description": item.description,
            "serial_number": item.serial_number,
            "purchase_date": item.purchase_date.isoformat() if item.purchase_date else None,
            "sum_insured": _money(link.sum_insured or 0), "age_years": link.age_years,
        }
        for link, item in _equipment_rows(session, policy.id)
    ]
    if not equipment:
        raise EndorsementError("Policy has no covered equipment to modify")

    total = _money(policy.coverage_limit)
    coverage = policy.coverage_level or "BASIC"
    if kind in {"INCREASE_SUM_INSURED", "DECREASE_SUM_INSURED"}:
        target = _money(changes.get("sum_insured", 0))
        if target < settings.endorsement_min_sum_insured or target > settings.endorsement_max_sum_insured:
            raise EndorsementError("Requested sum insured must be positive and within supported limits")
        if kind == "INCREASE_SUM_INSURED" and target <= total:
            raise EndorsementError("Requested sum insured must exceed the current amount")
        if kind == "DECREASE_SUM_INSURED" and target >= total:
            raise EndorsementError("Requested sum insured must be below the current amount")
        weights = [Decimal(str(row["sum_insured"])) for row in equipment]
        weight_total = sum(weights)
        if weight_total <= 0:
            weights = [Decimal("1") for _ in equipment]
            weight_total = Decimal(len(equipment))
        allocated = Decimal("0")
        for index, row in enumerate(equipment):
            share = target - allocated if index == len(equipment) - 1 else _money(target * weights[index] / weight_total)
            if share <= 0:
                raise EndorsementError("Requested sum insured must leave a positive insured amount per equipment item")
            row["sum_insured"] = share
            allocated += share
        total = target
    elif kind in {"UPGRADE_COVERAGE", "DOWNGRADE_COVERAGE"}:
        target = str(changes.get("coverage_level", "")).strip().upper()
        if target not in SUPPORTED_COVERS:
            raise EndorsementError("Unsupported coverage level")
        ranks = {name: index for index, name in enumerate(SUPPORTED_COVERS)}
        if kind == "UPGRADE_COVERAGE" and ranks[target] <= ranks[coverage]:
            raise EndorsementError("Requested coverage must be higher than current coverage")
        if kind == "DOWNGRADE_COVERAGE" and ranks[target] >= ranks[coverage]:
            raise EndorsementError("Requested coverage must be lower than current coverage")
        coverage = target
    elif kind == "UPDATE_EQUIPMENT":
        equipment_id = str(changes.get("equipment_id", ""))
        found = next((row for row in equipment if row["id"] == equipment_id), None)
        if found is None:
            raise EndorsementError("Equipment is not covered by this policy")
        shared_count = session.execute(
            select(func.count()).select_from(PolicyEquipment)
            .where(PolicyEquipment.equipment_id == uuid.UUID(equipment_id))
        ).scalar_one()
        if shared_count != 1:
            raise EndorsementError("Equipment linked to multiple policies cannot be edited through this request")
        category = str(changes.get("category", found["category"])).strip().upper()
        description = str(changes.get("description", found["description"])).strip()
        age = changes.get("age_years", found["age_years"])
        serial_number = str(changes.get("serial_number", found["serial_number"] or "")).strip() or None
        if not description or len(description) > 200 or len(category) > 50:
            raise EndorsementError("Equipment description or category is invalid")
        try:
            age = int(age)
        except (ValueError, TypeError):
            raise EndorsementError("Equipment age must be a whole number")
        if age < 0 or age > 100:
            raise EndorsementError("Equipment age must be between 0 and 100 years")
        if serial_number and session.execute(
            select(Equipment.id).where(
                Equipment.business_id == policy.business_id,
                Equipment.serial_number == serial_number,
                Equipment.id != uuid.UUID(equipment_id),
            )
        ).scalar_one_or_none() is not None:
            raise EndorsementError("An equipment item with this serial number already exists for the business")
        found.update({"category": category, "description": description, "age_years": age, "serial_number": serial_number})
    elif kind == "ADD_EQUIPMENT":
        age = changes.get("age_years", 0)
        amount = _money(changes.get("sum_insured", 0))
        serial_number = str(changes.get("serial_number", "")).strip() or None
        try:
            age = int(age)
        except (ValueError, TypeError):
            raise EndorsementError("Equipment age must be a whole number")
        existing_id = str(changes.get("existing_equipment_id", "")).strip()
        if existing_id:
            if set(changes) - {"existing_equipment_id", "age_years", "sum_insured"}:
                raise EndorsementError("Existing equipment details are protected; only insured amount and age may be requested")
            try:
                existing = session.execute(select(Equipment).where(
                    Equipment.id == uuid.UUID(existing_id),
                    Equipment.business_id == policy.business_id,
                )).scalar_one_or_none()
            except (ValueError, TypeError):
                existing = None
            if existing is None:
                raise EndorsementError("Existing equipment record was not found for this business")
            if any(row["id"] == existing_id for row in equipment):
                raise EndorsementError("This equipment is already covered by the policy")
            category = existing.category
            description = existing.description
            serial_number = existing.serial_number
        else:
            category = str(changes.get("category", "")).strip().upper()
            description = str(changes.get("description", "")).strip()
            serial_number = str(changes.get("serial_number", "")).strip() or None
            if not description or len(description) > 200:
                raise EndorsementError("New equipment description is required")
        if amount < settings.endorsement_min_sum_insured or amount > settings.endorsement_max_sum_insured:
            raise EndorsementError("New equipment insured amount is outside the configured business limits")
        if age < 0 or age > 100:
            raise EndorsementError("Equipment age must be between 0 and 100 years")
        if not existing_id and any(row["category"] == category and row["description"].casefold() == description.casefold() for row in equipment):
            raise EndorsementError("This equipment already appears on the policy")
        existing_match = session.execute(
            select(Equipment.id).where(
                Equipment.business_id == policy.business_id,
                Equipment.category == category,
                Equipment.description.ilike(description),
            )
        ).scalar_one_or_none() if not existing_id else None
        if existing_match is not None:
            raise EndorsementError("An equipment record with this category and description already exists; select that record")
        if serial_number and not existing_id and session.execute(
            select(Equipment.id).where(
                Equipment.business_id == policy.business_id,
                Equipment.serial_number == serial_number,
            )
        ).scalar_one_or_none() is not None:
            raise EndorsementError("An equipment item with this serial number already exists for the business")
        equipment.append({
            "id": existing_id or None, "category": category, "description": description,
            "serial_number": serial_number, "purchase_date": None,
            "sum_insured": amount, "age_years": age,
        })
        total += amount
    elif kind == "REMOVE_EQUIPMENT":
        equipment_id = str(changes.get("equipment_id", ""))
        found = next((row for row in equipment if row["id"] == equipment_id), None)
        if found is None:
            raise EndorsementError("Equipment is not covered by this policy")
        if len(equipment) <= 1:
            raise EndorsementError("A policy must cover at least one equipment item")
        total -= Decimal(str(found["sum_insured"]))
        equipment = [row for row in equipment if row["id"] != equipment_id]
        if total <= 0:
            raise EndorsementError("Policy must retain a positive sum insured")
    else:
        raise EndorsementError("Unsupported modification type")

    # The existing quote calculator is the single pricing source. Policies with
    # multiple items are priced per item using their insured allocation.
    if total < settings.endorsement_min_sum_insured or total > settings.endorsement_max_sum_insured:
        raise EndorsementError("Total sum insured is outside the configured business limits")
    rates = _rates(session)
    premium = Decimal("0.00")
    pricing_lines: list[dict[str, Any]] = []
    for row in equipment:
        result = calculate_premium(
            row["category"], Decimal(str(row["sum_insured"])), int(row["age_years"]), coverage, rates
        )
        premium += result.total
        pricing_lines.append({
            "equipment_id": row["id"],
            "category": result.category,
            "sum_insured": str(result.sum_insured),
            "age_years": row["age_years"],
            "coverage_level": result.cover,
            "lines": [{"label": line.label, "amount": str(line.amount)} for line in result.lines],
            "annual_premium": str(result.total),
        })
    applied_rates = {f"{kind}:{code}": str(value) for (kind, code), value in rates.items()}
    return equipment, _money(total), coverage, _money(premium), pricing_lines, applied_rates


def _effective_date(policy: Policy, value: date | None) -> date:
    effective = value or date.today()
    if effective != date.today():
        raise EndorsementError("This prototype applies approved changes immediately; effective date must be today")
    if effective < policy.start_date or effective > policy.end_date:
        raise EndorsementError("Effective date must fall within the policy period")
    if policy.status != "ACTIVE":
        raise EndorsementError("Only active policies can be modified")
    return effective


def preview_endorsement(
    session: Session,
    policy: Policy,
    modification_type: str,
    requested_changes: dict[str, Any],
    effective_date: date | None = None,
) -> dict[str, Any]:
    effective = _effective_date(policy, effective_date)
    equipment, total, coverage, annual, pricing_lines, pricing_rates = _updated_equipment_set(
        session, policy, modification_type, requested_changes
    )
    current_annual = _money(policy.premium_amount)
    annual_delta = annual - current_annual
    method = settings.endorsement_proration_method.strip().upper()
    if method != "REMAINING_DAYS":
        raise EndorsementError("Configured endorsement proration method is not supported")
    policy_days = (policy.end_date - policy.start_date).days + 1
    remaining_days = (policy.end_date - effective).days + 1
    factor = Decimal(remaining_days) / Decimal(policy_days)
    adjustment = _money(annual_delta * factor)
    return {
        "policy_id": str(policy.id),
        "current_policy_version": policy.current_version,
        "modification_type": modification_type.strip().upper(),
        "requested_changes": requested_changes,
        "current_sum_insured": str(policy.coverage_limit),
        "revised_sum_insured": str(total),
        "current_coverage_level": policy.coverage_level,
        "revised_coverage_level": coverage,
        "current_annual_premium": str(current_annual),
        "revised_annual_premium": str(annual),
        "annual_premium_difference": str(_money(annual_delta)),
        "estimated_endorsement_adjustment": str(adjustment),
        "adjustment_type": "ADDITIONAL_AMOUNT" if adjustment > 0 else "POTENTIAL_CREDIT" if adjustment < 0 else "NO_CHANGE",
        "effective_date": effective.isoformat(),
        "proration_method": method,
        "remaining_days": remaining_days,
        "policy_term_days": policy_days,
        "equipment": [
            {**row, "sum_insured": str(row["sum_insured"])} for row in equipment
        ],
        "pricing_lines": pricing_lines,
        "pricing_rates": pricing_rates,
        "indicative_only": True,
    }


def _add_event(session: Session, request: EndorsementRequest, actor: User | None, new_status: str, explanation: str) -> None:
    old_status = request.status
    if new_status not in TRANSITIONS.get(old_status, set()):
        raise EndorsementError(f"Cannot transition endorsement from {old_status} to {new_status}")
    session.add(EndorsementEvent(
        endorsement_id=request.id,
        previous_status=old_status,
        new_status=new_status,
        actor_user_id=actor.id if actor else None,
        explanation=explanation.strip() or f"Status changed to {new_status}",
    ))
    request.status = new_status


def _notify_policyholders(session: Session, request: EndorsementRequest, message: str) -> None:
    policy = session.get(Policy, request.policy_id)
    if policy is None:
        return
    recipients = session.execute(
        select(User).where(
            User.business_id == policy.business_id,
            User.role == "POLICYHOLDER",
            User.is_active.is_(True),
        )
    ).scalars().all()
    for recipient in recipients:
        session.add(Notification(
            user_id=recipient.id,
            claim_id=None,
            endorsement_id=request.id,
            kind="ENDORSEMENT_STATUS_CHANGED",
            message=message,
        ))


def _notify_reviewers(session: Session, request: EndorsementRequest) -> None:
    recipients = session.execute(
        select(User).where(User.role.in_(("OPS", "ADMIN")), User.is_active.is_(True))
    ).scalars().all()
    for recipient in recipients:
        session.add(Notification(
            user_id=recipient.id,
            claim_id=None,
            endorsement_id=request.id,
            kind="ENDORSEMENT_STATUS_CHANGED",
            message=f"Endorsement {request.endorsement_reference} is ready for review.",
        ))


def generate_endorsement_reference(session: Session) -> str:
    for _ in range(30):
        candidate = f"END-{date.today().year}-{secrets.token_hex(4).upper()}"
        if session.execute(
            select(EndorsementRequest.id).where(EndorsementRequest.endorsement_reference == candidate)
        ).scalar_one_or_none() is None:
            return candidate
    raise EndorsementError("Could not allocate an endorsement reference")


def ensure_initial_policy_version(session: Session, policy: Policy) -> PolicyVersion:
    version = session.execute(
        select(PolicyVersion).where(
            PolicyVersion.policy_id == policy.id,
            PolicyVersion.version_number == policy.current_version,
        )
    ).scalar_one_or_none()
    if version is None:
        snapshot = policy_snapshot(session, policy)
        version = PolicyVersion(
            policy_id=policy.id,
            version_number=policy.current_version,
            policy_snapshot=snapshot,
            sum_insured=policy.coverage_limit,
            coverage_level=policy.coverage_level,
            annual_premium=policy.premium_amount,
            effective_from=policy.start_date,
            created_by_user_id=None,
        )
        session.add(version)
        session.flush()
    return version


def create_endorsement(
    session: Session,
    policy: Policy,
    user: User,
    modification_type: str,
    requested_changes: dict[str, Any],
    reason: str,
    effective_date: date | None,
) -> EndorsementRequest:
    ensure_initial_policy_version(session, policy)
    reason = reason.strip()
    if not reason or len(reason) > 2000:
        raise EndorsementError("A reason of 1 to 2000 characters is required")
    preview = preview_endorsement(session, policy, modification_type, requested_changes, effective_date)
    request = EndorsementRequest(
        endorsement_reference=generate_endorsement_reference(session),
        policy_id=policy.id,
        requested_by_user_id=user.id,
        modification_type=preview["modification_type"],
        status="DRAFT",
        reason=reason,
        requested_changes=requested_changes,
        premium_inputs={
            "current_policy_snapshot": policy_snapshot(session, policy),
            "current_equipment": policy_snapshot(session, policy)["equipment"],
            "preview_equipment": preview["equipment"],
            "indicative_pricing_lines": preview["pricing_lines"],
            "indicative_pricing_rates": preview["pricing_rates"],
            "annual_premium_difference": preview["annual_premium_difference"],
            "estimated_endorsement_adjustment": preview["estimated_endorsement_adjustment"],
            "proration_method": preview["proration_method"],
            "remaining_days": preview["remaining_days"],
            "policy_term_days": preview["policy_term_days"],
            "indicative_only": True,
        },
        current_policy_version=policy.current_version,
        original_premium=_money(policy.premium_amount),
        indicative_revised_premium=Decimal(preview["revised_annual_premium"]),
        premium_adjustment=Decimal(preview["estimated_endorsement_adjustment"]),
        effective_date=date.fromisoformat(preview["effective_date"]),
        submitted_at=None,
    )
    session.add(request)
    session.flush()
    session.add(EndorsementEvent(
        endorsement_id=request.id,
        previous_status=None,
        new_status="DRAFT",
        actor_user_id=user.id,
        explanation="Policyholder prepared modification request",
    ))
    return request


def get_endorsement_for_user(session: Session, endorsement_id: uuid.UUID, user: User, *, lock: bool = False) -> EndorsementRequest | None:
    query = select(EndorsementRequest).where(EndorsementRequest.id == endorsement_id)
    if user.role == "POLICYHOLDER":
        query = query.where(EndorsementRequest.requested_by_user_id == user.id)
    if lock:
        query = query.with_for_update()
    return session.execute(query).scalar_one_or_none()


def transition_endorsement(
    session: Session,
    request: EndorsementRequest,
    actor: User,
    new_status: str,
    explanation: str,
) -> EndorsementRequest:
    _add_event(session, request, actor, new_status, explanation)
    now = datetime.now(timezone.utc)
    if new_status == "SUBMITTED":
        request.submitted_at = now
    if new_status == "UNDER_REVIEW" and actor.role in {"OPS", "ADMIN"}:
        request.assigned_reviewer_id = actor.id
        request.reviewed_at = now
    elif new_status == "APPROVED":
        request.approved_at = now
    if new_status in {"SUBMITTED", "UNDER_REVIEW", "ADDITIONAL_INFORMATION_REQUIRED", "APPROVED", "REJECTED", "WITHDRAWN", "APPLIED"}:
        _notify_policyholders(session, request, f"Endorsement {request.endorsement_reference} is now {new_status.replace('_', ' ').title()}.")
    if new_status == "SUBMITTED":
        _notify_reviewers(session, request)
    return request


def apply_approved_endorsement(session: Session, request: EndorsementRequest, actor: User) -> EndorsementRequest:
    if request.status != "UNDER_REVIEW":
        raise EndorsementError("Only an endorsement under review can be approved")
    policy = session.execute(
        select(Policy).where(Policy.id == request.policy_id).with_for_update()
    ).scalar_one()
    if request.current_policy_version != policy.current_version:
        raise EndorsementError("Policy changed since this request was submitted; submit a fresh request")
    preview = preview_endorsement(
        session, policy, request.modification_type, request.requested_changes, request.effective_date
    )
    transition_endorsement(session, request, actor, "APPROVED", "Request approved after premium recalculation")

    equipment_by_id = {str(item.id): (link, item) for link, item in _equipment_rows(session, policy.id, lock=True)}
    preview_by_id = {row["id"]: row for row in preview["equipment"] if row["id"] is not None}
    kind = request.modification_type
    changes = request.requested_changes
    if kind in {"INCREASE_SUM_INSURED", "DECREASE_SUM_INSURED"}:
        for key, (link, _item) in equipment_by_id.items():
            link.sum_insured = Decimal(preview_by_id[key]["sum_insured"])
    elif kind in {"UPGRADE_COVERAGE", "DOWNGRADE_COVERAGE"}:
        policy.coverage_level = preview["revised_coverage_level"]
    elif kind == "UPDATE_EQUIPMENT":
        link, item = equipment_by_id[str(changes["equipment_id"])]
        item.description = str(changes.get("description", item.description)).strip()
        item.category = str(changes.get("category", item.category)).strip().upper()
        item.serial_number = str(changes.get("serial_number", item.serial_number or "")).strip() or None
        link.age_years = int(changes.get("age_years", link.age_years))
    elif kind == "ADD_EQUIPMENT":
        existing_id = str(changes.get("existing_equipment_id", "")).strip()
        if existing_id:
            item = session.execute(select(Equipment).where(
                Equipment.id == uuid.UUID(existing_id),
                Equipment.business_id == policy.business_id,
            ).with_for_update()).scalar_one()
        else:
            item = Equipment(
                business_id=policy.business_id,
                category=str(changes["category"]).strip().upper(),
                description=str(changes["description"]).strip(),
                serial_number=str(changes.get("serial_number", "")).strip() or None,
            )
            session.add(item)
            session.flush()
        session.add(PolicyEquipment(
            policy_id=policy.id,
            equipment_id=item.id,
            sum_insured=Decimal(str(changes["sum_insured"])),
            age_years=int(changes.get("age_years", 0)),
        ))
    elif kind == "REMOVE_EQUIPMENT":
        link, _item = equipment_by_id[str(changes["equipment_id"])]
        session.delete(link)

    policy.coverage_limit = Decimal(preview["revised_sum_insured"])
    policy.coverage_level = preview["revised_coverage_level"]
    policy.premium_amount = Decimal(preview["revised_annual_premium"])
    policy.current_version += 1
    request.final_revised_premium = policy.premium_amount
    request.premium_adjustment = Decimal(preview["estimated_endorsement_adjustment"])

    session.flush()
    snapshot = policy_snapshot(session, policy)
    session.add(PolicyVersion(
        policy_id=policy.id,
        version_number=policy.current_version,
        endorsement_id=request.id,
        policy_snapshot=snapshot,
        sum_insured=policy.coverage_limit,
        coverage_level=policy.coverage_level,
        annual_premium=policy.premium_amount,
        effective_from=request.effective_date,
        effective_until=None,
        created_by_user_id=actor.id,
    ))
    request.premium_inputs = {
        **request.premium_inputs,
        "final_approval_recalculation": {
            "annual_premium": preview["revised_annual_premium"],
            "pricing_lines": preview["pricing_lines"],
            "pricing_rates": preview["pricing_rates"],
            "annual_difference": preview["annual_premium_difference"],
            "adjustment": preview["estimated_endorsement_adjustment"],
            "proration_method": preview["proration_method"],
        },
    }
    transition_endorsement(session, request, actor, "APPLIED", "Approved policy changes applied atomically")
    request.applied_at = datetime.now(timezone.utc)
    return request


def endorsement_payload(session: Session, request: EndorsementRequest, *, include_events: bool = True) -> dict[str, Any]:
    policy = session.get(Policy, request.policy_id)
    payload = {
        "id": str(request.id),
        "endorsement_reference": request.endorsement_reference,
        "policy_id": str(request.policy_id),
        "policy_number": policy.policy_number if policy else None,
        "business_name": None,
        "customer_email": None,
        "requested_by_user_id": str(request.requested_by_user_id),
        "assigned_reviewer_id": str(request.assigned_reviewer_id) if request.assigned_reviewer_id else None,
        "assigned_reviewer_email": (
            session.get(User, request.assigned_reviewer_id).email
            if request.assigned_reviewer_id and session.get(User, request.assigned_reviewer_id)
            else None
        ),
        "modification_type": request.modification_type,
        "status": request.status,
        "reason": request.reason,
        "requested_changes": request.requested_changes,
        "premium_inputs": request.premium_inputs,
        "current_policy_version": request.current_policy_version,
        "original_premium": str(request.original_premium),
        "indicative_revised_premium": str(request.indicative_revised_premium),
        "final_revised_premium": str(request.final_revised_premium) if request.final_revised_premium is not None else None,
        "premium_adjustment": str(request.premium_adjustment) if request.premium_adjustment is not None else None,
        "effective_date": request.effective_date.isoformat(),
        "reviewer_comments": request.reviewer_comments,
        "rejection_reason": request.rejection_reason,
        "additional_information": request.additional_information,
        "customer_response": request.customer_response,
        "submitted_at": request.submitted_at.isoformat() if request.submitted_at else None,
        "reviewed_at": request.reviewed_at.isoformat() if request.reviewed_at else None,
        "approved_at": request.approved_at.isoformat() if request.approved_at else None,
        "applied_at": request.applied_at.isoformat() if request.applied_at else None,
        "created_at": request.created_at.isoformat() if request.created_at else None,
    }
    if policy is not None:
        business = session.get(Business, policy.business_id)
        payload["business_name"] = business.name if business else None
    requester = session.get(User, request.requested_by_user_id)
    payload["customer_email"] = requester.email if requester else None
    if include_events:
        events = session.execute(
            select(EndorsementEvent)
            .where(EndorsementEvent.endorsement_id == request.id)
            .order_by(EndorsementEvent.created_at, EndorsementEvent.id)
        ).scalars().all()
        payload["events"] = [
            {
                "previous_status": event.previous_status,
                "new_status": event.new_status,
                "actor_user_id": str(event.actor_user_id) if event.actor_user_id else None,
                "explanation": event.explanation,
                "created_at": event.created_at.isoformat(),
            }
            for event in events
        ]
    return payload


def policy_versions(session: Session, policy_id: uuid.UUID) -> list[PolicyVersion]:
    return session.execute(
        select(PolicyVersion)
        .where(PolicyVersion.policy_id == policy_id)
        .order_by(PolicyVersion.version_number.desc())
    ).scalars().all()

