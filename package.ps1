# Run from PowerShell with Python, PySide6 and PyInstaller available.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:QT_QPA_PLATFORM = 'offscreen'
$env:PYTHONUTF8 = '1'
New-Item -ItemType Directory -Force -Path build | Out-Null
python -c "from PySide6.QtWidgets import QApplication; from desktop.widgets import logo; app=QApplication([]); assert logo().pixmap(128,128).save('build/pump.ico','ICO')"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
python -m PyInstaller --noconfirm --distpath release --workpath build/pack WPDU.spec
if ($LASTEXITCODE) { exit $LASTEXITCODE }
