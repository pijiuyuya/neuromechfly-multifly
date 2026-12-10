#Requires -Version 5.1
<#
.SYNOPSIS
  Finish an AI task: check, commit, push, mark the PR ready.

.DESCRIPTION
  Run this as the LAST action of an AI task. It refuses to finish on main.
  If scripts/dev.ps1 exists, it runs with -CI first.

.EXAMPLE
  ./scripts/ai-finish.ps1 -Message "feat: add odor taxis" -Verification "pytest -q tests/contract"
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Message,
    [string]$Verification = "",
    [string]$Agent = $(if ($env:AI_AGENT) { $env:AI_AGENT } else { "unknown" }),
    [string]$Operator = $(if ($env:AI_OPERATOR) { $env:AI_OPERATOR } else { "unknown" }),
    [switch]$SkipChecks,
    [switch]$NoPush,
    [switch]$AllowMain,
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

$root = (& git rev-parse --show-toplevel 2>$null)
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($root)) {
    throw "Not inside a git repository."
}
Set-Location $root

$branch = (& git rev-parse --abbrev-ref HEAD 2>$null)
if (($branch -eq "main" -or $branch -eq "master") -and (-not $AllowMain)) {
    throw "Refusing to finish on '$branch'. Create a task branch with ai-start.ps1 first."
}

$userName = & git config user.name
$userEmail = & git config user.email
if ([string]::IsNullOrWhiteSpace($userName) -or [string]::IsNullOrWhiteSpace($userEmail)) {
    throw "git user.name/user.email not set. Configure them before committing."
}

Write-Host "Branch: $branch"
Write-Host "Agent: $Agent | Operator: $Operator"

if (-not $SkipChecks) {
    $devScript = Join-Path $root "scripts/dev.ps1"
    if (Test-Path $devScript) {
        Write-Host ">> powershell -File scripts/dev.ps1 -CI"
        if (-not $DryRun) {
            & powershell -NoProfile -ExecutionPolicy Bypass -File $devScript -CI
            if ($LASTEXITCODE -ne 0) {
                throw "scripts/dev.ps1 -CI failed; fix the checks before finishing."
            }
        }
    }
    else {
        Write-Warning "scripts/dev.ps1 not found; skipping checks."
    }
}

$changes = & git status --porcelain
if ($changes) {
    Write-Host "Changes to commit:"
    $changes | ForEach-Object { Write-Host "  $_" }
    if (-not $DryRun) {
        & git add -A
        if ($LASTEXITCODE -ne 0) { throw "git add failed." }
        $trailer = "Agent: $Agent`nOperator: $Operator"
        & git commit -m $Message -m $trailer
        if ($LASTEXITCODE -ne 0) { throw "git commit failed." }
    }
    else {
        Write-Host ">> git add -A"
        Write-Host ">> git commit -m `"$Message`" -m `"Agent: $Agent / Operator: $Operator`""
    }
}
else {
    Write-Host "No working-tree changes; will still push/update the PR."
}

$remotes = @(& git remote)
$hasOrigin = $remotes -contains "origin"
if ($hasOrigin -and (-not $NoPush)) {
    Write-Host ">> git push -u origin $branch"
    if (-not $DryRun) {
        & git push -u origin $branch
        if ($LASTEXITCODE -ne 0) { throw "git push failed." }
    }
}
elseif (-not $hasOrigin) {
    Write-Warning "No 'origin' remote; skipping push."
}

$gh = Get-Command gh -ErrorAction SilentlyContinue
if ($null -ne $gh -and $hasOrigin -and (-not $DryRun)) {
    $prResult = Invoke-Gh @("pr", "view", "--json", "number,isDraft,url")
    if ($prResult.ExitCode -eq 0 -and $prResult.Output) {
        $pr = $prResult.Output | ConvertFrom-Json
        Write-Host "PR #$($pr.number): $($pr.url)"
        if ($pr.isDraft) {
            Write-Host ">> gh pr ready $($pr.number)"
            $ready = Invoke-Gh @("pr", "ready", "$($pr.number)")
            if ($ready.ExitCode -ne 0) { Write-Warning "gh pr ready failed." }
        }
        if (-not [string]::IsNullOrWhiteSpace($Verification)) {
            $comment = "Verification: $Verification"
            Write-Host ">> gh pr comment $($pr.number) --body `"$comment`""
            $commented = Invoke-Gh @("pr", "comment", "$($pr.number)", "--body", $comment)
            if ($commented.ExitCode -ne 0) { Write-Warning "gh pr comment failed." }
        }
    }
    else {
        Write-Warning "No PR found for branch '$branch'; push first or create one manually."
    }
}

$final = & git status --porcelain
if ($final) {
    throw "Working tree is still dirty after finish:`n$($final -join "`n")"
}

$commit = (& git rev-parse --short HEAD 2>$null)
Write-Host "ai-finish.ps1: done at $commit on $branch"
exit 0