Fix summary for AgentTrust authentication tests

## Issues Fixed

### 1. Duplicate fixture definitions (`tests/test_authentication.py`)
The test file had duplicate `override_db` and `client` fixtures defined twice (lines 21-31 and 34-44). Removed the duplicates, keeping one of each.

### 2. Missing import `check_agent_permission` (`app/api/agents.py`)
Added `check_agent_permission` to the imports from `app.database.models` so that the permission-checking dependencies can use it.

### 3. Connection scope in permission dependencies (`app/api/agents.py`)
Fixed two dependencies where `check_agent_permission` was being called outside the `with managed_conn()` block, causing the connection to be closed:

- **`check_permission`** (line 292-294): Moved the `check_agent_permission` call inside the connection context so the connection is still active.
- **`make_permission_dependency`** (line 358): Same fix — kept the permission check inside the `with managed_conn()` block.

## Result

All 16 authentication tests now pass:
- Tests 1-12: Request authentication, signature verification, nonce replay protection, agent status checks
- Tests 13-14: Permission enforcement (insufficient/correct permission)
- Tests 15-16: Identity status transitions

Status: 16/16 tests passing