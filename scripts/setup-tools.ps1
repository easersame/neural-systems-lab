param(
    [switch]$SkipJulia,
    [switch]$SkipPythonTools,
    [switch]$SkipDashboard
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Get-Command py -ErrorAction SilentlyContinue
if ($Python) {
    $PythonArguments = @("-3")
} else {
    $Python = Get-Command python -ErrorAction SilentlyContinue
    $PythonArguments = @()
}
if (-not $Python) {
    throw "Python 3.11+ is required to run the cross-platform drt setup command."
}

$Arguments = @((Join-Path $PSScriptRoot "bootstrap_tools.py"), "--root", $Root)
if ($SkipJulia) {
    $Arguments += "--skip-julia"
}
if ($SkipPythonTools) {
    $Arguments += "--skip-python-tools"
}
if ($SkipDashboard) {
    $Arguments += "--skip-dashboard"
}

& $Python.Source @PythonArguments @Arguments
exit $LASTEXITCODE
