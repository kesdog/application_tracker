param([Parameter(Mandatory=$true)][string]$Installer, [Parameter(Mandatory=$true)][string]$Version)
$ErrorActionPreference = 'Stop'
$installRoot = Join-Path $env:RUNNER_TEMP ('tracker-install-' + [guid]::NewGuid())
$env:APP_DATA_DIR = Join-Path $env:RUNNER_TEMP ('tracker-install-data-' + [guid]::NewGuid())
$env:APP_DESKTOP_NO_BROWSER = '1'
foreach ($attempt in 1..2) {
    $installed = Start-Process -FilePath $Installer -ArgumentList @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', ('/DIR="' + $installRoot + '"')) -PassThru -Wait -WindowStyle Hidden
    if ($installed.ExitCode -ne 0) { throw 'Installer failed' }
    & python scripts/desktop_smoke.py (Join-Path $installRoot 'ApplicationTracker.exe') --version $Version --workspace $env:APP_DATA_DIR
    if ($LASTEXITCODE -ne 0) { throw 'Installed executable smoke failed' }
    # A sentinel models a pre-existing workspace across reinstall/uninstall.
    New-Item -ItemType Directory -Path $env:APP_DATA_DIR -Force | Out-Null
    $sentinel = Join-Path $env:APP_DATA_DIR 'preserve-me.txt'
    if ($attempt -eq 1) { Set-Content -LiteralPath $sentinel -Value 'synthetic workspace' }
    if ((Get-Content -LiteralPath $sentinel) -ne 'synthetic workspace') { throw 'Upgrade damaged user data' }
}
$env:APP_DESKTOP_HEADLESS = '1'
$listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
$listener.Start()
$updatePort = $listener.LocalEndpoint.Port
$listener.Stop()
$env:APP_PORT = [string]$updatePort
$backupDirectory = Join-Path $env:RUNNER_TEMP ('tracker-upgrade-backup-' + [guid]::NewGuid())
$expectedHash = (Get-FileHash -LiteralPath $Installer -Algorithm SHA256).Hash
$installedExe = Join-Path $installRoot 'ApplicationTracker.exe'
# Exercise the same stopped-app backup/install/restart helper used by one Update click.
& ./packaging/windows/apply-update.ps1 -TrackerProcessId 2147483647 -Executable $installedExe -Installer $Installer -ExpectedHash $expectedHash -DataDirectory $env:APP_DATA_DIR -BackupDirectory $backupDirectory -Port $updatePort -ExpectedVersion $Version
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath (Join-Path $backupDirectory 'update-origin.json'))) { throw 'One-action update helper failed' }
$connection = Get-NetTCPConnection -LocalPort $updatePort -State Listen -ErrorAction Stop | Select-Object -First 1
$restarted = Get-Process -Id $connection.OwningProcess
if ($restarted.Path -ne $installedExe) { throw 'Unexpected process owns the update smoke port' }
Stop-Process -Id $restarted.Id
$restarted.WaitForExit(15000) | Out-Null
$removed = Start-Process -FilePath (Join-Path $installRoot 'unins000.exe') -ArgumentList @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART') -PassThru -Wait -WindowStyle Hidden
if ($removed.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $sentinel) -or -not (Test-Path -LiteralPath (Join-Path $env:APP_DATA_DIR 'tracker.sqlite3'))) { throw 'Uninstall failed or damaged user data' }
