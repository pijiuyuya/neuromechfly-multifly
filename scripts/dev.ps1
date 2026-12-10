#Requires -Version 5.1
<#
.SYNOPSIS
  Format, lint and test the project.

.DESCRIPTION
  Default: ruff format (write), ruff check, quick pytest.
  -CI:     ruff format --check, ruff check, quick pytest.
  -Full:   ruff check, full pytest (includes slow/render/bench markers).

  If pyproject.toml does not exist yet, this script exits 0 so the
  workflow scaffold can be tried before the Python package exists.
#>
[CmdletBinding()]
param(
    [switch]$CI,
    [switch]$Full,
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)][string]$Exe,
        [Parameter(Mandatory = $true)][string[]]$Arguments
    )
    Write-Host ">> $Exe $($Arguments -join ' ')"
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed with exit code $LASTEXITCODE`: $Exe $($Arguments -join ' ')"
    }
}

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path (Join-Path $root "pyproject.toml"))) {
    Write-Host "No pyproject.toml yet; skipping Python checks."
    exit 0
}

if (-not (Get-Command $Python -ErrorAction SilentlyContinue)) {
    throw "Python executable not found: $Python"
}

if ($Full) {
    Invoke-Checked $Python @("-m", "ruff", "check", ".")
    Invoke-Checked $Python @("-m", "pytest", "-q")
    Invoke-Checked $Python @(
        "-m", "multifly.cli.demo",
        "--config", "configs/m0_n4.yaml",
        "--duration", "0.05",
        "--viewer", "off"
    )
}
else {
    if ($CI) {
        Invoke-Checked $Python @("-m", "ruff", "format", "--check", ".")
    }
    else {
        Invoke-Checked $Python @("-m", "ruff", "format", ".")
    }
    Invoke-Checked $Python @("-m", "ruff", "check", ".")
    Invoke-Checked $Python @("-m", "pytest", "-q", "-m", "not slow and not render and not bench")
}

Write-Host "dev.ps1: OK"
exit 0