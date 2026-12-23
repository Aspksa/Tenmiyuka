# Integrity guard. Its own hash + recovery bundle hash are anchored in BAT.
$ErrorActionPreference='Stop'
Set-StrictMode -Version 2.0
$root=$env:TENMIYUKA_ROOT
$runtime=Join-Path $root '.runtime'
$lock=$null
$code=1
function Note([string]$message) {
    Write-Host "[guard] $message"
    $dir=Join-Path $root 'logs'
    try {
        [void][IO.Directory]::CreateDirectory($dir)
        [IO.File]::AppendAllText((Join-Path $dir 'launch.log'), "[guard] $message" + [Environment]::NewLine)
    } catch { Write-Warning $_.Exception.Message }
}
try {
    [void][IO.Directory]::CreateDirectory($runtime)
    try {
        $lock=[IO.File]::Open((Join-Path $runtime 'launch.lock'),[IO.FileMode]::OpenOrCreate,[IO.FileAccess]::ReadWrite,[IO.FileShare]::None)
    } catch [IO.IOException] { throw 'Tenmiyuka is already running or its folder is not writable.' }
    $bundle=$null
    foreach ($name in @('recovery.json','recovery.backup.json')) {
        $path=Join-Path $root "bootstrap\$name"
        if ([IO.File]::Exists($path) -and (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ieq $env:TENMIYUKA_RECOVERY_SHA) {
            $bundle=$path; break
        }
    }
    if (-not $bundle) { throw 'Both recovery bundles are missing or damaged; download a fresh complete project.' }
    # Repair the redundant guard and archive copies from their authenticated peer.
    foreach ($name in @('guard.ps1','guard-rescue.ps1','recovery.json','recovery.backup.json')) {
        $path=Join-Path $root "bootstrap\$name"
        $source=$bundle; $expected=$env:TENMIYUKA_RECOVERY_SHA
        if ($name.StartsWith('guard')) { $source=$PSCommandPath; $expected=$env:TENMIYUKA_GUARD_SHA }
        if ([IO.File]::Exists($path) -and (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ieq $expected) { continue }
        if ([IO.File]::Exists($path)) {
            $old=Join-Path $runtime ('quarantine\' + [Guid]::NewGuid().ToString('N') + '-' + $name)
            [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($old))
            [IO.File]::Copy($path,$old)
        }
        [IO.File]::Copy($source,$path,$true)
        Note "Restored redundant copy: $name"
    }
    $manifest=[IO.File]::ReadAllText($bundle,[Text.Encoding]::UTF8) | ConvertFrom-Json
    if ($manifest.schema -ne 1) { throw 'Unknown recovery manifest.' }
    $backup=Join-Path $runtime ('quarantine\' + [Guid]::NewGuid().ToString('N'))
    foreach ($item in $manifest.files) {
        if ($item.path -notmatch '^[a-zA-Z0-9_.-]+(/[a-zA-Z0-9_.-]+)*$' -or $item.path -match '(^|/)\.\.(/|$)') { throw 'Invalid recovery path.' }
        $path=Join-Path $root ($item.path.Replace('/','\'))
        $bytes=[Convert]::FromBase64String($item.content)
        $sha=[Security.Cryptography.SHA256]::Create()
        try { $expected=([BitConverter]::ToString($sha.ComputeHash($bytes))).Replace('-','') } finally { $sha.Dispose() }
        if ($expected -ine $item.sha256) { throw 'Recovery payload integrity error.' }
        if ([IO.File]::Exists($path) -and (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ieq $expected) { continue }
        [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($path))
        if ([IO.File]::Exists($path)) {
            $old=Join-Path $backup ($item.path.Replace('/','\'))
            [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($old))
            [IO.File]::Copy($path,$old)
        }
        $temp=$path + '.repair-' + [Guid]::NewGuid().ToString('N')
        try {
            [IO.File]::WriteAllBytes($temp,$bytes)
            if ([IO.File]::Exists($path)) { [IO.File]::Delete($path) }
            [IO.File]::Move($temp,$path)
        } finally { if ([IO.File]::Exists($temp)) { [IO.File]::Delete($temp) } }
        Note "Restored $($item.path)"
    }
    Note 'Project integrity OK.'
    if ($env:TENMIYUKA_SAFE_MODE -eq '1') {
        & (Join-Path $root 'bootstrap\rescue.ps1')
        $code=$LASTEXITCODE
    } else {
        & (Join-Path $root 'bootstrap\launch.ps1')
        $code=$LASTEXITCODE
        # A check-only failure must be visible to CI; a real launch gets one safe attempt.
        if ($code -ne 0 -and $env:TENMIYUKA_CHECK_ONLY -ne '1') {
            Note "Normal launch exited $code; trying independent safe mode."
            & (Join-Path $root 'bootstrap\rescue.ps1')
            $code=$LASTEXITCODE
        }
    }
} catch { Note "ERROR: $($_.Exception.Message)"; $code=1 }
finally { if ($lock) { $lock.Dispose() } }
exit $code
