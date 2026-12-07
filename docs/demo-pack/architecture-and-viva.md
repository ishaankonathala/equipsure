# EquipSure — Architecture Explanation & Viva Preparation Guide

---

## 1. Plain-Language Architecture Explanation

EquipSure is a three-tier web application that models how a commercial equipment insurance carrier handles breakdown claims for small businesses (such as cafés):

1. **Presentation Layer (React + TypeScript SPA):**
   - Policyholders sign in to register claims, upload invoices/photos, track verification and settlement progress, withdraw open claims, message claim officers, and ask policy-coverage questions.
   - Insurance officers (`OPS` and `ADMIN`) sign in to review simulated Guidewire PolicyCenter and BillingCenter verification results, inspect and download uploaded documents, request advisory AI clause assessments, assign investigators, approve or reject claims, and record/complete simulated settlements.
   - The JWT access token is stored strictly in React memory (`App.tsx` state)—never in `localStorage`—to reduce XSS token-theft exposure.

2. **Application & Domain Layer (FastAPI + SQLAlchemy Services):**
   - **Authentication & Authorization (`core/security.py`, `core/deps.py`):** Verifies bcrypt password hashes and signed HS256 JWT tokens, then resolves the active `User` row from PostgreSQL on every request.
   - **Simulated Guidewire Adapters (`integrations/`):**
     - `MockPolicyCenter` (`MOCK_POLICYCENTER`) verifies policy existence, `ACTIVE` status, coverage dates, and equipment links (`policy_equipment`).
     - `MockBillingCenter` (`MOCK_BILLINGCENTER`) evaluates billing periods (`billing_records`) as of the incident/submission date to determine if the account is `PAID`, `DUE`, or `OVERDUE`.
     - `MockClaimCenter` (`MOCK_CLAIMCENTER`) verifies claim reference uniqueness (`CLM-XXXXXX`), retrieves status history, and backs simulated settlement tracking (`STL-XXXXXX`).
   - **Workflow Engine (`workflow/transitions.py`, `workflow/service.py`):** Enforces a deterministic 12-state finite state machine, writes an immutable `ClaimEvent` on every status change, and generates in-app `Notification` rows for all active policyholders of the business.
   - **Advisory AI Layer (`ai/`, `services/assistant.py`, `services/assessment_service.py`):** Provides keyword-retrieved policy clause Q&A and structured officer claim assessments validated against approved clause IDs (`advisory_only: true`). Runs deterministically in `fake` mode by default.

3. **Persistence Layer (PostgreSQL 16 + Local Private Disk Storage):**
   - PostgreSQL enforces relational foreign keys, check constraints (such as paired assignment fields and settlement status/timestamp pairing), unique constraints, and a database trigger (`prevent_claim_events_mutation`) that makes `claim_events` strictly append-only.
   - Uploaded documents are validated by binary magic bytes (`%PDF-`, PNG, JPEG), hashed with `SHA-256`, and saved outside the web root with random storage filenames.

---

## 2. Role of Major Backend & Frontend Components

### 2.1 Backend Components (`backend/app/`)

| File / Module | Responsibility |
|---|---|
| [`app/main.py`](file:///Users/ishaan/equipsure/backend/app/main.py) | FastAPI application factory, CORS middleware, and router registration (`/api/health`, `/api/auth`, `/api/claims`, `/api/notifications`, `/api/assistant`). |
| [`app/core/security.py`](file:///Users/ishaan/equipsure/backend/app/core/security.py) & [`deps.py`](file:///Users/ishaan/equipsure/backend/app/core/deps.py) | Bcrypt password hashing, HS256 JWT creation/decoding, and `get_current_user` dependency (rejects missing/expired tokens and deactivated users with `401`). |
| [`app/models/`](file:///Users/ishaan/equipsure/backend/app/models/__init__.py) | SQLAlchemy 2.0 ORM models: `Business`, `User`, `Policy`, `Equipment`, `PolicyEquipment`, `BillingRecord`, `Claim`, `ClaimEvent`, `ClaimDocument`, `ClaimSettlement`, `ClaimMessage`, `Notification`, `PolicyClause`, `ClaimAssessmentRecord`. |
| [`app/integrations/`](file:///Users/ishaan/equipsure/backend/app/integrations/submission_checks.py) | `MockPolicyCenter`, `MockBillingCenter`, `MockClaimCenter`, and `run_submission_checks`. |
| [`app/workflow/transitions.py`](file:///Users/ishaan/equipsure/backend/app/workflow/transitions.py) & [`service.py`](file:///Users/ishaan/equipsure/backend/app/workflow/service.py) | State-transition map (`ALLOWED_TRANSITIONS`), role check (`POLICYHOLDER_ACTIONS`), `change_claim_status`, and `sync_documents_status`. |
| [`app/services/claims.py`](file:///Users/ishaan/equipsure/backend/app/services/claims.py) | Core claim orchestration: `get_claim_for_user` (UUID or reference lookup + tenant isolation), `register_claim_for_user`, `verify_claim_for_user`, `list_claim_history_for_user`, `assign_officer_to_claim`, `record_claim_settlement`, `complete_claim_settlement`, and `get_rejection_reason`. |
| [`app/services/documents.py`](file:///Users/ishaan/equipsure/backend/app/services/documents.py) & [`document_storage.py`](file:///Users/ishaan/equipsure/backend/app/services/document_storage.py) | Magic-byte signature inspection (`PDF`, `PNG`, `JPEG`), size enforcement, `SHA-256` digest calculation, and path-traversal-safe disk read/write. |
| [`app/services/messaging.py`](file:///Users/ishaan/equipsure/backend/app/services/messaging.py) | Claim message creation/listing and user-scoped in-app notification creation/mark-as-read. |
| [`app/services/assistant.py`](file:///Users/ishaan/equipsure/backend/app/services/assistant.py) & [`assessment_service.py`](file:///Users/ishaan/equipsure/backend/app/services/assessment_service.py) | Keyword retrieval over `DEMO_CLAUSES`, untrusted-input prompt fencing, and strict Pydantic schema validation of advisory AI outputs. |

### 2.2 Frontend Components (`frontend/src/`)

| Component | Responsibility |
|---|---|
| [`App.tsx`](file:///Users/ishaan/equipsure/frontend/src/App.tsx) & [`Login.tsx`](file:///Users/ishaan/equipsure/frontend/src/Login.tsx) | Top-level routing (`/login`, `/`, `/notifications`), health check badge, in-memory JWT storage, and current-user profile bar. |
| [`ClaimRegistrationPanel.tsx`](file:///Users/ishaan/equipsure/frontend/src/ClaimRegistrationPanel.tsx) | Policyholder-only form (`GET /api/claims/options`, `POST /api/claims`) to register new claims with real-time eligibility feedback. |
| [`ClaimList.tsx`](file:///Users/ishaan/equipsure/frontend/src/ClaimList.tsx) | Tabular dashboard showing claim reference, status chip, assigned officer name, incident date, and amount claimed. |
| [`ClaimView.tsx`](file:///Users/ishaan/equipsure/frontend/src/ClaimView.tsx) | Claim workspace container displaying the claim summary card (including assigned officer and `rejection_reason` when rejected) and mounting all child workflow panels. |
| [`ClaimVerificationPanel.tsx`](file:///Users/ishaan/equipsure/frontend/src/ClaimVerificationPanel.tsx) | Displays simulated PolicyCenter (`MOCK_POLICYCENTER`) and BillingCenter (`MOCK_BILLINGCENTER`) verification cards. |
| [`OfficerAssignmentPanel.tsx`](file:///Users/ishaan/equipsure/frontend/src/OfficerAssignmentPanel.tsx) | Officer-only panel (`OPS`/`ADMIN`) to assign an active officer/investigator and optionally advance `UNDER_REVIEW` → `INVESTIGATION_ASSIGNED`. |
| [`ClaimStatusPanel.tsx`](file:///Users/ishaan/equipsure/frontend/src/ClaimStatusPanel.tsx) | Role-aware transition control: lets `OPS`/`ADMIN` advance legal workflow states and lets `POLICYHOLDER` withdraw open claims (`WITHDRAWN`) with a mandatory reason. |
| [`SettlementPanel.tsx`](file:///Users/ishaan/equipsure/frontend/src/SettlementPanel.tsx) | Displays simulated `MOCK_CLAIMCENTER` settlement status (`INR` `₹` default, plus `USD`/`EUR`/`GBP`) and provides `OPS`/`ADMIN` forms to initiate and complete settlements. |
| [`ClaimHistoryPanel.tsx`](file:///Users/ishaan/equipsure/frontend/src/ClaimHistoryPanel.tsx) | Chronological timeline of append-only `claim_events` showing actor badges (`Policyholder`, `Claim Officer (OPS)`, `System automated`) and explanations. |
| [`DocumentPanel.tsx`](file:///Users/ishaan/equipsure/frontend/src/DocumentPanel.tsx) | Displays required document checklist (`INVOICE`, `PHOTO`), lists uploaded documents with sizes/timestamps, downloads files, and uploads new evidence. |
| [`MessagesPanel.tsx`](file:///Users/ishaan/equipsure/frontend/src/MessagesPanel.tsx) & [`NotificationsPanel.tsx`](file:///Users/ishaan/equipsure/frontend/src/NotificationsPanel.tsx) | Claim discussion thread and user-scoped notification center with `Mark as read`. |
| [`AssessmentPanel.tsx`](file:///Users/ishaan/equipsure/frontend/src/AssessmentPanel.tsx) & [`AssistantPanel.tsx`](file:///Users/ishaan/equipsure/frontend/src/AssistantPanel.tsx) | Advisory AI claim assessment (`OPS`/`ADMIN`) and policy clause Q&A assistant. |

---

## 3. Database Entity Relationships

1. **`Business` (1) → (N) `User`, `Policy`, `Equipment`, `Claim`:**
   - Every `POLICYHOLDER` user belongs to exactly one `Business` (`ck_users_policyholder_requires_business`). `OPS` and `ADMIN` users may have `business_id IS NULL`.
2. **`Policy` (M) ↔ (N) `Equipment` via `PolicyEquipment`:**
   - Defines which equipment items are covered under a policy (`composite PK (policy_id, equipment_id)`).
3. **`Policy` (1) → (N) `BillingRecord`:**
   - Tracks billing periods (`period_start`, `period_end`, `due_date`, `amount_due`, `amount_paid`, `status`). Contains no payment card or bank account columns.
4. **`Claim` (N) → (1) `Business`, `Policy`, `Equipment`, and optional `User` (`assigned_officer_id`):**
   - Stores `reference` (`UNIQUE`), `status`, `incident_date`, `incident_description`, `amount_claimed > 0`, and paired assignment columns (`(assigned_officer_id IS NULL) = (assigned_at IS NULL)`).
5. **`Claim` (1) → (N) `ClaimEvent`, `ClaimDocument`, `ClaimMessage`, `Notification`:**
   - `claim_events` is protected by PostgreSQL trigger `trg_claim_events_append_only` (`prevent_claim_events_mutation()`), which raises an exception on any `UPDATE` or `DELETE`.
6. **`Claim` (1) → (0..1) `ClaimSettlement` (`claim_settlements`):**
   - Enforces at most one settlement per claim (`UNIQUE(claim_id)`), unique `settlement_reference` (`STL-XXXXXX`), `amount > 0`, `currency IN ('INR', 'USD', 'EUR', 'GBP')`, `status IN ('IN_PROGRESS', 'SETTLED')`, and `(status = 'SETTLED') = (settled_at IS NOT NULL)`.

---

## 4. Technology Stack & Rationale

| Layer | Technology | Why It Was Chosen |
|---|---|---|
| **Backend Framework** | **FastAPI (Python 3.11+)** | Automatic Pydantic request/response validation, dependency injection (`Depends(get_current_user)`, `Depends(get_db)`), and built-in OpenAPI documentation (`/docs`). |
| **ORM & Migrations** | **SQLAlchemy 2.0 + Alembic** | Strongly typed declarative models, explicit transaction and savepoint control (`begin_nested()`), and versioned schema migrations (`0001`–`0006`). |
| **Database** | **PostgreSQL 16 (Docker)** | Enforces ACID transactions, `UUID` primary keys, `Numeric(12, 2)` currency precision, check constraints, and PL/pgSQL triggers (`claim_events` immutability). |
| **Authentication** | **Bcrypt + PyJWT (HS256)** | Industry-standard salted password hashing and stateless signed bearer tokens with expiration (`JWT_EXPIRE_MINUTES`). |
| **Frontend** | **React 19 + TypeScript + Vite** | Strict compile-time type safety (`tsc -b`), fast HMR development server, and clean component modularity without heavy UI framework bloat. |
| **Testing** | **Pytest + FastAPI `TestClient`** | Runs against a dedicated `equipsure_test` PostgreSQL instance with per-test transactional rollback (`conftest.py`) so tests are fast, isolated, and never touch development data. |

---

## 5. Complete API Endpoint Reference

| Method & Path | Access Roles | Purpose |
|---|---|---|
| `GET /api/health` | Public | Liveness check (`{"status": "ok", "service": "equipsure-api"}`). |
| `POST /api/auth/login` | Public | Authenticates email/password and returns `{access_token, token_type, expires_in}`. |
| `GET /api/auth/me` | Authenticated | Returns current active user profile (`id`, `email`, `full_name`, `role`, `business_id`). |
| `GET /api/claims` | `POLICYHOLDER` (own business), `OPS`, `ADMIN` (all) | Lists claims with `status`, `amount_claimed`, and `assigned_officer_name`. |
| `POST /api/claims` | `POLICYHOLDER` only | Runs `run_submission_checks`, allocates `CLM-XXXXXX`, and creates a `SUBMITTED` claim + initial `ClaimEvent`. |
| `GET /api/claims/options` | `POLICYHOLDER` only | Lists the policyholder's business policies and equipment for the registration form. |
| `GET /api/claims/officers` | `OPS`, `ADMIN` | Lists active `OPS` and `ADMIN` officers available for claim assignment. |
| `GET /api/claims/{claim_id}` | `OPS`, `ADMIN`, owning `POLICYHOLDER` | Returns claim detail (accepts UUID or reference), assigned officer fields, and `rejection_reason`. |
| `GET /api/claims/{claim_id}/verification` | `OPS`, `ADMIN`, owning `POLICYHOLDER` | Runs simulated `MOCK_POLICYCENTER` and `MOCK_BILLINGCENTER` verification checks. |
| `GET /api/claims/{claim_id}/history` | `OPS`, `ADMIN`, owning `POLICYHOLDER` | Returns chronological append-only `claim_events` timeline. |
| `POST /api/claims/{claim_id}/assignment` | `OPS`, `ADMIN` | Assigns an active officer/investigator, appends a `ClaimEvent`, and optionally moves `UNDER_REVIEW` → `INVESTIGATION_ASSIGNED`. |
| `GET /api/claims/{claim_id}/settlement` | `OPS`, `ADMIN`, owning `POLICYHOLDER` | Returns simulated `MOCK_CLAIMCENTER` settlement tracking envelope (`INR` default). |
| `POST /api/claims/{claim_id}/settlement` | `OPS`, `ADMIN` | Creates a simulated settlement (`STL-XXXXXX`) for an `APPROVED` claim and transitions to `SETTLEMENT_IN_PROGRESS` (or `SETTLED`). |
| `PATCH /api/claims/{claim_id}/settlement` | `OPS`, `ADMIN` | Completes an `IN_PROGRESS` settlement, sets `settled_at`, and transitions claim to `SETTLED`. |
| `POST /api/claims/{claim_id}/status` | `OPS`, `ADMIN`, owning `POLICYHOLDER` (`WITHDRAWN` only) | Transitions claim status along `ALLOWED_TRANSITIONS`, appends `ClaimEvent`, and notifies active policyholders. |
| `GET /api/claims/{claim_id}/checklist` | `OPS`, `ADMIN`, owning `POLICYHOLDER` | Returns required (`INVOICE`, `PHOTO`), present, and missing document types. |
| `GET /api/claims/{claim_id}/documents` | `OPS`, `ADMIN`, owning `POLICYHOLDER` | Lists uploaded document metadata (`id`, `document_type`, `original_filename`, `size_bytes`, `uploaded_at`). |
| `POST /api/claims/{claim_id}/documents` | `OPS`, `ADMIN`, owning `POLICYHOLDER` | Validates magic bytes & size, stores file privately, records `ClaimDocument`, and runs `sync_documents_status`. |
| `GET /api/claims/{claim_id}/documents/{doc_id}` | `OPS`, `ADMIN`, owning `POLICYHOLDER` | Downloads raw document bytes with `Content-Disposition: attachment` and `X-Content-Type-Options: nosniff`. |
| `GET/POST /api/claims/{claim_id}/messages` | `OPS`, `ADMIN`, owning `POLICYHOLDER` | Lists or posts messages on a claim thread. |
| `POST /api/claims/{claim_id}/assessment` | `OPS`, `ADMIN` | Runs advisory AI claim assessment validated against approved demo clauses. |
| `POST /api/assistant/ask` | Authenticated | Answers policy questions citing retrieved demo clause IDs (`advisory_only: true`). |
| `GET /api/notifications` & `PATCH /api/notifications/{id}/read` | Authenticated (own notifications) | Lists user notifications and marks a notification as read. |

---

## 6. Security & Tenant-Isolation Design

1. **Anti-Enumeration Tenant Isolation (`404` vs `403`):**
   - [`get_claim_for_user`](file:///Users/ishaan/equipsure/backend/app/services/claims.py#L156-L185) filters claims by `claim.business_id == user.business_id` whenever `user.role == "POLICYHOLDER"`. If a policyholder requests or mutates another business's claim, the API returns **`404 Not Found`** rather than `403 Forbidden`, preventing cross-tenant claim ID or reference enumeration.
2. **Role-Based Access Control (RBAC):**
   - Even if a policyholder crafts a direct HTTP request to `POST /api/claims/{id}/status` to approve their own claim, `check_transition` rejects it (`Policyholders may only withdraw a claim`, HTTP `422`).
   - Officer-only endpoints (`/assignment`, `POST/PATCH /settlement`, `/assessment`, `/officers`) enforce `user.role in {"OPS", "ADMIN"}` and return `403 Forbidden` to policyholders.
3. **Upload Hardening:**
   - [`validate_upload`](file:///Users/ishaan/equipsure/backend/app/services/documents.py) inspects actual binary magic headers (`%PDF-`, `\x89PNG\r\n\x1a\n`, `\xff\xd8\xff`) rather than trusting the client's `Content-Type` or filename extension, blocks executables (`MZ`), strips path traversal characters, and stores files under random hex names outside the web root.
4. **Prompt-Injection Defense in Advisory AI:**
   - User-supplied incident descriptions and questions are wrapped in untrusted delimiters, and [`assessment.py`](file:///Users/ishaan/equipsure/backend/app/services/assessment.py) / [`assistant.py`](file:///Users/ishaan/equipsure/backend/app/services/assistant.py) reject any response that cites an unapproved or unretrieved clause ID or sets `advisory_only` to `False`.

---

## 7. Testing Strategy & Actual Test Results

- **Database Isolation:** All backend tests run against `equipsure_test` (migrated to head `0006` at session start and downgraded to `base` at session teardown in [`conftest.py`](file:///Users/ishaan/equipsure/backend/tests/conftest.py)). Each test executes inside an uncommitted transaction (`connection.begin()`) that rolls back after the test.
- **Actual Verification Results:**
  - **Backend Test Suite (`cd backend && .venv/bin/pytest -v`):** **`295 passed` in `34.87s` (Exit code `0`)** across 26 test modules covering schema constraints, append-only triggers, auth, RBAC, tenant isolation, mock Guidewire adapters, submission checks, claim registration, officer verification, document upload/download, officer assignment, simulated settlement tracking, workflow state machine, messaging, notifications, and AI guardrails.
  - **Frontend Build (`cd frontend && npm run build`):** **Exit code `0`** (`tsc -b && vite build`, 39 modules transformed cleanly).
  - **Frontend Lint (`cd frontend && npm run lint`):** **Exit code `0`** (0 errors, 0 warnings).

---

## 8. Twenty Likely Viva Questions & Model Answers

1. **Q: How does EquipSure align with Guidewire InsuranceSuite?**
   - **A:** Guidewire InsuranceSuite separates core operations into **PolicyCenter** (policy lifecycle & coverage), **BillingCenter** (premium billing & delinquency), and **ClaimCenter** (FNOL claim intake, investigation, workflow, and settlement). EquipSure mirrors this separation through three protocol-backed adapter modules (`MockPolicyCenter`, `MockBillingCenter`, `MockClaimCenter`) that return a standardized `IntegrationResult` envelope labeled with its source (`MOCK_POLICYCENTER`, `MOCK_BILLINGCENTER`, `MOCK_CLAIMCENTER`).

2. **Q: Are your Guidewire integrations connected to a live Guidewire server?**
   - **A:** No. They are simulated local adapters backed by PostgreSQL tables (`policies`, `policy_equipment`, `billing_records`, `claims`, `claim_settlements`). Every API response and UI card explicitly sets `simulated: true` so simulated checks are never misrepresented as live insurer connections.

3. **Q: How could the simulated adapters be replaced with live Guidewire REST APIs in the future?**
   - **A:** [`backend/app/integrations/base.py`](file:///Users/ishaan/equipsure/backend/app/integrations/base.py) defines `Protocol` interfaces (`PolicyCenterClient`, `BillingCenterClient`, `ClaimCenterClient`) returning `IntegrationResult(source, ok, data, reason)`. A live HTTP client implementing those methods can be swapped in without changing the route or workflow callers.

4. **Q: What happens step-by-step when a policyholder submits `POST /api/claims`?**
   - **A:** First, `register_claim_for_user` verifies the caller has role `POLICYHOLDER` and belongs to a business. Second, it runs `run_submission_checks`, which calls `MockPolicyCenter.check_validity` (policy is `ACTIVE` and `incident_date` is within `start_date`..`end_date`), `MockPolicyCenter.is_equipment_covered` (`policy_equipment` link exists), and `MockBillingCenter.get_account_status` (account is not `OVERDUE`). Third, if all checks pass, it generates a unique `CLM-XXXXXX` reference verified via `MockClaimCenter.register_claim`, inserts the `Claim` in `SUBMITTED` status, and writes the initial `ClaimEvent`.

5. **Q: How does the billing delinquency rule work in `MockBillingCenter`?**
   - **A:** For each `BillingRecord` on a policy, if `amount_paid >= amount_due`, the effective status is `PAID`. Otherwise, if `due_date < on_date`, the record is `OVERDUE`; if `due_date >= on_date`, it is `DUE`. If any record is `OVERDUE`, the account status is `OVERDUE` and claim registration is rejected with HTTP `422`.

6. **Q: How do you prevent a policyholder from approving their own claim via the API?**
   - **A:** In [`transitions.py`](file:///Users/ishaan/equipsure/backend/app/workflow/transitions.py#L49-L69), `POLICYHOLDER_ACTIONS` contains only `ClaimStatus.WITHDRAWN`. `check_transition` checks `if actor_role == UserRole.POLICYHOLDER and target not in POLICYHOLDER_ACTIONS` and raises `TransitionError`, which returns HTTP `422`.

7. **Q: Why does EquipSure return `404 Not Found` instead of `403 Forbidden` when a policyholder accesses another business's claim?**
   - **A:** Returning `403` would confirm that a claim UUID or reference exists for another business (an information-disclosure vulnerability). Filtering by `business_id` inside `get_claim_for_user` and returning `404` ensures cross-tenant isolation without leaking resource existence.

8. **Q: How is the audit trail in `claim_events` protected against tampering?**
   - **A:** Migration `0001_initial_schema.py` installs a PostgreSQL `BEFORE UPDATE OR DELETE` trigger (`trg_claim_events_append_only`) executing `prevent_claim_events_mutation()`, which aborts any `UPDATE` or `DELETE` statement on `claim_events` at the database engine level.

9. **Q: How does automatic document status synchronization work?**
   - **A:** Required documents are `INVOICE` and `PHOTO` (`checklist.py`). When a file is uploaded (`POST /api/claims/{id}/documents`), `sync_documents_status` checks which document types are present. If the claim is in `UNDER_VERIFICATION` and required documents are still missing, `SYSTEM` moves it to `DOCUMENTS_REQUIRED`. Once both `INVOICE` and `PHOTO` are present on a `DOCUMENTS_REQUIRED` claim, `SYSTEM` automatically moves it back to `UNDER_VERIFICATION`.

10. **Q: How does EquipSure validate uploaded files against malicious uploads?**
    - **A:** `validate_upload` in `documents.py` enforces a 10 MB stream limit (`413`), inspects the binary magic bytes of the file buffer (accepting only `%PDF-`, `\x89PNG\r\n\x1a\n`, or JPEG `\xff\xd8\xff`), verifies that the magic bytes match the declared `Content-Type`, computes a `SHA-256` hash, and saves the file under a random UUID/hex storage name with `X-Content-Type-Options: nosniff` on download.

11. **Q: How is officer assignment modeled in the database?**
    - **A:** Migration `0006_assignment_and_settlement.py` adds `assigned_officer_id` (FK to `users.id`) and `assigned_at` (`TIMESTAMPTZ`) to `claims`, enforced by `CheckConstraint("(assigned_officer_id IS NULL) = (assigned_at IS NULL)", name="ck_claims_assignment_pair")` so neither column can be set without the other.

12. **Q: What happens when an officer assigns an investigator to a claim in `UNDER_REVIEW` status?**
    - **A:** `assign_officer_to_claim` validates that the target user is an active `OPS` or `ADMIN` user, sets `assigned_officer_id` and `assigned_at`, and—when `move_to_investigation=True`—calls `change_claim_status` to transition `UNDER_REVIEW` → `INVESTIGATION_ASSIGNED`, recording the audit event and notifying the policyholder.

13. **Q: Can an officer reassign an investigator after a claim is `APPROVED`, `REJECTED`, or `SETTLED`?**
    - **A:** No. `TERMINAL_OR_POST_DECISION_ASSIGNMENT_STATUSES` blocks assignment on `APPROVED`, `REJECTED`, `SETTLEMENT_IN_PROGRESS`, `SETTLED`, `CLOSED`, and `WITHDRAWN` claims with HTTP `422`.

14. **Q: What validations are enforced when recording a simulated settlement?**
    - **A:** `record_claim_settlement` verifies that: (1) the caller is `OPS` or `ADMIN`, (2) no settlement already exists for the claim (`UniqueConstraint` on `claim_id`), (3) the claim is in `APPROVED` (or `SETTLEMENT_IN_PROGRESS`) status, (4) the currency is in `{'INR', 'USD', 'EUR', 'GBP'}` (default `INR`), and (5) `0 < amount <= min(claim.amount_claimed, policy.coverage_limit, MAX_CLAIM_AMOUNT)`.

15. **Q: Why does `POST /api/claims/{claim_id}/status` block direct transitions to `SETTLEMENT_IN_PROGRESS` and `SETTLED`?**
    - **A:** If an officer could change `claim.status` to `SETTLEMENT_IN_PROGRESS` or `SETTLED` through the generic `/status` endpoint, the claim could reach `SETTLED` without a corresponding `ClaimSettlement` row in `claim_settlements` (or leave an existing settlement row stuck in `IN_PROGRESS`). Blocking those two targets on `/status` forces all settlement state transitions through `POST /settlement` and `PATCH /settlement`.

16. **Q: How are rejection reasons stored and displayed?**
    - **A:** Every status transition requires a non-empty `explanation` stored in `claim_events`. When a claim is `REJECTED` (or subsequently `CLOSED`), `get_rejection_reason` queries the latest `ClaimEvent` where `new_status == 'REJECTED'` and exposes `rejection_reason` directly in `GET /api/claims/{claim_id}` and the `ClaimView` summary card, in addition to the full `ClaimHistoryPanel` timeline.

17. **Q: How does the Policy Assistant avoid hallucinating policy clauses?**
    - **A:** `assistant_retrieval.py` performs deterministic keyword retrieval over the approved `DEMO_CLAUSES`. `assistant.py` then validates the structured response (`AssistantResponse`) to ensure `advisory_only` is `True` and every ID in `cited_clause_ids` is a subset of the clauses actually retrieved for that query.

18. **Q: Where is the JWT token stored on the frontend, and why?**
    - **A:** It is held in React component state (`const [token, setToken] = useState<string | null>(null)` in `App.tsx`) and passed via the `Authorization: Bearer <token>` header in `apiFetch`. Storing it in memory rather than `localStorage` prevents persistent token extraction if a script injection occurs.

19. **Q: How do tests avoid corrupting the development database?**
    - **A:** `test_database.py` points `pytest` exclusively at `equipsure_test`, and `scripts/seed.py` has a guard (`check_not_test_database`) that refuses to run against `equipsure_test`. Furthermore, each test in `conftest.py` wraps its session in an outer transaction that rolls back on teardown.

20. **Q: What are the main limitations of the current prototype and how would you extend it?**
    - **A:** (1) Guidewire PolicyCenter, BillingCenter, and ClaimCenter are local database simulations rather than live REST integrations; (2) settlements are simulated records rather than real payment gateway transfers; (3) notifications are in-app rather than email/SMS/WebSocket push; and (4) the policy assistant uses keyword retrieval rather than vector embeddings (`pgvector`).

---

## 9. Limitations & Future Improvements

| Current Prototype Limitation | Recommended Production Evolution |
|---|---|
| **Simulated Guidewire adapters (`MOCK_*`)** | Implement live REST clients conforming to the `Protocol` interfaces in `backend/app/integrations/base.py` with OAuth2 client-credentials and circuit breakers. |
| **Simulated settlement records (`claim_settlements`)** | Integrate an asynchronous payout queue with webhook reconciliation (e.g., RazorpayX / Stripe Treasury / bank ISO-20022 batch files). |
| **In-app polling notifications** | Add WebSocket/SSE push notifications and transactional email/SMS alerts via background workers. |
| **Keyword-based policy clause retrieval** | Add `pgvector` embeddings in PostgreSQL for semantic clause retrieval while retaining strict citation allowlist validation. |
| **In-memory JWT without refresh rotation** | Add `HttpOnly`, `Secure`, `SameSite=Strict` refresh token cookies with short-lived in-memory access tokens. |

