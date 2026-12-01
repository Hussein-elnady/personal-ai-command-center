# One-click Windows Task Scheduler setup for Personal AI Command Center
# Runs daily at 08:00 AM: fetches new PubMed/arXiv/GitHub/HN items, rebuilds the dashboard,
# and sends a concise Telegram flash brief (if Telegram is configured in Settings).

$Root = Split-Path -Parent $PSScriptRoot
$TaskName = "PersonalAI_CommandCenter_DailyIntel"
$Script = "python `"$Root\scripts\fetch_external_intel.py`"; python `"$Root\scripts\build_dashboard.py`"; python -c `"import sys, json, pathlib; sys.path.insert(0, r'$Root\scripts'); import ai_and_notify as n; d = json.loads(pathlib.Path(r'$Root\state\latest_external_intel.json').read_text(encoding='utf-8')); c = d.get('counts', {}); n.send_telegram(f'Daily Command Center Brief Ready:\n- Research (PubMed/arXiv): {c.get(\"pubmed_europepmc\",0)+c.get(\"arxiv\",0)}\n- GitHub Repos: {c.get(\"github\",0)}\n- Tech/HN: {c.get(\"hackernews\",0)+c.get(\"engineering_blogs\",0)}')`""

$Action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -WindowStyle Hidden -Command `"$Script`""
$Trigger = New-ScheduledTaskTrigger -Daily -At 8:00AM
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Force
Write-Host "Scheduled Task '$TaskName' registered successfully for 08:00 AM daily (Root: $Root)!" -ForegroundColor Green
