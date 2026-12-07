# EquipSure — End-to-End College Evaluation Demo Script

> **Target Duration:** 12–15 minutes  
> **Architecture Honesty Note:** EquipSure demonstrates an equipment-breakdown insurance claim registration and tracking portal using **simulated local Guidewire PolicyCenter (`MOCK_POLICYCENTER`), BillingCenter (`MOCK_BILLINGCENTER`), and ClaimCenter (`MOCK_CLAIMCENTER`) adapters** backed by PostgreSQL. No live Guidewire instance is contacted and no real money is transferred.

---

## 1. Pre-Demo Environment Startup & Verification (Before Examiners Arrive)

Run these steps 5–10 minutes before the evaluation starts.

### 1.1 Start PostgreSQL (Docker)
From the repository root (`/Users/ishaan/equipsure`):
```bash
docker compose up -d
docker compose ps
```
- **Expected:** Container `db` shows status `healthy` on port `5432`.

### 1.2 Apply Migrations (`0001` through `0006`) and Seed Demo Data
In Terminal 1:
```bash
cd backend
source .venv/bin/activate
set -a; source ../.env; set +a
alembic upgrade head
PYTHONPATH=. python scripts/seed.py
```
- **Expected:** Alembic is at revision `0006` (`0006_assignment_and_settlement.py`) and `seed.py` prints `Seed guard passed. Target: equipsure.` with idempotent `created`/`exists` lines for `Hush Demo Cafe`, 3 demo users, 2 equipment items (`Commercial refrigerator`, `Commercial convection oven`), policy `DEMO-POL-0001`, 1 paid billing record, and 2 seeded claims (`DEMO-000001` in `SUBMITTED`, `DEMO-000002` in `UNDER_REVIEW`).

### 1.3 Start the FastAPI Backend (Terminal 1)
```bash
cd backend
source .venv/bin/activate
set -a; source ../.env; set +a
uvicorn app.main:app --port 8000 --reload
```
- **Verify:** Open `http://localhost:8000/api/health` (`{"status":"ok","service":"equipsure-api"}`) and `http://localhost:8000/docs` (FastAPI Swagger UI).

### 1.4 Start the React + TypeScript Frontend (Terminal 2)
```bash
cd frontend
npm run dev
```
- **Verify:** Open `http://localhost:5173`. Top header badge shows **`API status: ok (equipsure-api)`**.

### 1.5Prepare Demo Sample Files for Upload
Have two small valid files (< 10 MB) ready on your Desktop or Downloads folder:
1. A valid `.pdf` file (e.g., `repair_invoice.pdf` starting with `%PDF-`) for `INVOICE`.
2. A valid `.png` or `.jpg` image (e.g., `boiler_damage.png`) for `PHOTO`.

---

## 2. Verified Demo Accounts & Seeded Records

Passwords are never hardcoded in source files; they are read from your local `.env` when running `scripts/seed.py`:

| Role | Email (`scripts/seed.py`) | Password Variable in `.env` | Business Scope |
|---|---|---|---|
| **Policyholder (Café Owner)** | `cafe.owner@equipsure.demo` | `SEED_POLICYHOLDER_PASSWORD` | `Hush Demo Cafe` |
| **Claim Officer (`OPS`)** | `ops.officer@equipsure.demo` | `SEED_OPS_PASSWORD` | All businesses (`None`) |
| **Administrator (`ADMIN`)** | `admin@equipsure.demo` | `SEED_ADMIN_PASSWORD` | All businesses (`None`) |

**Seeded Policy & Equipment (`Hush Demo Cafe`):**
- **Policy:** `DEMO-POL-0001` (`ACTIVE`, coverage period `2026-01-01` to `2027-01-01`, coverage limit `50000.00`, deductible `500.00`, annual premium `1200.00` `PAID`).
- **Covered Equipment:**
  1. `Commercial refrigerator` (`REFRIGERATION`)
  2. `Commercial convection oven` (`COOKING`)

---

## 3. Claim Strategy for Irreversible Actions

Because claim status transitions are governed by a strict state machine and `claim_events` is append-only, **never reuse a single claim for mutually exclusive terminal outcomes** (`SETTLED` vs. `REJECTED` vs. `WITHDRAWN`). During the live demo, use **three separate claims**:

| Claim Track | Which Claim to Use | Lifecycle Demonstrated |
|---|---|---|
| **Track A (Happy Path to Settlement)** | **Newly registered Claim #1** (e.g. `CLM-000003`) | `SUBMITTED` → Document upload (`DOCUMENTS_REQUIRED` → `UNDER_VERIFICATION`) → `UNDER_REVIEW` → Officer Assignment (`INVESTIGATION_ASSIGNED`) → `DECISION_PENDING` → `APPROVED` → Simulated Settlement (`SETTLEMENT_IN_PROGRESS` → `SETTLED`) → `CLOSED` |
| **Track B (Policyholder Withdrawal)** | **Newly registered Claim #2** (e.g. `CLM-000004`) | `SUBMITTED` → Policyholder withdraws claim (`WITHDRAWN`) |
| **Track C (Officer Rejection)** | **Seeded Claim `DEMO-000002`** (starts in `UNDER_REVIEW`) | `UNDER_REVIEW` → `DECISION_PENDING` → `REJECTED` (with persisted rejection reason) → `CLOSED` |

---

## 4. Minute-by-Minute Live Demonstration Script (12–15 Minutes)

### Part 1 — Introduction & Policyholder Claim Registration (Minutes 0:00 – 3:30)

1. **Screen:** Open `http://localhost:5173/login`.
2. **Narration:**
   > *"EquipSure is a commercial café equipment-breakdown insurance claim portal aligned with Guidewire's three-core architecture: PolicyCenter for policy and equipment coverage verification, BillingCenter for premium and delinquency checks, and ClaimCenter for registration, investigation assignment, workflow, and settlement tracking. All Guidewire integrations are simulated locally against PostgreSQL and explicitly labeled as simulated."*
3. **Action — Sign in as Policyholder:**
   - Enter **Email:** `cafe.owner@equipsure.demo` and the `SEED_POLICYHOLDER_PASSWORD` from `.env`.
   - Click **Sign in**.
4. **Expected Result:**
   - Redirects to `/` (Dashboard).
   - Session bar displays: **`Signed in as Demo Cafe Owner (POLICYHOLDER)`**.
   - **Register new claim (simulated PolicyCenter & BillingCenter checks)** panel is visible (this panel is rendered only for `POLICYHOLDER`).
   - **Your claims** table lists `Hush Demo Cafe`'s existing claims (`DEMO-000001`, `DEMO-000002`).
5. **Action — Demonstrate Validation Guard (Out-of-Period Incident Date):**
   - In **Register new claim**:
     - **Policy:** `DEMO-POL-0001 (ACTIVE, 2026-01-01 to 2027-01-01)`
     - **Covered equipment:** `Commercial refrigerator (REFRIGERATION)`
     - **Incident date:** `2025-05-01` *(outside policy period)*
     - **Amount claimed:** `14500.00`
     - **Incident description:** `Compressor failure on main walk-in refrigerator unit.`
   - Click **Register claim**.
6. **Expected Result:**
   - Backend runs `run_submission_checks` (`MockPolicyCenter` + `MockBillingCenter`), rejects the submission with HTTP `422`, and displays an alert: **`Incident date is outside the policy period`**.
7. **Action — Register Track A Claim (`Claim #1`) & Track B Claim (`Claim #2`):**
   - Change **Incident date** to `2026-10-15` (within `2026-01-01` to `2027-01-01`) and click **Register claim**.
   - **Expected:** Status banner confirms: **`Registered claim CLM-XXXXXX (simulated PolicyCenter, BillingCenter, and ClaimCenter checks passed).`** The claim automatically loads into `ClaimView` below.
   - Register a second quick claim (**Track B** for withdrawal): set **Amount claimed** to `3200.00`, **Incident description** to `Steam wand valve leak — minor repair`, and click **Register claim**.

---

### Part 2 — Policyholder Withdrawal Demonstration on Track B (Minutes 3:30 – 5:00)

1. **Screen:** With **Track B** (the second newly registered claim) loaded in `ClaimView` (status: `SUBMITTED`):
2. **Action:**
   - Scroll to the **Withdraw claim** card (`ClaimStatusPanel` in `POLICYHOLDER` mode).
   - Point out that a policyholder cannot approve or advance a claim—only withdraw an open claim with a mandatory explanation.
   - Enter **Withdrawal reason:** `Repair cost is below our ₹500 deductible; handling internally.`
   - Click **Withdraw claim**.
3. **Expected Result:**
   - Status updates to **`WITHDRAWN`**.
   - The **Withdraw claim** card now states: **`Claims in WITHDRAWN status can no longer be withdrawn by the policyholder.`**
   - Scroll to **Claim status history** (`ClaimHistoryPanel`) to show two immutable events:
     1. `INITIAL → SUBMITTED` (`Policyholder`)
     2. `SUBMITTED → WITHDRAWN` (`Policyholder`) with the recorded withdrawal explanation.

---

### Part 3 — Document Upload, Checklist & Policyholder Messaging on Track A (Minutes 5:00 – 7:00)

1. **Action — Select Track A Claim:**
   - In the **Your claims** table at the top, click the reference button for **Track A** (the `14500.00` refrigerator claim in `SUBMITTED` status).
2. **Action — Inspect Checklist & Upload Supporting Documents:**
   - Scroll to **Documents (simulated data)** (`DocumentPanel`).
   - Point out the checklist box: **`Required: INVOICE, PHOTO`**, **`Missing: INVOICE, PHOTO`**.
   - Select **Document type:** `INVOICE`, choose your sample `.pdf` file, and click **Upload**.
   - Select **Document type:** `PHOTO`, choose your sample `.png`/`.jpg` file, and click **Upload**.
3. **Expected Result:**
   - Checklist box updates to **`Present: INVOICE, PHOTO`** and **`Complete`**.
   - Both files appear under **Uploaded evidence** with file size, timestamp, and **Download** button.
4. **Action — Post a Policyholder Message & Ask Policy Assistant:**
   - In **Messages** (`MessagesPanel`), type: `Uploaded the technician invoice and compressor photo. Please expedite review.` and click **Send**.
   - Scroll down to **Policy assistant (simulated, advisory only)** (`AssistantPanel`), type: `Is routine wear and tear covered under the policy?` and click **Ask**.
   - **Expected:** The assistant returns a cited answer referencing approved demo clauses (e.g., `CL-WEAR-01`) with `Advisory only: yes`.

---

### Part 4 — Officer Verification, AI Assessment & Investigator Assignment (Minutes 7:00 – 10:00)

1. **Action — Sign in as Claim Officer (`OPS`):**
   - Click **Logout** in the top navigation bar.
   - Sign in with **Email:** `ops.officer@equipsure.demo` and `SEED_OPS_PASSWORD` from `.env`.
2. **Action — Load Track A Claim & Review Verification Panels:**
   - Click the **Track A** claim in the **Your claims** table.
   - Inspect **Policy verification (simulated PolicyCenter)** and **Billing verification (simulated BillingCenter)** (`ClaimVerificationPanel`):
     - Policy badge shows **`Policy verified`** (`DEMO-POL-0001`, `ACTIVE`, incident within period, `Commercial refrigerator` covered, source `MOCK_POLICYCENTER`).
     - Billing badge shows **`Account eligible`** (`PAID`, business-rule result `ELIGIBLE`, source `MOCK_BILLINGCENTER`).
   - In **Documents (simulated data)**, click **Download** on the uploaded `INVOICE` PDF to demonstrate officer document review.
3. **Action — Run Advisory AI Claim Assessment:**
   - In **AI assessment (simulated, advisory only)** (`AssessmentPanel`), click **Request assessment**.
   - **Expected:** Displays structured summary, cited clause IDs, missing items, inconsistencies, recommendation, and `Advisory only: yes`.
4. **Action — Advance Claim to `UNDER_REVIEW` and Assign Investigator:**
   - In **Change status (OPS)** (`ClaimStatusPanel`):
     - Select `UNDER_VERIFICATION`, enter explanation `Initial intake complete; checklist verified.`, and click **Change status**.
     - Next, select `UNDER_REVIEW`, enter explanation `Policy, billing, and documents verified; ready for technical review.`, and click **Change status**.
   - Now inspect **Officer & investigator assignment (OPS)** (`OfficerAssignmentPanel`):
     - Select **`Demo Ops Officer (OPS · ops.officer@equipsure.demo)`** (or `Demo Administrator`).
     - Enter **Assignment note:** `Inspect walk-in refrigerator compressor assembly and verify serial number.`
     - Leave **Advance status from UNDER_REVIEW to INVESTIGATION_ASSIGNED** checked.
     - Click **Assign officer**.
5. **Expected Result:**
   - Claim status transitions to **`INVESTIGATION_ASSIGNED`**.
   - Claim summary card and dashboard table now display **Assigned officer: `Demo Ops Officer (OPS)`** and the **Assigned at** timestamp.
   - **Claim status history** records the assignment and status transition event.

---

### Part 5 — Claim Approval & Simulated Settlement Tracking on Track A (Minutes 10:00 – 12:30)

1. **Action — Move to `DECISION_PENDING` and `APPROVED`:**
   - In **Change status (OPS)**:
     - Select `DECISION_PENDING`, enter explanation `Field inspection confirmed sudden electrical short in compressor.`, and click **Change status**.
     - Select `APPROVED`, enter explanation `Covered sudden breakdown confirmed under DEMO-POL-0001.`, and click **Change status**.
2. **Expected Result:**
   - Claim status is now **`APPROVED`**.
   - Point out two Phase 4 safeguards visible on screen:
     1. **Officer & investigator assignment (OPS)** is now locked: **`Assignment is locked because the claim is in APPROVED status.`**
     2. **Change status (OPS)** directs the officer: **`Use the Settlement tracking panel to initiate or complete settlement for this claim.`** (Officers cannot bypass settlement records via the generic status dropdown.)
3. **Action — Demonstrate Settlement Validation & Initiate Simulated Settlement (`INR`):**
   - Scroll to **Settlement tracking (MOCK_CLAIMCENTER · simulated)** (`SettlementPanel`).
   - First, enter **Settlement amount (`₹`):** `20000.00` (which exceeds the `14500.00` claimed amount) and click **Record simulated settlement**.
   - **Expected:** Rejected with HTTP `422`: **`Settlement amount cannot exceed claimed amount (14500.00)`**.
   - Next, enter **Settlement amount (`₹`):** `14000.00` (claimed `14500.00` less `500.00` deductible), **Currency:** `INR (₹)`, **Settlement notes:** `Approved compressor replacement less ₹500 deductible.`, leave **Complete settlement immediately** unchecked, and click **Record simulated settlement**.
4. **Expected Result:**
   - Generates a unique settlement reference (`STL-000001`), sets settlement status to `IN_PROGRESS`, and transitions the claim to **`SETTLEMENT_IN_PROGRESS`**.
5. **Action — Complete Settlement & Close Claim:**
   - In **Complete in-progress settlement (OPS)** inside `SettlementPanel`, enter **Completion notes:** `Simulated NEFT payout batch confirmed.` and click **Mark settlement as SETTLED**.
   - **Expected:** Settlement status becomes **`SETTLED`** with a `Settled at` timestamp, and claim status transitions to **`SETTLED`**.
   - In **Change status (OPS)**, select `CLOSED`, enter `Settlement completed and file archived.`, and click **Change status**.

---

### Part 6 — Claim Rejection Demonstration on Track C & Policyholder Notifications (Minutes 12:30 – 14:30)

1. **Action — Reject Seeded Claim `DEMO-000002` (Track C):**
   - Select **`DEMO-000002`** (currently in `UNDER_REVIEW`) from the **Your claims** table.
   - In **Change status (OPS)**, select `DECISION_PENDING` with explanation `Reviewing convection oven maintenance logs.` and click **Change status**.
   - Next, select `REJECTED` with explanation `Failure caused by routine wear and lack of scheduled descaling (excluded under Clause CL-WEAR-01).` and click **Change status**.
2. **Expected Result:**
   - Claim status becomes **`REJECTED`**.
   - The top **Claim (simulated data)** summary card now displays **Rejection reason:** `Failure caused by routine wear and lack of scheduled descaling (excluded under Clause CL-WEAR-01).`
   - **Settlement tracking** panel confirms no settlement can be created for a `REJECTED` claim.
3. **Action — Verify Policyholder Notifications:**
   - Click **Logout** and sign back in as **`cafe.owner@equipsure.demo`**.
   - Click **Notifications** in the top navigation bar (`/notifications`).
   - **Expected:** Chronological unread notifications appear for every status change across the demo claims (`Claim CLM-XXXXXX is now Under Verification`, `... Approved`, `... Settled`, `Claim DEMO-000002 is now Rejected`, etc.). Click **Mark as read** on one notification to show read-state persistence.

---

## 5. Backup Plan If Any Step Fails During Live Evaluation

| Scenario | Immediate Recovery Action |
|---|---|
| **Accidental terminal transition on a demo claim** | Log in as `cafe.owner@equipsure.demo` and register a fresh claim via **Register new claim** (`POST /api/claims` takes < 5 seconds and creates a clean `SUBMITTED` claim with a new `CLM-XXXXXX` reference). |
| **Frontend shows `API unreachable`** | Check Terminal 1 (`uvicorn app.main:app --port 8000 --reload`) and Docker (`docker compose ps`). Refresh `http://localhost:5173`. |
| **Document upload rejected (`422`)** | Ensure the selected file is a real `.pdf`, `.png`, or `.jpg` whose binary header matches its MIME type (`validate_upload` inspects magic bytes, not file extensions). |
| **Browser UI state looks stale** | Click the claim row in **Your claims** or click **Load claim** in `ClaimView` to re-fetch `/api/claims/{id}` and all child panels. |
| **Swagger API fallback** | Open `http://localhost:8000/docs` to demonstrate any endpoint directly via FastAPI's interactive OpenAPI interface. |

