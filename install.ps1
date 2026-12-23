# Matchsticks - one-line installer for Windows (PowerShell).
#
#   irm https://raw.githubusercontent.com/somil20yadav-debug/matchsticks/main/install.ps1 | iex
#
# What it does: clones the repo (or pulls if it is already here), creates a
# local .venv, installs the base requirements into it, and runs the doctor
# check. Re-running the same command updates an existing install. Nothing
# is installed globally. FFmpeg is also required for rendering
# (winget install Gyan.FFmpeg) - doctor tells you if it is missing.
# Needs: Git and Python 3.10+ on PATH (tick "Add python.exe to PATH").
$ErrorActionPreference = "Stop"

$RepoUrl = if ($env:MATCHSTICKS_REPO_URL) { $env:MATCHSTICKS_REPO_URL } else { "https://github.com/somil20yadav-debug/matchsticks.git" }
$InstallDir = if ($env:MATCHSTICKS_DIR) { $env:MATCHSTICKS_DIR } else { "matchsticks" }

$Python = $null
foreach ($candidate in @("python", "py")) {
    if (Get-Command $candidate -ErrorAction SilentlyContinue) { $Python = $candidate; break }
}
if (-not $Python) {
    Write-Host "Python not found. Install Python 3.10+ from https://www.python.org/downloads/ (tick 'Add python.exe to PATH') and re-run."
    exit 1
}
& $Python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)"
if ($LASTEXITCODE -ne 0) {
    Write-Host "Matchsticks needs Python 3.10+. Please upgrade and re-run."
    exit 1
}
Write-Host "Using $(& $Python --version)"

if (Test-Path "matchsticks.py") {
    Write-Host "Already inside the Matchsticks repo - installing in place."
} elseif (Test-Path (Join-Path $InstallDir ".git")) {
    Write-Host "Existing install found in .\$InstallDir - updating it."
    git -C $InstallDir pull --ff-only
    Set-Location $InstallDir
} else {
    git clone $RepoUrl $InstallDir
    Set-Location $InstallDir
}

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    & $Python -m venv .venv
}
& ".venv\Scripts\python.exe" -m pip install --upgrade pip
& ".venv\Scripts\python.exe" -m pip install -r requirements.txt

Write-Host ""
Write-Host "Running doctor (setup check)..."
& ".venv\Scripts\python.exe" matchsticks.py doctor
if ($LASTEXITCODE -ne 0) { Write-Host "Doctor reported something to fix - see above. The install itself finished." }

Write-Host ""
Write-Host "Done. Next steps:"
Write-Host "  cd $InstallDir"
Write-Host "  .venv\Scripts\python.exe matchsticks.py menu"
Write-Host "  .venv\Scripts\python.exe matchsticks.py make examples\demo --pack examples\demo\pack.json --mock --draft"
Write-Host "Update later by re-running the same one-line install command."
