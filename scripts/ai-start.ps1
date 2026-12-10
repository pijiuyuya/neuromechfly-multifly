#Requires -Version 5.1
<#
.SYNOPSIS
  Start an AI task: create a claim branch and a draft PR.

.DESCRIPTION
  - Requires a clean git working tree.
  - Switches to the base branch (default: main) when origin exists.
  - Creates ai/<topic>, adds an empty "chore: start" commit, pushes it.
  - Opens a draft PR with intent/scope/acceptance.
  - Without gh or origin, stops after the local branch and prints manual steps.

.EXAMPLE
  ./scripts/ai-start.ps1 -Topic "odor taxis" -Paths "multifly/steering/**"

.EXAMPLE
  ./scripts/ai-start.ps1 -Topic "plume spike" -Kind spike -LocalOnly
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Topic,
    [string[]]$Paths = @(),
    [ValidateSet("code", "spike")][string]$Kind = "code",
    [string]$BaseBranch = "main",
    [string]$Agent = $(if ($env:AI_AGENT) { $env:AI_AGENT } else { "unknown" }),
    [string]$Operator = $(if ($env:AI_OPERATOR) { $env:AI_OPERATOR } else { "unknown" }),
    [switch]$LocalOnly,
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

function Invoke-Git {
    param([Parameter(Mandatory = $true)][string[]]$Arguments)
    Write-Host ">> git $($Arguments -join ' ')"
    if ($DryRun) { return }
    & git @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "git failed with exit code $LASTEXITCODE`: git $($Arguments -join ' ')"
    }
}

function ConvertTo-Slug {
    param([string]$Text)
    $slug = $Text.ToLowerInvariant()
    $slug = $slug -replace "[^a-z0-9]+", "-"
    $slug = $slug.Trim("-")
    if ([string]::IsNullOrWhiteSpace($slug)) { $slug = "task" }
    return $slug
}

$root = (& git rev-parse --show-toplevel 2>$null)
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($root)) {
    throw "Not inside a git repository."
}
Set-Location $root

$dirty = & git status --porcelain
if ($dirty) {
    throw "Working tree is not clean. Commit or stash before starting a task:`n$($dirty -join "`n")"
}

$slug = ConvertTo-Slug $Topic
$branch = "ai/$slug"
$title = "[AI] $Topic"
$current = (& git rev-parse --abbrev-ref HEAD 2>$null)

$remotes = @(& git remote)
$hasOrigin = $remotes -contains "origin"
$gh = Get-Command gh -ErrorAction SilentlyContinue
$useGitHub = ($null -ne $gh) -and $hasOrigin -and (-not $LocalOnly)

Write-Host "Repository: $root"
Write-Host "Current branch: $current"
Write-Host "Task branch: $branch"
Write-Host "Agent: $Agent | Operator: $Operator"

if ($hasOrigin -and -not $LocalOnly) {
    Invoke-Git @("fetch", "origin")
    $baseExists = @(& git branch --list $BaseBranch)
    if ($baseExists.Count -gt 0) {
        Invoke-Git @("switch", $BaseBranch)
        Invoke-Git @("pull", "--ff-only", "origin", $BaseBranch)
    }
    else {
        $remoteBase = @(& git branch --list "remotes/origin/$BaseBranch")
        if ($remoteBase.Count -gt 0) {
            Invoke-Git @("switch", "-c", $BaseBranch, "origin/$BaseBranch")
        }
        else {
            Write-Warning "Base branch '$BaseBranch' not found; branching from current HEAD."
        }
    }
}

$branchExists = @(& git branch --list $branch)
if ($branchExists.Count -gt 0) {
    Invoke-Git @("switch", $branch)
    Write-Host "Branch already exists; resuming without a new claim commit."
}
else {
    Invoke-Git @("switch", "-c", $branch)
    Invoke-Git @("commit", "--allow-empty", "-m", "chore: start $Topic")
}

if ($useGitHub) {
    $auth = Invoke-Gh @("auth", "status")
    if ($auth.ExitCode -ne 0) {
        Write-Warning "gh is not authenticated. Run: gh auth login"
        $useGitHub = $false
    }
}

if ($useGitHub) {
    Write-Host "Open pull requests:"
    $prResult = Invoke-Gh @("pr", "list", "--state", "open", "--json", "number,title,body,headRefName")
    if ($prResult.ExitCode -eq 0 -and $prResult.Output) {
        $prs = $prResult.Output | ConvertFrom-Json
        foreach ($pr in $prs) {
            Write-Host ("  #{0} {1} ({2})" -f $pr.number, $pr.title, $pr.headRefName)
            foreach ($p in $Paths) {
                if ($pr.body -and $pr.body.Contains($p)) {
                    Write-Warning "Path overlap: '$p' also appears in PR #$($pr.number). Check before editing."
                }
            }
        }
    }
}

$scope = if ($Paths.Count -gt 0) { $Paths -join "`n" } else { "(not specified)" }
$bodyPath = Join-Path $root ".git/ai-pr-body.md"
$body = @"
## Intent
$Topic

## Scope (paths)
$scope

## Acceptance
- [ ] Fill in the verification command in the PR before marking ready.

## Agent / Operator
- Agent: $Agent
- Operator: $Operator

## Status
Draft opened by ``ai-start.ps1``.
"@

if (-not $DryRun) {
    # Write UTF-8 without BOM so the PR body does not start with a stray BOM.
    [IO.File]::WriteAllText($bodyPath, $body, (New-Object System.Text.UTF8Encoding($false)))
    Write-Host "PR body draft: $bodyPath"
}

if ($useGitHub) {
    Invoke-Git @("push", "-u", "origin", $branch)
    $prArgs = @(
        "pr", "create", "--draft",
        "--base", $BaseBranch,
        "--head", $branch,
        "--title", $title,
        "--body-file", $bodyPath,
        "--label", "ai"
    )
    Write-Host ">> gh $($prArgs -join ' ')"
    if (-not $DryRun) {
        $created = Invoke-Gh $prArgs
        if ($created.ExitCode -ne 0) {
            Write-Warning "gh pr create with label failed; retrying without label."
            $prArgs = @(
                "pr", "create", "--draft",
                "--base", $BaseBranch,
                "--head", $branch,
                "--title", $title,
                "--body-file", $bodyPath
            )
            $created = Invoke-Gh $prArgs
            if ($created.ExitCode -ne 0) {
                throw "gh pr create failed."
            }
        }
        $prUrl = @($created.Output) | Select-Object -Last 1
        if ($Kind -eq "spike" -and $prUrl) {
            Invoke-Gh @("pr", "edit", "$prUrl", "--add-label", "spike") | Out-Null
        }
        Write-Host "Draft PR: $prUrl"
    }
}
else {
    Write-Host ""
    Write-Host "Local branch ready: $branch"
    if ($LocalOnly) {
        Write-Host "LocalOnly set; skipping push and PR."
    }
    elseif (-not $gh) {
        Write-Host "GitHub CLI not found. Install it with: winget install --id GitHub.cli -e"
    }
    if (-not $hasOrigin) {
        Write-Host "No 'origin' remote. Add one with: git remote add origin <url>"
    }
    Write-Host "Manual next steps:"
    Write-Host "  git push -u origin $branch"
    Write-Host "  gh pr create --draft --base $BaseBranch --head $branch --title `"$title`" --body-file `"$bodyPath`""
}

Write-Host "ai-start.ps1: done"
exit 0