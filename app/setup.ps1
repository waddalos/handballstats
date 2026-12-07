# Initial-Setup: laedt ein portables Python in den Ordner "python" und installiert alle Pakete.
# Wird ueber "1_Setup.bat" gestartet. Benoetigt einmalig Internet, keine Adminrechte.
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$ProgressPreference = 'SilentlyContinue'

$Root    = Split-Path -Parent $PSScriptRoot
$PyDir   = Join-Path $Root 'python'
$PyExe   = Join-Path $PyDir 'python.exe'
$PyVer   = '3.11.9'
$PyZip   = "https://www.python.org/ftp/python/$PyVer/python-$PyVer-embed-amd64.zip"
$GetPip  = 'https://bootstrap.pypa.io/get-pip.py'
$Tmp     = Join-Path $env:TEMP 'handballstats_setup'

Write-Host '=== Handballstats Setup ===' -ForegroundColor Cyan
New-Item -ItemType Directory -Force $Tmp | Out-Null

if (-not (Test-Path $PyExe)) {
    Write-Host "Lade portables Python $PyVer ..."
    $zip = Join-Path $Tmp 'python.zip'
    Invoke-WebRequest -Uri $PyZip -OutFile $zip -UseBasicParsing
    New-Item -ItemType Directory -Force $PyDir | Out-Null
    Expand-Archive -Path $zip -DestinationPath $PyDir -Force
    # "import site" aktivieren, damit pip-Pakete gefunden werden
    $pth = Get-ChildItem $PyDir -Filter 'python*._pth' | Select-Object -First 1
    $lines = Get-Content $pth.FullName | ForEach-Object { if ($_ -match '^#\s*import site') { 'import site' } else { $_ } }
    Set-Content -Path $pth.FullName -Value $lines -Encoding ASCII
} else {
    Write-Host 'Python ist bereits vorhanden.'
}

$ErrorActionPreference = 'Continue'
if (-not (Test-Path (Join-Path $PyDir 'Lib\site-packages\pip'))) {
    Write-Host 'Installiere pip ...'
    $gp = Join-Path $Tmp 'get-pip.py'
    Invoke-WebRequest -Uri $GetPip -OutFile $gp -UseBasicParsing
    & $PyExe $gp --no-warn-script-location
    if ($LASTEXITCODE -ne 0) { throw 'pip-Installation fehlgeschlagen' }
}

Write-Host 'Installiere benoetigte Pakete (kann einige Minuten dauern) ...'
& $PyExe -m pip install --upgrade --no-warn-script-location -r (Join-Path $Root 'app\requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Paketinstallation fehlgeschlagen' }

Remove-Item -Recurse -Force $Tmp -ErrorAction SilentlyContinue
Write-Host ''
Write-Host 'Setup abgeschlossen.' -ForegroundColor Green
