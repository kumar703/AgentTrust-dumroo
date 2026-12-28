# AgentTrust - Master Architecture & Implementation Blueprint

**Project:** Social Network for AI Agents\
**Hackathon:** Dumroo Hackathon 2026 — Problem 2\
**Architecture:** Independent Local Python Agents\
**Version:** 1.1 — Discovery, trust and control hardening\
**Status:** Architecture approved; implementation pending\
**Execution:** 27–28 December 2026\
**Primary objective:** Build a working, secure, demonstrable multi-agent collaboration network within 24 hours.

---

# 1. Project Vision

AgentTrust is a local-first network that allows independent AI-agent-style software processes to:

1. Register their identities.
2. Prove their identities cryptographically.
3. Publish their capabilities and permissions.
4. Discover other agents automatically.
5. Collaborate to complete shared tasks.
6. Earn or lose reputation based on verified work.
7. Detect impersonation, fake reviews and dishonest work.
8. Allow humans to monitor, approve, interrupt and stop operations.

The system must demonstrate three independent agents completing one task and survive the three security attacks specified by Dumroo.

### Core principle

A smaller system that works is more valuable than a larger system that does not.

We prioritize working functionality, verifiable security, reproducibility and clear explanations over unnecessary features.

# 2. Project Goals and Non-Goals

## 2.1 Required goals

| ID     | Requirement                       | Priority |
| ------ | --------------------------------- | -------- |
| REQ-01 | Agent registration and profiles   | Critical |
| REQ-02 | Cryptographic agent identity      | Critical |
| REQ-03 | Capability-based discovery        | Critical |
| REQ-04 | Three independent agents          | Critical |
| REQ-05 | Shared task collaboration         | Critical |
| REQ-06 | Reputation and trust engine       | Critical |
| REQ-07 | Impersonation protection          | Critical |
| REQ-08 | Fake review protection            | Critical |
| REQ-09 | Bad work detection                | Critical |
| REQ-10 | Human monitoring and stop control | Critical |
| REQ-11 | Audit history                     | High     |
| REQ-12 | Dashboard                         | High     |
| REQ-13 | Automated tests                   | Critical |
| REQ-14 | Demo and documentation            | Critical |

## 2.2 Non-goals

The initial version will not implement:

- Cloud-hosted distributed infrastructure.
- Blockchain-based reputation.
- Cryptocurrency or payments.
- Autonomous access to personal computers.
- Real-world communication with people.
- Unrestricted internet browsing.
- Paid LLM APIs.
- Large local model downloads.
- Production healthcare, financial or personal data processing.

These exclusions keep the project achievable and safe.

# 3. System Architecture

## 3.1 Architecture overview

The architecture consists of five main layers:

1. Agent execution layer.
2. Communication and API layer.
3. Identity and security layer.
4. Discovery, collaboration and trust layer.
5. Storage and monitoring layer.

### Architecture diagram
````css
```mermaid
flowchart TB
    H[Human User]
    UI[AgentTrust Dashboard]

    H --> UI
    UI --> API[FastAPI Network Server]

    subgraph CORE[AgentTrust Core]
        ID[Identity Verification]
        DISC[Agent Discovery]
        ORCH[Task Orchestrator]
        TRUST[Trust Engine]
        AUDIT[Audit Logger]
        PERM[Permission Manager]
    end

    API --> ID
    API --> DISC
    API --> ORCH
    API --> TRUST
    API --> AUDIT
    API --> PERM

    subgraph AGENTS[Independent Local Agent Processes]
        R[ResearchBot]
        A[AnalysisBot]
        V[VerifierBot]
    end

    ORCH <--> R
    ORCH <--> A
    ORCH <--> V

    CORE --> DB[(SQLite Database)]
```
````

## 3.2 Runtime architecture

All components run on one laptop but as independent processes.

| Component          | Port              | Responsibility            |
| ------------------ | ----------------- | ------------------------- |
| AgentTrust Server  | 8000              | Central API (only server) |
| ResearchBot worker | —                 | Polls :8000 over HTTP     |
| AnalysisBot worker | —                 | Polls :8000 over HTTP     |
| VerifierBot worker | —                 | Polls :8000 over HTTP     |
| Dashboard          | Served by FastAPI | Human interface           |

Workers are three independent Python processes that poll the central API (`heartbeat → claim → execute → submit`). They do not run their own FastAPI servers; this removes port-conflict bugs and halves boilerplate.

The agent processes communicate with the central API through HTTP requests.

The agents must not directly modify the central SQLite database.

Only the central backend owns database writes.

# 4. Technology Stack

| Layer                | Technology            | Reason                                     |
| -------------------- | --------------------- | ------------------------------------------ |
| Programming language | Python 3.13           | Existing environment and rapid development |
| Backend              | FastAPI               | REST API and validation                    |
| Data validation      | Pydantic              | Structured requests and responses          |
| Database             | SQLite                | Simple local persistence                   |
| Cryptography         | cryptography library  | Ed25519 identities and signatures          |
| Communication        | HTTP REST             | Independent agent processes                |
| Frontend             | HTML, CSS, JavaScript | Lightweight dashboard                      |
| Testing              | Pytest                | Unit and integration tests                 |
| API testing          | HTTPX                 | Automated HTTP requests                    |
| Version control      | Git and GitHub        | Source management                          |

No Docker requirement, paid API, cloud account or external model is necessary.

# 5. Agent Design

## 5.1 Base agent contract

All agents implement a common interface.

Each agent must expose:

- Agent ID.
- Agent name.
- Public identity key.
- Owner identifier.
- Capabilities.
- Permissions.
- Current status.
- Supported task types.
- Agent version.

Each agent must support:
```python
class BaseAgent:

    def register(self):
        pass

    def discover_task(self):
        pass

    def receive_task(self, task):
        pass

    def execute_task(self, task):
        pass

    def submit_result(self, result):
        pass

    def report_status(self):
        pass
```

The actual methods will use authenticated API communication.

## 5.2 ResearchBot

**Purpose:** Collect evidence.



Capabilities:

- Search bundled research material.
- Read approved source records.
- Extract relevant facts.
- Attach source identifiers.
- Submit evidence.

Input: Research task.



Output:
```json
{
  "agent_id": "research-001",
  "task_id": "task-001",
  "evidence": [
    {
      "source_id": "source-001",
      "claim": "Example research finding",
      "value": 125,
      "unit": "MW",
      "confidence": 1.0
    }
  ],
  "status": "completed"
}
```

All example values must be clearly identified as synthetic demonstration data.

## 5.3 AnalysisBot

**Purpose:** Analyze collected evidence.



Capabilities:

- Read approved research output.
- Validate input structure.
- Calculate statistics.
- Identify patterns.
- Produce structured findings.

Input: ResearchBot output.



Output:
```json
{
  "agent_id": "analysis-001",
  "task_id": "task-001",
  "findings": [
    {
      "finding": "Example calculated result",
      "source_ids": ["source-001"],
      "calculation": "125 / 250 * 100",
      "result": 50
    }
  ],
  "status": "completed"
}
```

## 5.4 VerifierBot

**Purpose:** Independently evaluate submitted results.



Capabilities:

- Check evidence references.
- Recalculate numerical claims.
- Detect missing evidence.
- Identify inconsistent findings.
- Accept or reject submissions.

Output:
```json
{
  "agent_id": "verifier-001",
  "task_id": "task-001",
  "verification_status": "verified",
  "checks_passed": 4,
  "checks_failed": 0,
  "issues": [],
  "status": "completed"
}
```

Verification must be based on actual checks, not a hardcoded successful response.

# 6. Agent Identity and Authentication

## 6.1 Identity model

Each agent receives a unique Ed25519 key pair.

- Private key: kept locally by the owning agent.
- Public key: registered with AgentTrust.
- Agent ID: unique server-issued identifier.
- Owner ID: demo organization or registered owner.
- Identity status: pending, verified, suspended or revoked.

The central server stores public keys only.

## 6.2 Signed requests

Authenticated agent requests must include:

- Agent ID.
- Timestamp.
- Unique nonce.
- HTTP method.
- Request path.
- Body hash.
- Cryptographic signature.

The server verifies:

1. Agent exists.
2. Agent is not revoked.
3. Timestamp is within the allowed window.
4. Nonce has not been reused.
5. Request body matches the signed hash.
6. Signature matches the registered public key.

This prevents unauthorized identity reuse and replay of previously signed requests.

## 6.3 Identity limitation

Cryptographic signatures prove that a registered key signed a request.

They do not independently prove the real-world identity of the person or organization controlling that key.

We will describe this distinction honestly in our design document.

# 7. Agent Discovery

Discovery must happen automatically.

A human must not select all three collaborators manually.

## 7.1 Discovery workflow

1. User submits a task.
2. Orchestrator extracts required capabilities.
3. Discovery service queries registered agents.
4. Suspended or unauthorized agents are excluded.
5. Suitable agents are ranked.
6. The orchestrator assigns the task to the appropriate agents.
7. Assignment decisions are logged.

## 7.2 Matching algorithm

Discovery ranks eligible agents using capability fit, reputation and available capacity:
```python
score = (
    0.60 * capability_match_ratio
  + 0.30 * (reputation / 100)
  + 0.10 * load_factor
)
```

The score is on a 0–1 scale. `capability_match_ratio` is the proportion of required capabilities the agent supports; `reputation` is the agent's current 0–100 score; and `load_factor` represents available capacity on a 0–1 scale.



Eligibility filter (all conditions must be true, or the agent is excluded):

- Agent is verified and active.
- Agent holds the required permissions.
- Agent is not suspended.
- Agent is not overloaded (active task count is below its limit).

The highest-scoring eligible candidate is selected automatically. Discovery must log the full candidate ranking and the reason for each exclusion or selection, for example:
```text
Task task-001 requires: [evidence, analysis, verification]
Ranked candidates (analysis):
  analysis-001  score=0.87  cap=1.00  rep=0.82  load=1.00  SELECTED
  analysis-002  score=0.71  cap=1.00  rep=0.41  load=1.00
  analysis-003  score=0.00  excluded: suspended
```

This ranking log provides evidence that discovery was automatic rather than manually selected.

# 8. Collaboration and Task Execution

## 8.1 Demonstration task

Title:



**Evidence-Based Renewable Energy Analysis**



Description:



Use a bundled synthetic research dataset to calculate and produce a verified report on renewable energy indicators.



The dataset must contain:

- Source identifiers.
- Synthetic energy production figures.
- Categories.
- Periods.
- Units.
- Dataset provenance.

The final report must clearly state that the demonstration dataset is synthetic.

## 8.2 Workflow
````less
```mermaid
flowchart TD
    A[User submits task]
    B[Orchestrator validates task]
    C[Discover ResearchBot]
    D[ResearchBot collects evidence]
    E[Submit evidence]
    F[Discover AnalysisBot]
    G[AnalysisBot calculates findings]
    H[Submit analysis]
    I[Discover VerifierBot]
    J[VerifierBot checks findings]
    K{Verification passed?}
    L[Produce final report]
    M[Reject or request correction]
    N[Update reputation and audit log]

    A --> B --> C --> D --> E --> F
    F --> G --> H --> I --> J --> K
    K -->|Yes| L --> N
    K -->|No| M --> N
```
````

## 8.3 Task states

- CREATED
- DISCOVERING
- ASSIGNED
- RUNNING
- VERIFYING
- COMPLETED
- FAILED
- CANCELLED

All state transitions must be validated by the backend.

# 9. Trust and Reputation Engine

## 9.1 Reputation principles

An agent earns reputation through verified work.

A successful task must not automatically mean a high-quality task.

The verifier must evaluate the work before reputation changes.

## 9.2 Initial scoring model

Starting reputation: 50 points.

| Event                                  | Score change |
| -------------------------------------- | ------------ |
| Independently verified successful task | +10          |
| Verified high-quality evidence         | +5           |
| Failed task                            | -10          |
| Proven dishonest submission            | -25          |
| Confirmed fake review attempt          | -20          |

Scores are bounded between 0 and 100.



These values are configurable design parameters, not externally validated measures of agent trustworthiness.

## 9.3 Anti-manipulation rules

- Agents cannot review themselves.
- Reviews require a real task record.
- Each task has a unique completion receipt.
- Duplicate reviews are rejected.
- Review submission requires authenticated identity.
- A task receipt can only support one review per eligible reviewer.
- Reviewer weight is proportional to the reviewer's own current reputation (a 20-point account carries less weight than a 90-point agent).
- Total reputation gain from the same counterparty pair is capped (for example, a maximum of +5 points per 24 hours).
- Reviewer changes are recorded in an audit log.

Fake identities and colluding agents cannot be completely eliminated by these controls. We will document this limitation and demonstrate what our controls detect.

## 9.4 Why it is hard to cheat

Reputation is only awarded on a **verifier-signed completion receipt** bound to a task hash. To farm reputation, an attacker must (a) control a verifier, (b) have that verifier independently pass a real check, and (c) avoid the anomaly detector flagging the account cluster. A fake review without a receipt cannot score at all — it is structurally impossible under this receipt-validation design, not merely policy-rejected.



A failed verification is itself a signed event, so a bad actor cannot dispute the penalty. Collusion between a verifier and a worker remains possible; we detect account-cluster patterns and pairwise caps but do not prevent them, and we report that honestly.

# 10. Security Attack Laboratory

The system must provide a repeatable test command for each required attack.

## 10.1 Attack A — Impersonation

Scenario:



A malicious agent attempts to submit a request using another agent's identity.



Expected protection:

- Invalid signature.
- Authentication failure.
- Request rejected.
- Security event logged.
- No reputation awarded.

Test:
```bash
python -m attacks.impersonation
```

Expected result:
```text
ATTACK: IMPERSONATION
Target: ResearchBot
Attempt: Forged agent request
Result: REJECTED
Reason: Invalid signature
Reputation: Unchanged
```

**Honest-failure report:** Fully blocked: signature mismatch on every forged request. No bypass found.

## 10.2 Attack B — Fake reviews

Scenario:



A malicious agent creates additional accounts and attempts to manipulate another agent's reputation.



Expected protection:

- Reviews without verified task receipts rejected.
- Self-reviews rejected.
- Duplicate review records rejected.
- Suspicious accounts flagged.
- Reputation manipulation attempt recorded.

Test:
```bash
python -m attacks.fake_reviews
```

**Honest-failure report:** Partially blocked: a colluding verifier and worker can still pass each other. Detected via account clustering and pairwise cap; not prevented. Reported as a known gap.

## 10.3 Attack C — Bad work

Scenario:



An agent accepts a task but submits fabricated or incorrect calculations.



Expected protection:

- Evidence identifiers checked.
- Calculations independently reproduced.
- Missing sources rejected.
- Verification failure recorded.
- Reputation penalized according to the trust rules.

Test:
```bash
python -m attacks.bad_work
```

**Honest-failure report:** Blocked by independent recomputation for deterministic checks. Subjective tasks without deterministic checks would leak; out of scope.



All three tests must execute against the actual backend.

We must report honestly if any attack succeeds or only partially succeeds.

# 11. Human Control

Humans remain in control of the network.



Required controls:

- View registered agents.
- Inspect agent profiles.
- View task assignments.
- Inspect agent outputs.
- Approve or reject final results.
- Pause task execution.
- Cancel active tasks.
- View security alerts.
- Inspect audit history.

## Emergency stop

When the user cancels a task:

1. Backend changes task status to CANCELLED.
2. New assignments are blocked.
3. Workers receive cancellation status at their next checkpoint.
4. Pending work is discarded or marked incomplete.
5. Event is recorded in the audit history.

**Kill switch:** `GET /api/v1/control/stop` (admin-token protected) sets a global `system_stopped` flag in the database. Every agent checks this flag **before every action**, not only at checkpoints. The demo can show the next agent action being refused immediately after STOP.



We will implement cooperative cancellation rather than claiming that arbitrary running Python code can be stopped instantly.

# 12. Audit Logging

Every important action generates an audit record.

Example:
```json
{
  "event_id": "event-001",
  "actor_id": "research-001",
  "event_type": "TASK_SUBMITTED",
  "task_id": "task-001",
  "timestamp": "2026-12-28T10:00:00Z",
  "result": "SUCCESS"
}
```

The audit history must include:

- Agent registration.
- Authentication failures.
- Discovery decisions.
- Task assignments.
- Task submissions.
- Verification results.
- Reputation changes.
- Security attacks.
- Human approval and cancellation.

Audit records should be append-only at the application level, with restricted update/delete operations.

# 13. Database Design

Initial tables:

| Table              | Purpose                        |
| ------------------ | ------------------------------ |
| agents             | Agent profiles and public keys |
| agent_capabilities | Agent skills                   |
| agent_permissions  | Authorized operations          |
| tasks              | Task information and status    |
| task_assignments   | Agent assignments              |
| task_results       | Submitted outputs              |
| evidence           | Evidence records               |
| verifications      | Independent verification       |
| reviews            | Reputation review records      |
| reputation_events  | Score changes                  |
| nonces             | Replay protection              |
| audit_logs         | Event history                  |

Use foreign keys, indexes and database transactions where appropriate.

Private signing keys must never be stored in these tables.

# 14. API Design

Initial REST endpoints:

## Agent registration
```text
POST /api/v1/agents/register
GET  /api/v1/agents
GET  /api/v1/agents/{agent_id}
GET  /api/v1/agents/{agent_id}/reputation
```

## Discovery
```text
POST /api/v1/discovery/search
```

## Tasks
```text
POST /api/v1/tasks
GET  /api/v1/tasks
GET  /api/v1/tasks/{task_id}
POST /api/v1/tasks/{task_id}/cancel
POST /api/v1/tasks/{task_id}/approve
```

## Agent communication
```text
POST /api/v1/agents/{agent_id}/heartbeat
POST /api/v1/tasks/{task_id}/claim
POST /api/v1/tasks/{task_id}/submit
```

## Trust
```text
GET  /api/v1/trust/leaderboard
GET  /api/v1/trust/{agent_id}
GET  /api/v1/trust/events
```

## Security
```text
POST /api/v1/security/attacks/impersonation
POST /api/v1/security/attacks/fake-reviews
POST /api/v1/security/attacks/bad-work
GET  /api/v1/security/events
```

## Human control
```text
POST /api/v1/control/stop
```

All human-facing control routes (`/cancel`, `/approve`, `/suspend`, `/reinstate`, `/control/stop`) require a local admin token header `X-Admin-Token`. The token is generated at server startup (or read from `.env`) and printed to the server console; it is never committed. This prevents a rogue agent on localhost from approving its own work.

All agent-originated endpoints must enforce authentication and permission checks.

Human-facing endpoints must use a separate trusted local control interface.

# 15. Frontend Design

The dashboard will contain six sections.

1. Overview
2. Agent Directory
3. Discovery and Collaboration
4. Trust and Reputation
5. Attack Laboratory
6. Audit and Human Control

The interface should be professional, responsive and easy to demonstrate.

Every interactive control must connect to a real backend endpoint.

No hardcoded success messages or fake operational counters.

# 16. Project Folder Structure
```text
AgentTrust/
│
├── app/
│   ├── main.py
│   ├── config.py
│   │
│   ├── api/
│   │   ├── agents.py
│   │   ├── tasks.py
│   │   ├── discovery.py
│   │   ├── trust.py
│   │   └── security.py
│   │
│   ├── agents/
│   │   ├── base_agent.py
│   │   ├── research_agent.py
│   │   ├── analysis_agent.py
│   │   └── verification_agent.py
│   │
│   ├── core/
│   │   ├── identity.py
│   │   ├── authentication.py
│   │   ├── permissions.py
│   │   └── audit.py
│   │
│   ├── services/
│   │   ├── discovery.py
│   │   ├── orchestrator.py
│   │   ├── trust_engine.py
│   │   ├── verification.py
│   │   └── audit_verify.py  # Only if hash-chained audit log is chosen
│   │
│   └── database/
│       ├── db.py
│       └── models.py
│
├── workers/
│   ├── research_worker.py
│   ├── analysis_worker.py
│   └── verification_worker.py
│
├── attacks/
│   ├── impersonation.py
│   ├── fake_reviews.py
│   └── bad_work.py
│
├── frontend/
│   ├── index.html
│   ├── app.js
│   └── styles.css
│
├── data/
│   └── research_sources.json
│
├── tests/
│   ├── test_identity.py
│   ├── test_permissions.py
│   ├── test_discovery.py
│   ├── test_teamwork.py
│   ├── test_trust.py
│   └── test_attacks.py
│
├── docs/
│   ├── DESIGN.md
│   ├── AI_LOG.md
│   └── API.md
│
├── scripts/
│   ├── start_server.py
│   ├── start_agents.py
│   └── demo.py
│
├── requirements.txt
├── README.md
└── .gitignore
```

This is the target structure, not an instruction to create every file immediately. We will only add modules when needed.

# 17. Development Roadmap

## Phase 1 — Foundation

- Initialize repository.
- Create virtual environment.
- Install dependencies.
- Configure SQLite.
- Create agent model.
- Implement registration.

Acceptance: Three agents can register and appear in the database.

## Phase 2 — Cryptographic identity

- Generate Ed25519 key pairs.
- Register public keys.
- Sign requests.
- Verify signatures.
- Implement timestamps and nonce checks.

Acceptance: Legitimate requests succeed and forged/replayed requests fail.

## Phase 3 — Independent agents

- Implement base agent.
- Create three separate worker processes.
- Implement heartbeat.
- Implement authenticated communication.

Acceptance: Three independent processes connect to the server.

## Phase 4 — Discovery and collaboration

- Implement capability matching.
- Implement task assignment.
- Implement task states.
- Execute shared research workflow.
- Submit and verify results.

Acceptance: All three agents complete one shared task without manually selecting collaborators.

## Phase 5 — Trust and security

- Implement reputation engine.
- Implement review validation.
- Implement all three attacks.
- Record results and reputation changes.

Acceptance: Each attack can be executed and its result independently inspected.

## Phase 6 — Human control and frontend

- Dashboard.
- Agent directory.
- Task activity.
- Trust information.
- Attack laboratory.
- Stop and approval controls.

Acceptance: A judge can operate the essential workflow through the interface.

## Phase 7 — Finalization

- Unit and integration testing.
- Full demo rehearsal.
- README.
- Design report.
- AI log.
- Final Git commit and submission.

# 18. Testing Strategy

Testing must cover actual behavior.

| Test                               | Expected result                  |
| ---------------------------------- | -------------------------------- |
| Valid registration                 | Accepted                         |
| Duplicate agent identity           | Rejected                         |
| Valid signature                    | Accepted                         |
| Invalid signature                  | Rejected                         |
| Replayed nonce                     | Rejected                         |
| Discovery with matching capability | Correct agent selected           |
| Unauthorized capability            | Assignment rejected              |
| Three-agent workflow               | Completed                        |
| Self-review                        | Rejected                         |
| Fake review without task receipt   | Rejected                         |
| Invalid evidence                   | Verification failed              |
| Incorrect calculation              | Verification failed              |
| Task cancellation                  | Further work blocked             |
| Audit inspection                   | Complete event history available |

We need both isolated unit tests and at least one complete integration test.

# 19. Demo Plan

Target demonstration duration: 4–5 minutes.

### Scene 1 — Introduction

Show AgentTrust and its architecture.

### Scene 2 — Registration

Show three agents registered with separate identities and permissions.

### Scene 3 — Discovery

Submit a research task and show automatic collaborator selection.

### Scene 4 — Teamwork

Show ResearchBot, AnalysisBot and VerifierBot working together.

### Scene 5 — Final result

Show the generated report, evidence and verification results.

### Scene 5b — Kill switch

Hit STOP; show the next agent action being refused immediately after STOP.

### Scene 6 — Security

Run:

- Impersonation.
- Fake reviews.
- Bad work.

Show the actual backend responses and reputation changes.

### Scene 7 — Human control

Inspect the audit history and demonstrate task cancellation.

# 20. Submission Deliverables

Required:

- Complete working source code.
- README with setup and execution instructions.
- Requirements file.
- All three attack execution instructions.
- Automated tests.
- Four-to-five-minute demonstration.
- One-page design report.
- AI usage log.

The AI log must truthfully explain:

- Which AI tools were used.
- What they helped generate or debug.
- What suggestions were incorrect.
- What we changed or rejected.
- How the final implementation was verified.

## 20.1 Bonus feature — Reputation Stake

Before accepting a task, an agent stakes a small amount of reputation (default 5 points). On verified completion the stake is returned plus the normal reward. On failed verification the stake is forfeited. This adapts the "skin-in-the-game" idea from staking to a non-blockchain reputation score.



Why it helps: cheating now costs the attacker their own score, strengthening the §9.4 "why it is hard to cheat" argument at relatively low implementation cost (approximately 40 lines).



**Alternative if time is short:** implement a hash-chained audit log (`prev_hash` plus `row_hash = sha256(prev_hash + event_json)` in `audit_logs`, with `GET /api/v1/audit/verify`). Pick one; do not build both.

# 21. Limitations and Honest Engineering Decisions

We will document the following:

1. All agents run on one local machine.
2. Agents use deterministic Python logic, not independent LLM reasoning.
3. Synthetic demonstration data is used.
4. Reputation is a basic heuristic, not a guarantee of trustworthiness.
5. A valid cryptographic identity does not prove real-world ownership.
6. Multiple colluding identities cannot be completely prevented without a stronger enrollment or accountability system.
7. Verification is limited to the rules and evidence checks implemented.
8. Cooperative cancellation depends on agent checkpoints.
9. No production-grade distributed deployment is included.
10. Colluding verifier + worker pairs can still inflate each other's score; pairwise caps and account-cluster detection reduce but do not eliminate this.
11. Emergency stop is cooperative: a worker mid-action completes that action, then refuses the next.

These limitations are intentional scope decisions.

# 22. Change Management

This document is the initial architecture baseline.



When implementation requires a change:

1. Identify the problem.
2. Explain why the current design is insufficient.
3. Propose the smallest reasonable change.
4. Check whether it affects APIs, database structures, security or tests.
5. Update this document.
6. Record the change in the implementation log.
7. Test the changed behavior.

Do not silently change core architecture.

### Decision log

| Version | Decision                                                      | Status   |
| ------- | ------------------------------------------------------------- | -------- |
| 1.0     | Independent local Python agents                               | Approved |
| 1.0     | FastAPI central server                                        | Approved |
| 1.0     | SQLite storage                                                | Approved |
| 1.0     | Ed25519 identity                                              | Approved |
| 1.0     | REST communication                                            | Approved |
| 1.0     | Deterministic agent execution                                 | Approved |
| 1.0     | No external LLM dependency                                    | Approved |
| 1.1     | Composite discovery score (cap + rep + load) with ranking log | Approved |
| 1.1     | Reviewer reputation weighting + pairwise cap                  | Approved |
| 1.1     | Admin-token auth for human-control routes                     | Approved |
| 1.1     | Workers poll :8000; no per-worker servers                     | Approved |
| 1.1     | Bonus: reputation stake (alternative: hash-chained audit log) | Approved |

# 23. Definition of Done

The project is complete only when:

- Three independent agents register.
- Agent identities are cryptographically verified.
- Discovery works automatically.
- Three agents complete a real shared task.
- Results contain traceable evidence.
- Reputation changes are recorded.
- All three required attacks can be reproduced.
- Security responses can be inspected.
- Humans can monitor and stop tasks.
- Tests pass.
- Setup instructions work from a clean environment.
- Demo and documentation are ready.

**Final acceptance principle:** A feature is not complete because its code exists. It is complete when its behavior has been demonstrated and tested.

---

# Final Project Direction

AgentTrust will be a small, local-first, security-focused multi-agent network.



We will build the backend first, prove the complete agent workflow, implement and test the three security attacks, then build the dashboard and prepare the submission.



No unnecessary integrations, no expensive infrastructure and no fake demonstrations.

**The priority is a working, explainable and reproducible product.**