import sys
sys.path.insert(0, '.')

from app.services.reputation_engine import compute_reputation_change, normalize_reputation

# Test compute_reputation_change
print("=== Testing compute_reputation_change ===")

# Test verified success
change, reason = compute_reputation_change("verified")
print(f"verified: change={change}, reason={reason}")
assert change == 10, f"Expected 10, got {change}"
assert reason == "verified_successful_task", f"Expected verified_successful_task, got {reason}"

# Test failed verification
change, reason = compute_reputation_change("failed")
print(f"failed: change={change}, reason={reason}")
assert change == -10, f"Expected -10, got {change}"
assert reason == "failed_verification", f"Expected failed_verification, got {reason}"

# Test no verification (default)
change, reason = compute_reputation_change(None)
print(f"None: change={change}, reason={reason}")
assert change == 0, f"Expected 0, got {change}"
assert reason == "no_verification", f"Expected no_verification, got {reason}"

# Test dishonest submission
change, reason = compute_reputation_change("verified", is_dishonest=True)
print(f"verified+dishonest: change={change}, reason={reason}")
assert change == -25, f"Expected -25, got {change}"
assert reason == "proven_dishonest_submission", f"Expected proven_dishonest_submission, got {reason}"

# Test fake review
change, reason = compute_reputation_change("verified", is_fake_review=True)
print(f"verified+fake_review: change={change}, reason={reason}")
assert change == -20, f"Expected -20, got {change}"
assert reason == "confirmed_fake_review", f"Expected confirmed_fake_review, got {reason}"

# Test high quality evidence
change, reason = compute_reputation_change("verified", evidence_quality="high")
print(f"verified+high_quality: change={change}, reason={reason}")
assert change == 5, f"Expected 5, got {change}"
assert reason == "verified_high_quality", f"Expected verified_high_quality, got {reason}"

print("\n=== Testing normalize_reputation ===")
# Test normalization
assert normalize_reputation(100) == 1.0
assert normalize_reputation(50) == 0.5
assert normalize_reputation(0) == 0.0
assert normalize_reputation(75) == 0.75
assert normalize_reputation(25) == 0.25
print("normalize_reputation: All tests passed")

print("\n=== All basic reputation engine tests passed! ===")
