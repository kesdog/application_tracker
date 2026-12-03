param(
    [Parameter(Mandatory=$true)][int]$TrackerProcessId,
    [Parameter(Mandatory=$true)][string]$Executable,
    [Parameter(Mandatory=$true)][string]$Installer,
    [Parameter(Mandatory=$true)][string]$ExpectedHash,
    [Parameter(Mandatory=$true)][string]$DataDirectory,
    [Parameter(Mandatory=$true)][string]$BackupDirectory,
    [Parameter(Mandatory=$true)][int]$Port,
    [Parameter(Mandatory=$true)][string]$ExpectedVersion
)
$ErrorActionPreference = 'Stop'
try {
    Wait-Process -Id $TrackerProcessId -Timeout 90 -ErrorAction SilentlyContinue
    if (Get-Process -Id $TrackerProcessId -ErrorAction SilentlyContinue) { throw 'Application did not close' }
    if ((Get-FileHash -LiteralPath $Installer -Algorithm SHA256).Hash -ne $ExpectedHash) { throw 'Update checksum changed' }
    # Back up before replacing the old executable; no writer remains running.
    $backupArgs = @('--data-dir', ('"' + $DataDirectory + '"'), '--backup-directory', ('"' + $BackupDirectory + '"'))
    $backup = Start-Process -FilePath $Executable -ArgumentList $backupArgs -Wait -PassThru -WindowStyle Hidden
    if ($backup.ExitCode -ne 0 -or -not (Test-Path -LiteralPath (Join-Path $BackupDirectory 'backup.json'))) { throw 'Backup failed' }
    $installRoot = Split-Path -Parent $Executable
    $installed = Start-Process -FilePath $Installer -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',('/DIR="' + $installRoot + '"')) -Wait -PassThru -WindowStyle Hidden
    if ($installed.ExitCode -ne 0) { throw 'Installer failed; keep the verified backup for recovery' }
    $env:APP_DATA_DIR = $DataDirectory
    $env:APP_PORT = [string]$Port
    Start-Process -FilePath $Executable -WindowStyle Hidden
    $healthy = $false
    foreach ($attempt in 1..40) {
        try {
            $health = Invoke-RestMethod -Uri ('http://127.0.0.1:' + $Port + '/api/health') -TimeoutSec 1
            if ($health.status -eq 'ok' -and $health.version -eq $ExpectedVersion) { $healthy = $true; break }
        } catch { Start-Sleep -Milliseconds 500 }
    }
    if (-not $healthy) { throw 'Updated workspace health check failed; keep the matching backup' }
    $previousError = Join-Path $DataDirectory 'update-error.json'
    if (Test-Path -LiteralPath $previousError) { Remove-Item -LiteralPath $previousError }
} catch {
    # Preserve the old workspace and backup for recovery instead of attempting a
    # binary-only downgrade after a potentially irreversible database migration.
    @{ error = 'Update needs attention. Your workspace and backup were retained.' } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $DataDirectory 'update-error.json')
    exit 1
}
