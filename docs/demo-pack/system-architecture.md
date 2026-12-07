# EquipSure — System Architecture

> **Architecture Scope:** This document describes the implemented EquipSure architecture across the React + TypeScript frontend, FastAPI backend, simulated Guidewire-aligned adapters (`MOCK_POLICYCENTER`, `MOCK_BILLINGCENTER`, `MOCK_CLAIMCENTER`), advisory AI/clause-retrieval layer, private disk storage, and PostgreSQL database (Alembic migrations `0001` through `0006`).

---

## 1. High-Level System Architecture Diagram

```mermaid
flowchart TB
    subgraph Client["React + TypeScript Frontend (Vite · Port 5173)"]
        LoginUI["Login.tsx & App.tsx (In-Memory JWT Session)"]
        RegUI["ClaimRegistrationPanel.tsx (POST /api/claims)"]
        ListUI["ClaimList.tsx (Dashboard & Assigned Officer Column)"]
        DetailUI["ClaimView.tsx (Claim Summary & Rejection Reason)"]
        VerifyUI["ClaimVerificationPanel.tsx (Policy & Billing Verification)"]
        AssignUI["OfficerAssignmentPanel.tsx (OPS/ADMIN Assignment)"]
        StatusUI["ClaimStatusPanel.tsx (OPS Transitions & Policyholder Withdrawal)"]
        SettleUI["SettlementPanel.tsx (Simulated Settlement Tracking · INR Default)"]
        HistoryUI["ClaimHistoryPanel.tsx (Append-Only Event Timeline)"]
        DocUI["DocumentPanel.tsx (Checklist, Upload & Download)"]
        MsgNotifUI["MessagesPanel.tsx & NotificationsPanel.tsx"]
        AssistUI["AssistantPanel.tsx & AssessmentPanel.tsx (Advisory AI)"]
        ApiClient["api.ts (apiFetch + Bearer Token Header)"]
    end

    subgraph API["FastAPI Backend (app/main.py · Port 8000)"]
        AuthRoutes["/api/auth (login, me)"]
        ClaimListRoutes["/api/claims (GET list, POST register)"]
        ClaimDetailRoutes["/api/claims/{claim_id} (detail, verification, history, status, assignment, settlement, documents, checklist, messages, assessment)"]
        NotifRoutes["/api/notifications (GET list, PATCH read)"]
        AssistRoutes["/api/assistant/ask & /api/health"]
        SecurityDeps["core/security.py & core/deps.py (bcrypt + JWT + get_current_user)"]
    end

    subgraph Services["Domain, Workflow & Advisory Services"]
        ClaimSvc["services/claims.py (Registration, Verification, Assignment, Settlement, History)"]
        WorkflowSvc["workflow/transitions.py & workflow/service.py (State Machine + Notifications)"]
        DocSvc["services/documents.py & checklist.py (Magic-Byte Validation, SHA-256, Checklist)"]
        MsgSvc["services/messaging.py (Claim Messages & In-App Notifications)"]
        AISvc["services/assistant.py, assessment_service.py & ai/selection.py (Fake/Gemini Advisory Layer)"]
    end

    subgraph MockGW["Simulated Guidewire Adapters (Local Database · No Live Guidewire Connection)"]
        SubChecks["integrations/submission_checks.py (run_submission_checks)"]
        MockPC["integrations/mock_policycenter.py (MOCK_POLICYCENTER)"]
        MockBC["integrations/mock_billingcenter.py (MOCK_BILLINGCENTER)"]
        MockCC["integrations/mock_claimcenter.py (MOCK_CLAIMCENTER)"]
    end

    subgraph Storage["Persistence Layer"]
        PG[("PostgreSQL 16 (Migrations 0001–0006)\nbusinesses, users, policies, equipment, policy_equipment,\nbilling_records, claims, claim_events (append-only trigger),\nclaim_documents, claim_settlements, claim_messages,\nnotifications, policy_clauses, claim_assessments")]
        Disk[("Local Private File Storage (STORAGE_DIR)\nservices/document_storage.py")]
    end

    LoginUI --> ApiClient
    RegUI --> ApiClient
    ListUI --> ApiClient
    DetailUI --> ApiClient
    VerifyUI --> ApiClient
    AssignUI --> ApiClient
    StatusUI --> ApiClient
    SettleUI --> ApiClient
    HistoryUI --> ApiClient
    DocUI --> ApiClient
    MsgNotifUI --> ApiClient
    AssistUI --> ApiClient

    ApiClient -->|"HTTP JSON / Multipart + Bearer JWT"| AuthRoutes
    ApiClient -->|"HTTP JSON + Bearer JWT"| ClaimListRoutes
    ApiClient -->|"HTTP JSON / Multipart + Bearer JWT"| ClaimDetailRoutes
    ApiClient -->|"HTTP JSON + Bearer JWT"| NotifRoutes
    ApiClient -->|"HTTP JSON + Bearer JWT"| AssistRoutes

    AuthRoutes --> SecurityDeps
    ClaimListRoutes --> SecurityDeps
    ClaimDetailRoutes --> SecurityDeps
    NotifRoutes --> SecurityDeps
    AssistRoutes --> SecurityDeps

    ClaimListRoutes --> ClaimSvc
    ClaimDetailRoutes --> ClaimSvc
    ClaimDetailRoutes --> WorkflowSvc
    ClaimDetailRoutes --> DocSvc
    ClaimDetailRoutes --> MsgSvc
    ClaimDetailRoutes --> AISvc
    NotifRoutes --> MsgSvc
    AssistRoutes --> AISvc

    ClaimSvc --> SubChecks
    ClaimSvc --> MockPC
    ClaimSvc --> MockBC
    ClaimSvc --> MockCC
    ClaimSvc --> WorkflowSvc
    SubChecks --> MockPC
    SubChecks --> MockBC

    DocSvc --> Disk
    SecurityDeps --> PG
    ClaimSvc --> PG
    WorkflowSvc --> PG
    DocSvc --> PG
    MsgSvc --> PG
    AISvc --> PG
    MockPC --> PG
    MockBC --> PG
    MockCC --> PG
```

---

## 2. End-to-End Request & Data Flow Sequence

The sequence diagram below illustrates how a claim moves from policyholder registration through simulated Guidewire checks, officer assignment, approval, and simulated settlement tracking.

```mermaid
sequenceDiagram
    autonumber
    actor PH as Policyholder (Browser)
    actor OPS as Claim Officer (OPS Browser)
    participant FE as React Frontend
    participant API as FastAPI Routes & RBAC
    participant SVC as Claim & Workflow Services
    participant GW as Simulated Guidewire Adapters (MOCK_PC / MOCK_BC / MOCK_CC)
    participant DB as PostgreSQL (0001–0006)

    PH->>FE: Submit Register New Claim form
    FE->>API: POST /api/claims (Bearer JWT)
    API->>SVC: register_claim_for_user(db, user, payload)
    SVC->>GW: run_submission_checks(policy_number, equipment_id, incident_date)
    GW->>DB: Query policies, policy_equipment, billing_records
    GW-->>SVC: SubmissionDecision(accepted=True, sources=[MOCK_POLICYCENTER, MOCK_BILLINGCENTER])
    SVC->>GW: MockClaimCenter.register_claim("CLM-XXXXXX")
    GW->>DB: Verify reference uniqueness on claims
    SVC->>DB: INSERT Claim (SUBMITTED) + INSERT ClaimEvent (INITIAL -> SUBMITTED)
    API-->>FE: 201 Created (id, reference, status="SUBMITTED")

    OPS->>FE: Open Claim Detail & Assign Investigator
    FE->>API: GET /api/claims/{id}/verification
    API->>SVC: verify_claim_for_user(db, id, ops_user)
    SVC->>GW: MockPolicyCenter + MockBillingCenter checks
    API-->>FE: 200 OK (policy_verification, billing_verification, simulated=True)

    OPS->>FE: Assign Officer & Move UNDER_REVIEW -> INVESTIGATION_ASSIGNED
    FE->>API: POST /api/claims/{id}/assignment
    API->>SVC: assign_officer_to_claim(db, claim, ops_user, officer_user_id)
    SVC->>DB: UPDATE claims (assigned_officer_id, assigned_at, status) + INSERT ClaimEvent + INSERT Notification
    API-->>FE: 200 OK

    OPS->>FE: Advance DECISION_PENDING -> APPROVED & Record Settlement
    FE->>API: POST /api/claims/{id}/settlement (amount, currency="INR")
    API->>SVC: record_claim_settlement(db, claim, ops_user)
    SVC->>DB: Validate amount <= amount_claimed & coverage_limit
    SVC->>DB: INSERT claim_settlements (STL-XXXXXX, IN_PROGRESS) + UPDATE claims (SETTLEMENT_IN_PROGRESS) + INSERT ClaimEvent + INSERT Notification
    API-->>FE: 201 Created (simulated=True, source="MOCK_CLAIMCENTER")

    OPS->>FE: Complete Settlement
    FE->>API: PATCH /api/claims/{id}/settlement
    API->>SVC: complete_claim_settlement(db, claim, ops_user)
    SVC->>DB: UPDATE claim_settlements (SETTLED, settled_at) + UPDATE claims (SETTLED) + INSERT ClaimEvent + INSERT Notification
    API-->>FE: 200 OK
```

---

## 3. Database Entity-Relationship Diagram (Migrations `0001`–`0006`)

```mermaid
erDiagram
    BUSINESSES ||--o{ USERS : "employs (POLICYHOLDER)"
    BUSINESSES ||--o{ POLICIES : "holds"
    BUSINESSES ||--o{ EQUIPMENT : "owns"
    BUSINESSES ||--o{ CLAIMS : "registers"

    POLICIES ||--o{ POLICY_EQUIPMENT : "covers"
    EQUIPMENT ||--o{ POLICY_EQUIPMENT : "linked_in"
    POLICIES ||--o{ BILLING_RECORDS : "billed_under"
    POLICIES ||--o{ CLAIMS : "claimed_against"
    EQUIPMENT ||--o{ CLAIMS : "subject_of"

    USERS ||--o{ CLAIMS : "assigned_officer_id (OPS/ADMIN)"
    CLAIMS ||--o{ CLAIM_EVENTS : "has append-only history"
    CLAIMS ||--o{ CLAIM_DOCUMENTS : "has uploaded files"
    CLAIMS ||--o| CLAIM_SETTLEMENTS : "has 0..1 simulated settlement"
    CLAIMS ||--o{ CLAIM_MESSAGES : "has discussion thread"
    CLAIMS ||--o{ NOTIFICATIONS : "triggers"
    USERS ||--o{ NOTIFICATIONS : "receives"
    USERS ||--o{ CLAIM_SETTLEMENTS : "created_by_user_id"

    CLAIMS {
        uuid id PK
        varchar reference UK "CLM-XXXXXX / DEMO-XXXXXX"
        uuid business_id FK
        uuid policy_id FK
        uuid equipment_id FK
        varchar status "12 workflow statuses"
        date incident_date
        text incident_description
        numeric amount_claimed "gt 0"
        uuid assigned_officer_id FK "nullable, paired with assigned_at"
        timestamptz assigned_at "nullable"
        timestamptz created_at
        timestamptz updated_at
    }

    CLAIM_SETTLEMENTS {
        uuid id PK
        uuid claim_id FK, UK "1 settlement per claim"
        varchar settlement_reference UK "STL-XXXXXX"
        numeric amount "gt 0, lte amount_claimed & coverage_limit"
        varchar currency "INR (default), USD, EUR, GBP"
        varchar status "IN_PROGRESS, SETTLED"
        text notes
        uuid created_by_user_id FK
        timestamptz settled_at "paired with status=SETTLED"
        timestamptz created_at
        timestamptz updated_at
    }

    CLAIM_EVENTS {
        bigint id PK
        uuid claim_id FK
        varchar old_status "nullable on initial SUBMITTED"
        varchar new_status
        varchar source "POLICYHOLDER, OPS, ADMIN, SYSTEM"
        uuid actor_user_id FK
        text explanation "required non-empty"
        timestamptz created_at "immutable via DB trigger"
    }
```

---

## 4. Simulated vs. Real Subsystem Summary

| Subsystem | Implementation Type | Source / Module | Key Guarantee |
|---|---|---|---|
| **Authentication & RBAC** | **Real** | [`security.py`](file:///Users/ishaan/equipsure/backend/app/core/security.py), [`deps.py`](file:///Users/ishaan/equipsure/backend/app/core/deps.py) | Bcrypt password hashes, HS256 JWTs, role & business-scope enforcement on every endpoint. |
| **Database & Audit Trail** | **Real** | PostgreSQL 16 + Alembic `0001`–`0006` | Relational integrity, check constraints, and `prevent_claim_events_mutation` append-only trigger. |
| **Document Validation & Storage** | **Real** | [`documents.py`](file:///Users/ishaan/equipsure/backend/app/services/documents.py), [`document_storage.py`](file:///Users/ishaan/equipsure/backend/app/services/document_storage.py) | Magic-byte header verification (`PDF`, `PNG`, `JPEG`), SHA-256 hashing, 10 MB limit, private disk storage. |
| **Guidewire PolicyCenter** | **Simulated** (`MOCK_POLICYCENTER`) | [`mock_policycenter.py`](file:///Users/ishaan/equipsure/backend/app/integrations/mock_policycenter.py) | Evaluates local `policies` and `policy_equipment` tables; no external Guidewire network call. |
| **Guidewire BillingCenter** | **Simulated** (`MOCK_BILLINGCENTER`) | [`mock_billingcenter.py`](file:///Users/ishaan/equipsure/backend/app/integrations/mock_billingcenter.py) | Evaluates local `billing_records` as of the incident/submission date (`PAID`, `DUE`, `OVERDUE`). |
| **Guidewire ClaimCenter & Settlement** | **Simulated** (`MOCK_CLAIMCENTER`) | [`mock_claimcenter.py`](file:///Users/ishaan/equipsure/backend/app/integrations/mock_claimcenter.py), [`settlement.py`](file:///Users/ishaan/equipsure/backend/app/models/settlement.py) | Allocates `CLM-XXXXXX` and `STL-XXXXXX` references locally; records simulated payouts without transferring real money. |
| **Policy Assistant & AI Assessment** | **Simulated by default** (`AI_PROVIDER=fake`) | [`assistant.py`](file:///Users/ishaan/equipsure/backend/app/services/assistant.py), [`assessment_service.py`](file:///Users/ishaan/equipsure/backend/app/services/assessment_service.py) | Deterministic, clause-validated advisory responses citing only approved demo clause IDs (`advisory_only: true`). |

