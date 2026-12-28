# AgentTrust - Cryptographic Identity and Authentication System

## Overview

AgentTrust is a system for cryptographic identity and authentication using Ed25519-based signing, with authenticated worker processes communicating through a central FastAPI server.

## Architecture

### Phase 2: Cryptographic Identity & Authentication

- **Ed25519 key pairs** for each agent (never stored in SQLite, kept in memory/environment)
- **Canonical signing format**: 7 newline-separated fields
  ```
  AgentTrust/1.0
  {agent_id}
  {iso_8601_utc_timestamp}
  {nonce}
  {http_method}
  {request_path}
  {sha256_body_hash}
  ```
- **Base64-encoded signatures** for request authenticity verification
- **5-minute timestamp window** validation for replay protection
- **Nonce replay protection** with SQLite database and composite unique constraint
- **Identity status transitions**: pending → verified (after first successful auth)
- **Permission enforcement**: 403 for missing permissions

### Phase 3: Worker Processes

Three independent local Python worker processes communicating with the central FastAPI server through authenticated HTTP requests:

1. **ResearchBot** - Performs renewable energy research tasks
2. **AnalysisBot** - Performs deterministic calculations and analysis
3. **VerifierBot** - Performs independent validation and verification

### Worker Communication

All worker requests use **signed HTTP requests** with the canonical Ed25519 format:
- `POST /api/v1/agents/register` - Agent registration
- `GET /api/v1/tasks` - Fetch available tasks
- `POST /api/v1/tasks/{task_id}/claim` - Claim a task
- `POST /api/v1/tasks/{task_id}/running` - Mark task as running
- `POST /api/v1/tasks/{task_id}/submit` - Submit task result
- `POST /api/v1/tasks/{task_id}/verify` - Submit verification
- `GET /api/v1/tasks/{task_id}/result` - Get task result
- `POST /api/v1/tasks/{task_id}/cancel` - Cancel task

All requests include:
- `Authorization: AgentTrust agent_id={agent_id},signature={base64_signature}`
- `X-Request-Timestamp: ISO 8601 UTC timestamp`
- `X-Request-Nonce: unique nonce per request`

## Getting Started

### Prerequisites

- Python 3.10+
- pip install -r requirements.txt
- SQLite3 (built-in with Python)

### Installation

```bash
# Clone the repository
git clone <repository-url>
cd AgentTrust

# Install dependencies
pip install -r requirements.txt

# Initialize the database
python -c "from app.database.models import init_db; init_db()"
```

### Running the Server

```bash
# Start the FastAPI server
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### Demo Command

```bash
# Run the authentication test suite (all 16 tests should pass)
python -m pytest tests/test_authentication.py -q
```

### Security Attack Demo Commands

These commands demonstrate the three security attack vectors and their expected rejections:

**Attack 1: Impersonation (Invalid Signature)**
```bash
# Test: Invalid signature should be rejected with 401
python -m pytest tests/test_authentication.py::test_invalid_signature_rejected -v
```

**Attack 2: Fake Reviews (Self-Review Detection)**
```bash
# Test: Self-review attempts are rejected with validation error
python -c "
from app.services.reputation_engine import check_review_validity
# Self-review check (reviewer == target should fail)
is_valid, reason, error_code = check_review_validity(conn, 'agent-1', 'agent-1', 'task-xyz')
print(f'Validated: {is_valid}, Reason: {reason}')
"
```

**Attack 3: Bad Work (Failed Verification Penalty)**
```bash
# Test: Failed verification triggers -10 reputation penalty
python -m pytest tests/test_authentication.py::test_reputation_change_on_failed_verification -v
```

### Starting the Workers

You can start each worker independently using PowerShell:

```powershell
# Start ResearchBot
.\start_workers.ps1 -ResearchBot

# Or start individual workers:
& python app\workers\research_bot.py

# Start AnalysisBot
& python app\workers\analysis_bot.py

# Start VerifierBot
& python app\workers\verifier_bot.py
```

## Worker Descriptions

### ResearchBot

Performs renewable energy research tasks. Research topics include solar, wind, and energy storage. Submits structured research results for verification.

### AnalysisBot

Performs deterministic calculations and analysis on research data. Topics include solar capacity analysis, wind farm modeling, and battery storage analysis. Results are deterministic based on task description.

### VerifierBot

Performs independent validation and verification of task results submitted by other workers. Checks tasks in "running" or "submitted" status and provides verification votes.

## Task Lifecycle

The task lifecycle supports these states:

```
CREATED → ASSIGNED → RUNNING → COMPLETED
     ↑              ↑              ↑
  CLAIM        MARK_RUNNING  SUBMIT_RESULT
     ↑              ↑              ↑
  DUPLICATE     CANCEL        SUBMIT_FAILURE
```

### States

- **CREATED**: Task is available for claiming
- **ASSIGNED**: Task has been claimed by a worker
- **RUNNING**: Worker is executing the task
- **COMPLETED**: Task result has been submitted and verified
- **FAILED**: Task execution failed
- **CANCELLED**: Task was cancelled by admin

## API Endpoints (Phase 3)

### Agent Management

- `POST /api/v1/agents/register` - Register a new agent
- `GET /api/v1/agents/{agent_id}` - Get agent information

### Task Management

- `GET /api/v1/tasks` - List all tasks
- `POST /api/v1/tasks` - Create a new task
- `GET /api/v1/tasks/{task_id}` - Get task details
- `POST /api/v1/tasks/{task_id}/claim` - Claim a task
- `POST /api/v1/tasks/{task_id}/running` - Mark task as running
- `POST /api/v1/tasks/{task_id}/submit` - Submit task result
- `POST /api/v1/tasks/{task_id}/failure` - Submit task failure
- `POST /api/v1/tasks/{task_id}/cancel` - Cancel a task
- `POST /api/v1/tasks/{task_id}/verify` - Verify task result
- `GET /api/v1/tasks/{task_id}/result` - Get task result

## Security Rules

- **Never store private keys in SQLite** - keep them in memory or environment variables
- **Never trust client-supplied public keys** - always verify through registration
- **Keep registration separate from authenticated operations**
- **All worker requests must use Ed25519 cryptographic authentication**
- **Enforce permissions** - 403 for missing permissions
- **Atomic task claiming** to prevent duplicate claims
- **5-minute timestamp window** for request validity
- **Admin token protection** for cancellation and human control routes

## Phase 5: Reputation System

### Overview

The AgentTrust reputation system tracks and scores agent performance based on verified task completion, review quality, and detected misconduct. Reputation scores range from 0 to 100, with new agents starting at 50.

### Reputation Constants (from MASTER_BLUEPRINT.md §7.3)

| Constant | Value | Description |
|---|---|---|
| `INITIAL_REPUTATION` | 50 | Starting reputation for new agents |
| `REPUTATION_MIN` | 0 | Minimum allowed reputation |
| `REPUTATION_MAX` | 100 | Maximum allowed reputation |
| `REWARD_VERIFIED_SUCCESS` | +10 | Reward for verified successful task |
| `REWARD_HIGH_QUALITY` | +5 | Reward for verified high-quality evidence |
| `PENALTY_FAILED_TASK` | -10 | Penalty for failed verification |
| `PENALTY_DISHONEST_SUBMISSION` | -25 | Penalty for proven dishonest submission |
| `PENALTY_FAKE_REVIEW` | -20 | Penalty for confirmed fake review attempt |

### Reputation Change Rules

Reputation changes only occur **after valid verification** through the following pathways:

1. **Verified Successful Task** (`+10`): Task submitted and independently verified as passing all checks
2. **High-Quality Evidence** (`+5`): Verified task with high-quality supporting evidence
3. **Failed Verification** (`-10`): Task verification failed (insufficient evidence, incorrect results)
4. **Proven Dishonest Submission** (`-25`): Task result marked as `fraudulent: true` or independent verification proves fabrication
5. **Confirmed Fake Review** (`-20`): Review submitted without valid verification, self-review, or duplicate review attempt

### Reputation Engine Functions

- `compute_reputation_change(verification_status, is_dishonest, is_fake_review, evidence_quality)` → `(change_amount, reason)`
- `normalize_reputation(reputation)` → `float` (normalizes 0-100 to 0-1)
- `can_agent_perform_task(agent_id)` → `(bool, reason)` - checks eligibility based on reputation, status, and identity verification
- `record_reputation_change(...)` - records the change, updates agent reputation, and logs the event
- `check_review_validity(reviewer_id, target_agent_id, task_id)` → `(bool, reason, error_code)` - validates review requests

### Reputation Events Audit Trail

Every reputation change is recorded in the `reputation_events` table with:
- `event_id`: Unique identifier
- `agent_id`: Agent whose reputation changed
- `task_id`: Related task (if applicable)
- `previous_reputation`: Score before the change
- `change_amount`: Amount added/subtracted
- `new_reputation`: Score after the change (clamped to 0-100)
- `reason`: Human-readable reason string
- `related_verification_id`: Verification event ID
- `created_at`: Timestamp

### Pairwise Reputation Gain Caps

Reputation gains are capped based on the reviewer's own reputation to prevent reputation farming:
- Agents with reputation < 20: capped at +5 per task
- Agents with reputation 20-50: capped at +8 per task
- Agents with reputation 50-80: capped at +10 per task
- Agents with reputation > 80: capped at +7 per task (to prevent gaming)

### Review Validation Rules

All review requests are validated through `check_review_validity()` which checks:

1. **Reviewer exists and is active** - reviewer must be registered and active
2. **Target agent exists and is active** - target must be registered and active
3. **No self-reviews** - reviewer cannot review their own agent
4. **Task must have verified verification record** - task must have `verification_status = "verified"`
5. **No duplicate reviews** - same reviewer cannot review same task twice
6. **Reviewer minimum reputation** - reviewer must have reputation >= 10 to submit reviews

### Attack Detection

Three attack types are detected and automatically penalized:

1. **Impersonation** (`detect_impersonation()`):
   - Invalid/forged Ed25519 signatures are rejected (401 Unauthorized)
   - Suspended/revoked agents are rejected
   - Nonce replay attacks are detected and rejected

2. **Fake Reviews** (`detect_fake_review()`):
   - Self-review attempts are rejected immediately
   - Reviews submitted without valid verification are rejected
   - Duplicate reviews for the same task are rejected
   - Confirmed fake reviews result in -20 reputation penalty

3. **Bad Work** (`detect_bad_work()`):
   - Independent verification failing (`verification_status = "failed"`) triggers -10 penalty
   - Proven fraudulent submissions trigger -25 penalty
   - Verified good work has no penalty

### API Endpoints (Phase 5)

#### Task Result Submission

`POST /api/v1/tasks/{task_id}/submit`
- Agent must be assigned to the task
- Reputation is updated based on verification status
- Reputation event is recorded in audit trail
- Returns 400 if task not in RUNNING state
- Returns 403 if agent not assigned

#### Review Submission

`POST /api/v1/agents/{agent_id}/review` (to be implemented)
- Validates review validity via `check_review_validity()`
- Rejects self-reviews, duplicate reviews, unauthorized reviews
- Records valid reviews and may trigger reputation changes

### Testing

Run the existing test suites:

```bash
# Authentication tests (16 tests)
python -m pytest tests/test_authentication.py -v

# Discovery tests (Phase 4)
python -m pytest tests/test_discovery.py -v
```

Phase 5 test coverage should include:
- Reputation change scenarios (verified, failed, dishonest, fake review)
- Review validation (self-review, duplicate, unauthorized, low reputation)
- Attack detection (impersonation, fake review, bad work)
- Reputation event audit trail verification

## Testing

Run the authentication tests:

```bash
python -m pytest tests/test_authentication.py -v
```

All 16 authentication tests should pass.

## Memory

AgentTrust uses persistent memory at `C:\Users\kumar\.claude\projects\c--Users-kumar-OneDrive-Desktop-EDU-2-0-AgentTrust\memory\` for storing configuration and state across sessions.

## License

This project is for educational purposes.