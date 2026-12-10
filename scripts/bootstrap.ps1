#Requires -Version 5.1
<#
.SYNOPSIS
  Install the `multifly` package and the frozen FlyGym snapshot.

.DESCRIPTION
  - Installs this repository in editable mode with dev extras.
  - If FlyGym is not importable, installs it editable from -FlyGymPath
    (or FLYGYM_PATH, or the default local Zenodo extraction).
  - Never downloads anything; point -FlyGymPath at an extracted snapshot.

.EXAMPLE
  ./scripts/bootstrap.ps1

.EXAMPLE
  ./scripts/bootstrap.ps1 -FlyGymPath E:\neuromechfly\v2\code\flygym -Python C:\Users\Lenovo\.conda\envs\neuromechfly-v2\python.exe
#>
[CmdletBinding()]
param(
    [string]$Python = "python",
    [string]$FlyGymPath = "",
    [switch]$SkipFlyGym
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

# Python prints an ImportError traceback to stderr when FlyGym is missing.
# Under PS 5.1 + ErrorActionPreference=Stop that becomes a terminating error,
# so run the probe with Continue and keep only the exit code.
function Test-FlyGym {
    $old = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $out = & $Python -c "import flygym; print(flygym.__file__)" 2>$null
        $code = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $old
    }
    return @{ Output = $out; ExitCode = $code }
}

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Get-Command $Python -ErrorAction SilentlyContinue)) {
    throw "Python executable not found: $Python"
}

Invoke-Checked $Python @("-m", "pip", "install", "-e", ".[dev]", "--disable-pip-version-check")

if ($SkipFlyGym) {
    Write-Host "Skipping FlyGym install (-SkipFlyGym)."
    exit 0
}

$probe = Test-FlyGym
if ($probe.ExitCode -eq 0) {
    Write-Host "FlyGym already importable: $($probe.Output)"
    exit 0
}

if ([string]::IsNullOrWhiteSpace($FlyGymPath)) {
    if (-not [string]::IsNullOrWhiteSpace($env:FLYGYM_PATH)) {
        $FlyGymPath = $env:FLYGYM_PATH
    }
    elseif (Test-Path "E:\neuromechfly\v2\code\flygym\flygym\__init__.py") {
        $FlyGymPath = "E:\neuromechfly\v2\code\flygym"
    }
}

if ([string]::IsNullOrWhiteSpace($FlyGymPath) -or -not (Test-Path $FlyGymPath)) {
    Write-Warning "FlyGym is not importable and no snapshot path was found."
    Write-Warning "Download the Zenodo snapshot (DOI 10.5281/zenodo.12973000),"
    Write-Warning "extract it, then re-run with:"
    Write-Warning "  ./scripts/bootstrap.ps1 -FlyGymPath <extracted-flygym>"
    exit 1
}

Invoke-Checked $Python @("-m", "pip", "install", "-e", $FlyGymPath, "--no-deps", "--disable-pip-version-check")
Invoke-Checked $Python @("-c", "import flygym, mujoco; print('flygym', flygym.__file__); print('mujoco', mujoco.__version__)")
Write-Host "bootstrap.ps1: OK"
exit 0