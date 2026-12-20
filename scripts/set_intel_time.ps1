# Unified schedule updater for Personal AI Command Center
# Updates BOTH:
#   1) Antigravity scheduled automation ("Daily Intel Pull (6 Sources)")
#   2) Windows Task Scheduler safety net ("PersonalAI_CommandCenter_DailyIntel", StartWhenAvailable)
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File scripts\set_intel_time.ps1 -Time "09:00"
#   powershell -ExecutionPolicy Bypass -File scripts\set_intel_time.ps1 -Time "10:30"

param(
    [Parameter(Mandatory = $true)]
    [string]$Time,
    [string]$Timezone = "Africa/Cairo",
    [string]$SidecarId = "daily-intel-pull",
    [switch]$SkipWindows
)

$ErrorActionPreference = "Stop"

if ($Time -notmatch "^([01]\d|2[0-3]):([0-5]\d)$") {
    throw "Invalid -Time '$Time'. Use 24-hour HH:mm format (e.g., -Time '09:00' or -Time '10:30')."
}

$Parts = $Time.Split(":")
$Hour = [int]$Parts[0]
$Minute = [int]$Parts[1]
$CronExpr = "CRON_TZ=$Timezone $Minute $Hour * * *"

# 1) Update Antigravity automation sidecar.json
$SidecarPath = Join-Path $env:USERPROFILE ".gemini\config\sidecars\$SidecarId\sidecar.json"
if (-not (Test-Path $SidecarPath)) {
    throw "Antigravity automation config not found: $SidecarPath"
}

$JsonText = Get-Content -Path $SidecarPath -Raw -Encoding UTF8
$Config = $JsonText | ConvertFrom-Json
if (-not $Config.args -or $Config.args.Count -lt 1) {
    throw "Invalid automation config: missing args array in $SidecarPath"
}

$Config.args[0] = $CronExpr
$UpdatedJson = $Config | ConvertTo-Json -Depth 10
[System.IO.File]::WriteAllText($SidecarPath, $UpdatedJson + "`n", (New-Object System.Text.UTF8Encoding($false)))
Write-Host "Updated Antigravity automation '$($Config.display_name)' -> $CronExpr" -ForegroundColor Green

# 2) Update Windows Task Scheduler safety net (StartWhenAvailable)
if (-not $SkipWindows) {
    $SetupScript = Join-Path $PSScriptRoot "setup_schedule.ps1"
    if (-not (Test-Path $SetupScript)) {
        throw "Windows setup script not found: $SetupScript"
    }
    & $SetupScript -Time $Time
}
