$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$python = '.venv\Scripts\python.exe'
& $python prepare.py
if ($LASTEXITCODE) { throw 'Data preparation failed' }
& $python sherlock.py --check
if ($LASTEXITCODE) { throw 'Source check failed' }
& $python -m PyInstaller --noconfirm --windowed --onedir --name Sherlock --add-data 'data;data' --collect-all winrt --collect-binaries ctranslate2 sherlock.py
if ($LASTEXITCODE) { throw 'Build failed' }
$check = Start-Process .\dist\Sherlock\Sherlock.exe -ArgumentList '--check' -WindowStyle Hidden -Wait -PassThru
if ($check.ExitCode) { throw 'EXE check failed' }
Copy-Item README.md dist\Sherlock
& $python -m zipfile -c dist\Sherlock-win64.zip dist\Sherlock
if ($LASTEXITCODE) { throw 'Archive failed' }
