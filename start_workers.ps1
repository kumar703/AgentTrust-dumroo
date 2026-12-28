# PowerShell commands to start each worker independently

# Start ResearchBot
Write-Host "Starting ResearchBot..." -ForegroundColor Cyan
& python app\workers\research_bot.py

# Start AnalysisBot (in a separate PowerShell window/process)
Write-Host "Starting AnalysisBot..." -ForegroundColor Cyan
& python app\workers\analysis_bot.py

# Start VerifierBot (in a separate PowerShell window/process)
Write-Host "Starting VerifierBot..." -ForegroundColor Cyan
& python app\workers\verifier_bot.py
