#Requires -Version 5.1
<#
.SYNOPSIS
  Install the `multifly` package with the FlyGym 2.1.0 physics backend.

.DESCRIPTION
  - Installs this repository in editable mode with dev + sim extras.
  - Verifies that the expected FlyGym version is importable.
  - Uses only PyPI; no local snapshot path is needed.

.EXAMPLE
  ./scripts/bootstrap.ps1

.EXAMPLE
  ./scripts/bootstrap.ps1 -Python C:\Users\Lenovo\.conda\envs\flygym2\python.exe

.EXAMPLE
  ./scripts/bootstrap.ps1 -SkipSim   # pure-Python checks only, no MuJoCo
#>
[CmdletBinding()]
param(
    [string]$Python = "python",
    [switch]$SkipSim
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

if (-not (Get-Command $Python -ErrorAction SilentlyContinue)) {
    throw "Python executable not found: $Python"
}

$extras = ".[dev]"
if (-not $SkipSim) {
    $extras = ".[dev,sim]"
}
Invoke-Checked $Python @("-m", "pip", "install", "-e", $extras, "--disable-pip-version-check")

if ($SkipSim) {
    Write-Host "Skipping the physics backend (-SkipSim)."
    exit 0
}

# Print the resolved versions so a stale environment is obvious.
Invoke-Checked $Python @(
    "-c",
    "import importlib.metadata as m, mujoco, numpy; print('flygym', m.version('flygym')); print('mujoco', mujoco.__version__); print('numpy', numpy.__version__)"
)

$flygymVersion = & $Python -c "import importlib.metadata as m; print(m.version('flygym'))"
if ($flygymVersion -ne "2.1.0") {
    Write-Warning "Expected FlyGym 2.1.0, found $flygymVersion. ADR-0003 pins 2.1.0."
}

Write-Host "bootstrap.ps1: OK"
exit 0