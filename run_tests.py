import subprocess
import sys

cwd = r"C:\Users\kumar\OneDrive\Desktop\EDU 2.0\AgentTrust"
result = subprocess.run(
    [sys.executable, "-m", "pytest", "tests/test_authentication.py", "-v", "--tb=short"],
    cwd=cwd,
    capture_output=True,
    text=True,
)

print("STDOUT:", result.stdout[-3000:] if len(result.stdout) > 3000 else result.stdout)
print("STDERR:", result.stderr[-2000:] if len(result.stderr) > 2000 else result.stderr)
print("RC:", result.returncode)
