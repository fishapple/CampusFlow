$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONIOENCODING = 'utf-8'
$appPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $appPython)) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Unable to create Python environment.' }
    & $appPython -m pip install -r requirements.lock
    if ($LASTEXITCODE -ne 0) { throw 'Unable to install dependencies.' }
}
& $appPython manage.py migrate --noinput
if ($LASTEXITCODE -ne 0) { throw 'Database migration failed.' }
& $appPython manage.py seed_demo
if ($LASTEXITCODE -ne 0) { throw 'Demo initialization failed.' }
Write-Host 'CampusFlow: http://127.0.0.1:8000/  (Ctrl+C to stop)'
& $appPython manage.py runserver 127.0.0.1:8000 --noreload --nothreading
