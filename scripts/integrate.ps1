#Requires -Version 5.1
<#
.SYNOPSIS
  Run the weekly integration and write reports/weekly/<week>.md.

.DESCRIPTION
  Intended to run on main, with a clean working tree.
  Steps: pull, full checks, optional headless demo, open PR list, report.
  Exit code 0 = green; 1 = red.

.EXAMPLE
  ./scripts/integrate.ps1

.EXAMPLE
  ./scripts/integrate.ps1 -Week 2026-W50 -SkipDemo
#>
[CmdletBinding()]
param(
    [string]$Week = "",
    [switch]$SkipTests,
    [switch]$SkipDemo,
    [string]$Python = "python",
    [switch]$AllowBranch,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

# gh writes hints to stderr; PS 5.1 turns redirected stderr into a terminating
# error under ErrorActionPreference=Stop. Run gh with Continue and keep stdout.
function Invoke-Gh {
    param([Parameter(Mandatory = $true)][string[]]$Arguments)
    $old = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $out = & gh @Arguments 2>$null
        $code = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $old
    }
    return @{ Output = $out; ExitCode = $code }
}

function Get-IsoWeek {
    param([datetime]$Date)
    # Work with date-only values: mixing in the current time of day makes
    # (thursday - jan1).Days truncate to one day less.
    $day = [int]$Date.Date.DayOfWeek
    if ($day -eq 0) { $day = 7 }
    $thursday = $Date.Date.AddDays(4 - $day)
    $year = $thursday.Year
    $jan1 = [datetime]::new($year, 1, 1)
    $week = [int][Math]::Floor((($thursday - $jan1).TotalDays) / 7) + 1
    return "{0}-W{1:D2}" -f $year, $week
}

function Get-Tail {
    param([string]$Text, [int]$Lines = 200)
    if ([string]::IsNullOrWhiteSpace($Text)) { return "(no output)" }
    $all = $Text -split "`r?`n"
    if ($all.Count -le $Lines) { return $Text }
    return (($all | Select-Object -Last $Lines) -join "`n")
}

$root = (& git rev-parse --show-toplevel 2>$null)
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($root)) {
    throw "Not inside a git repository."
}
Set-Location $root

if ([string]::IsNullOrWhiteSpace($Week)) {
    $Week = Get-IsoWeek (Get-Date)
}

$branch = (& git rev-parse --abbrev-ref HEAD 2>$null)
if (($branch -ne "main") -and (-not $AllowBranch)) {
    throw "Integration should run on main (current: $branch). Use -AllowBranch to override."
}

$dirty = & git status --porcelain
if ($dirty) {
    throw "Working tree is not clean; commit or stash before integration."
}

$remotes = @(& git remote)
$hasOrigin = $remotes -contains "origin"
if ($hasOrigin -and (-not $DryRun)) {
    Write-Host ">> git fetch origin"
    & git fetch origin
    if ($LASTEXITCODE -ne 0) { throw "git fetch failed." }
    if ($branch -eq "main") {
        Write-Host ">> git pull --ff-only origin main"
        & git pull --ff-only origin main
        if ($LASTEXITCODE -ne 0) { throw "git pull --ff-only failed." }
    }
}

$hasPyproject = Test-Path (Join-Path $root "pyproject.toml")
$testCode = 0
$testOutput = "(skipped)"
if (-not $SkipTests) {
    $devScript = Join-Path $root "scripts/dev.ps1"
    if (-not $hasPyproject) {
        $testOutput = "(pyproject.toml not found yet; tests not wired)"
    }
    elseif (Test-Path $devScript) {
        Write-Host ">> powershell -File scripts/dev.ps1 -Full"
        if (-not $DryRun) {
            $testOutput = & powershell -NoProfile -ExecutionPolicy Bypass -File $devScript -Full 2>&1 | Out-String
            $testCode = $LASTEXITCODE
        }
        else {
            $testOutput = "(dry run)"
        }
    }
    else {
        $testOutput = "(dev.ps1 not found)"
    }
}

$demoScript = Join-Path $root "scripts/run_demo.py"
$hasDemo = Test-Path $demoScript
$demoCode = 0
$demoOutput = "(skipped)"
if (-not $SkipDemo) {
    if ($hasDemo) {
        Write-Host ">> $Python scripts/run_demo.py --headless"
        if (-not $DryRun) {
            $demoOutput = & $Python $demoScript --headless 2>&1 | Out-String
            $demoCode = $LASTEXITCODE
        }
        else {
            $demoOutput = "(dry run)"
        }
    }
    else {
        $demoOutput = "(scripts/run_demo.py not found yet)"
    }
}

$prList = "(gh unavailable)"
$gh = Get-Command gh -ErrorAction SilentlyContinue
if ($null -ne $gh) {
    $prResult = Invoke-Gh @("pr", "list", "--state", "open", "--json", "number,title,headRefName")
    if ($prResult.ExitCode -eq 0 -and $prResult.Output) {
        $prs = $prResult.Output | ConvertFrom-Json
        if ($prs.Count -eq 0) {
            $prList = "(none)"
        }
        else {
            $lines = @()
            foreach ($pr in $prs) {
                $lines += ("- #{0} {1} ({2})" -f $pr.number, $pr.title, $pr.headRefName)
            }
            $prList = $lines -join "`n"
        }
    }
}

$status = "PASS"
if (($testCode -ne 0) -or ($demoCode -ne 0)) { $status = "FAIL" }

$commit = (& git rev-parse HEAD 2>$null)
$shortCommit = (& git rev-parse --short HEAD 2>$null)
$now = Get-Date -Format "yyyy-MM-dd HH:mm:ss"

$template = @'
# Integration {WEEK}

- Date: {DATE}
- Branch: {BRANCH}
- Commit: `{SHORT}` ({FULL})
- Tests: {TEST_STATUS}
- Demo: {DEMO_STATUS}
- Overall: **{STATUS}**

## Test output (tail)

```text
{TEST_OUTPUT}
```

## Demo output (tail)

```text
{DEMO_OUTPUT}
```

## Open pull requests

{PR_LIST}

## Decision

- [ ] Green: integrator reviewed and signed off
- [ ] Red: `integration-red` issue opened, owner assigned
- [ ] Release needed? If yes, open a `release` PR; do not tag from this script.

## Notes

{NOTES}
'@

$notes = ""
if ($status -ne "PASS") {
    $notes = "Integration failed. Check the tails above, open `integration-red`, and assign a human."
}
else {
    $notes = "No action required if the demo looks normal."
}

$testStatus = if ($SkipTests) { "SKIPPED" } elseif (-not $hasPyproject) { "SKIPPED (no pyproject)" } elseif ($testCode -eq 0) { "PASS" } else { "FAIL ($testCode)" }
$demoStatus = if ($SkipDemo) { "SKIPPED" } elseif (-not $hasDemo) { "MISSING" } elseif ($demoCode -eq 0) { "PASS" } else { "FAIL ($demoCode)" }

$report = $template.Replace("{WEEK}", $Week)
$report = $report.Replace("{DATE}", $now)
$report = $report.Replace("{BRANCH}", $branch)
$report = $report.Replace("{SHORT}", $shortCommit)
$report = $report.Replace("{FULL}", $commit)
$report = $report.Replace("{TEST_STATUS}", $testStatus)
$report = $report.Replace("{DEMO_STATUS}", $demoStatus)
$report = $report.Replace("{STATUS}", $status)
$report = $report.Replace("{TEST_OUTPUT}", (Get-Tail $testOutput 200))
$report = $report.Replace("{DEMO_OUTPUT}", (Get-Tail $demoOutput 200))
$report = $report.Replace("{PR_LIST}", $prList)
$report = $report.Replace("{NOTES}", $notes)

$reportDir = Join-Path $root "reports/weekly"
if (-not $DryRun) {
    New-Item -ItemType Directory -Force -Path $reportDir | Out-Null
}
$reportPath = Join-Path $reportDir "$Week.md"
if (-not $DryRun) {
    Set-Content -Path $reportPath -Value $report -Encoding UTF8
}

Write-Host "Integration status: $status"
Write-Host "Report: $reportPath"
if ($status -ne "PASS") { exit 1 }
exit 0