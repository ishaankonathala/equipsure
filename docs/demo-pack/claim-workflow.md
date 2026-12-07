# EquipSure — Claim Workflow State Machine & Transition Rules

> **Source of Truth:** Verified directly against [`ALLOWED_TRANSITIONS`](file:///Users/ishaan/equipsure/backend/app/workflow/transitions.py#L8-L41), [`change_claim_status` & `sync_documents_status`](file:///Users/ishaan/equipsure/backend/app/workflow/service.py#L14-L104), [`assign_officer_to_claim` & `record_claim_settlement` & `complete_claim_settlement`](file:///Users/ishaan/equipsure/backend/app/services/claims.py#L609-L983), and [`change_claim_status_route`](file:///Users/ishaan/equipsure/backend/app/api/routes/claims.py#L367-L426).

---

## 1. Complete Claim Workflow Diagram (All 12 Implemented Statuses)

```mermaid
flowchart TD
    Start(["Policyholder Submits Claim\nPOST /api/claims\n(run_submission_checks passes)"]) --> SUBMITTED["SUBMITTED\n(Open · Initial ClaimEvent recorded)"]

    %% Intake & Document Verification
    SUBMITTED -->|"OPS / ADMIN\nPOST /api/claims/{id}/status"| UNDER_VERIFICATION["UNDER_VERIFICATION\n(Open · Policy, Billing & Document Check)"]
    UNDER_VERIFICATION -->|"SYSTEM (upload missing required INVOICE or PHOTO)\nor OPS / ADMIN"| DOCUMENTS_REQUIRED["DOCUMENTS_REQUIRED\n(Open · Awaiting INVOICE + PHOTO)"]
    DOCUMENTS_REQUIRED -->|"SYSTEM (both INVOICE & PHOTO uploaded)\nor OPS / ADMIN"| UNDER_VERIFICATION

    %% Review & Investigation Assignment
    UNDER_VERIFICATION -->|"OPS / ADMIN\nPOST /api/claims/{id}/status"| UNDER_REVIEW["UNDER_REVIEW\n(Open · Officer Technical Review)"]
    UNDER_REVIEW -->|"OPS / ADMIN\nPOST /api/claims/{id}/assignment (move_to_investigation=true)\nor POST /api/claims/{id}/status"| INVESTIGATION_ASSIGNED["INVESTIGATION_ASSIGNED\n(Open · assigned_officer_id & assigned_at persisted)"]
    UNDER_REVIEW -->|"OPS / ADMIN (Direct Decision Path)\nPOST /api/claims/{id}/status"| DECISION_PENDING["DECISION_PENDING\n(Open · Final Coverage Decision)"]
    INVESTIGATION_ASSIGNED -->|"OPS / ADMIN\nPOST /api/claims/{id}/status"| DECISION_PENDING

    %% Approval & Rejection Decision Branch
    DECISION_PENDING -->|"OPS / ADMIN (Approves Claim)\nPOST /api/claims/{id}/status"| APPROVED["APPROVED\n(Post-Decision · Assignment Locked)"]
    DECISION_PENDING -->|"OPS / ADMIN (Rejects with Required Reason)\nPOST /api/claims/{id}/status"| REJECTED["REJECTED\n(Post-Decision · rejection_reason Exposed · Uploads Blocked)"]

    %% Settlement Branch (Must use Settlement Endpoints)
    APPROVED -->|"OPS / ADMIN Initiates Settlement\nPOST /api/claims/{id}/settlement\n(mark_settled=false · STL-XXXXXX created)"| SETTLEMENT_IN_PROGRESS["SETTLEMENT_IN_PROGRESS\n(ClaimSettlement status=IN_PROGRESS)"]
    APPROVED -->|"OPS / ADMIN Immediate Settlement\nPOST /api/claims/{id}/settlement\n(mark_settled=true · 2 events recorded)"| SETTLED["SETTLED\n(ClaimSettlement status=SETTLED & settled_at set · Uploads Blocked)"]
    SETTLEMENT_IN_PROGRESS -->|"OPS / ADMIN Completes Settlement\nPATCH /api/claims/{id}/settlement"| SETTLED

    %% Closing Paths
    SETTLED -->|"OPS / ADMIN\nPOST /api/claims/{id}/status"| CLOSED["CLOSED\n(Terminal · No Further Transitions · Uploads Blocked)"]
    REJECTED -->|"OPS / ADMIN\nPOST /api/claims/{id}/status"| CLOSED

    %% Policyholder / Officer Withdrawal from Open Statuses
    SUBMITTED -.->|"POLICYHOLDER (or OPS/ADMIN)\nPOST /api/claims/{id}/status"| WITHDRAWN["WITHDRAWN\n(Terminal · No Further Transitions · Uploads Blocked)"]
    UNDER_VERIFICATION -.->|"POLICYHOLDER (or OPS/ADMIN)\nPOST /api/claims/{id}/status"| WITHDRAWN
    DOCUMENTS_REQUIRED -.->|"POLICYHOLDER (or OPS/ADMIN)\nPOST /api/claims/{id}/status"| WITHDRAWN
    UNDER_REVIEW -.->|"POLICYHOLDER (or OPS/ADMIN)\nPOST /api/claims/{id}/status"| WITHDRAWN
    INVESTIGATION_ASSIGNED -.->|"POLICYHOLDER (or OPS/ADMIN)\nPOST /api/claims/{id}/status"| WITHDRAWN
    DECISION_PENDING -.->|"POLICYHOLDER (or OPS/ADMIN)\nPOST /api/claims/{id}/status"| WITHDRAWN
```

---

## 2. Exact Transition Matrix & Actor Permissions

Every status transition is validated in [`check_transition`](file:///Users/ishaan/equipsure/backend/app/workflow/transitions.py#L58-L69) and route handlers in [`claims.py`](file:///Users/ishaan/equipsure/backend/app/api/routes/claims.py):

| Current Status | Allowed Target Status(es) | Permitted Actor(s) | Triggering Endpoint / Mechanism |
|---|---|---|---|
| *(New Claim)* | `SUBMITTED` | `POLICYHOLDER` | `POST /api/claims` (`register_claim_for_user`) |
| `SUBMITTED` | `UNDER_VERIFICATION` | `OPS`, `ADMIN` | `POST /api/claims/{id}/status` |
| `SUBMITTED` | `WITHDRAWN` | `POLICYHOLDER`, `OPS`, `ADMIN` | `POST /api/claims/{id}/status` |
| `UNDER_VERIFICATION` | `DOCUMENTS_REQUIRED` | `SYSTEM` *(auto on partial upload)*, `OPS`, `ADMIN` | `POST /api/claims/{id}/documents` (`sync_documents_status`) or `POST /api/claims/{id}/status` |
| `UNDER_VERIFICATION` | `UNDER_REVIEW` | `OPS`, `ADMIN` | `POST /api/claims/{id}/status` |
| `UNDER_VERIFICATION` | `WITHDRAWN` | `POLICYHOLDER`, `OPS`, `ADMIN` | `POST /api/claims/{id}/status` |
| `DOCUMENTS_REQUIRED` | `UNDER_VERIFICATION` | `SYSTEM` *(auto when `INVOICE` + `PHOTO` present)*, `OPS`, `ADMIN` | `POST /api/claims/{id}/documents` (`sync_documents_status`) or `POST /api/claims/{id}/status` |
| `DOCUMENTS_REQUIRED` | `WITHDRAWN` | `POLICYHOLDER`, `OPS`, `ADMIN` | `POST /api/claims/{id}/status` |
| `UNDER_REVIEW` | `INVESTIGATION_ASSIGNED` | `OPS`, `ADMIN` | `POST /api/claims/{id}/assignment` *(default `move_to_investigation=true`)* or `POST /api/claims/{id}/status` |
| `UNDER_REVIEW` | `DECISION_PENDING` | `OPS`, `ADMIN` | `POST /api/claims/{id}/status` |
| `UNDER_REVIEW` | `WITHDRAWN` | `POLICYHOLDER`, `OPS`, `ADMIN` | `POST /api/claims/{id}/status` |
| `INVESTIGATION_ASSIGNED` | `DECISION_PENDING` | `OPS`, `ADMIN` | `POST /api/claims/{id}/status` |
| `INVESTIGATION_ASSIGNED` | `WITHDRAWN` | `POLICYHOLDER`, `OPS`, `ADMIN` | `POST /api/claims/{id}/status` |
| `DECISION_PENDING` | `APPROVED`, `REJECTED` | `OPS`, `ADMIN` | `POST /api/claims/{id}/status` |
| `DECISION_PENDING` | `WITHDRAWN` | `POLICYHOLDER`, `OPS`, `ADMIN` | `POST /api/claims/{id}/status` |
| `APPROVED` | `SETTLEMENT_IN_PROGRESS` | `OPS`, `ADMIN` | **`POST /api/claims/{id}/settlement` only** *(blocked on generic `/status` route)* |
| `SETTLEMENT_IN_PROGRESS` | `SETTLED` | `OPS`, `ADMIN` | **`PATCH /api/claims/{id}/settlement`** (or `POST /settlement` with `mark_settled=true`) *(blocked on generic `/status` route)* |
| `REJECTED` | `CLOSED` | `OPS`, `ADMIN` | `POST /api/claims/{id}/status` |
| `SETTLED` | `CLOSED` | `OPS`, `ADMIN` | `POST /api/claims/{id}/status` |
| `CLOSED` | *(None — Terminal)* | — | All transitions rejected (`422`) |
| `WITHDRAWN` | *(None — Terminal)* | — | All transitions rejected (`422`) |

---

## 3. State-Specific Operational Restrictions

| Operational Guard | Open Statuses (`SUBMITTED` .. `DECISION_PENDING`) | `APPROVED` / `SETTLEMENT_IN_PROGRESS` | `REJECTED` / `SETTLED` | `CLOSED` / `WITHDRAWN` |
|---|---|---|---|---|
| **Policyholder Withdrawal (`WITHDRAWN`)** | Allowed (`explanation` required) | Blocked (`422`) | Blocked (`422`) | Blocked (`422`) |
| **Officer / Investigator Assignment** | Allowed (`OPS` / `ADMIN`) | Blocked (`422`) | Blocked (`422`) | Blocked (`422`) |
| **Document Upload (`POST /documents`)** | Allowed | Allowed | Blocked (`422`) | Blocked (`422`) |
| **Settlement Creation (`POST /settlement`)** | Blocked (`422`) | Allowed once (`OPS` / `ADMIN`) | Blocked (`422`) | Blocked (`422`) |
| **Settlement Completion (`PATCH /settlement`)** | Blocked (`422`) | Allowed when `SETTLEMENT_IN_PROGRESS` | Blocked (`422`) | Blocked (`422`) |
| **Audit Event & Policyholder Notification** | Appended on every transition | Appended on every transition | Appended on every transition | Appended on transition into terminal state |

