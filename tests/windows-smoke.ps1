# Run with Windows PowerShell on a Windows machine with network access.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$testRoot = Join-Path ([IO.Path]::GetTempPath()) ('Tenmiyuka-smoke-' + [Guid]::NewGuid().ToString('N'))
$first = Join-Path $testRoot ('Project with spaces & ' + [char]0x0416 + '!')
$second = Join-Path $testRoot 'Moved project'
$env:TENMIYUKA_NO_PAUSE = '1'
try {
    [void][IO.Directory]::CreateDirectory($first)
    foreach ($name in @('Tenmiyuka.bat','main.py','bootstrap')) {
        Copy-Item -LiteralPath (Join-Path $root $name) -Destination $first -Recurse
    }
    Push-Location $testRoot
    try {
        & (Join-Path $first 'Tenmiyuka.bat') -ForcePortable -CheckOnly
        if ($LASTEXITCODE -ne 0) { throw 'First launch failed.' }
        Move-Item -LiteralPath $first -Destination $second
        & (Join-Path $second 'Tenmiyuka.bat') -ForcePortable -Offline -CheckOnly
        if ($LASTEXITCODE -ne 0) { throw 'Relocated offline launch failed.' }
        if (-not (Test-Path -LiteralPath (Join-Path $second 'logs\launch.log'))) {
            throw 'Log missing.'
        }
    } finally { Pop-Location }
} finally {
    if (Test-Path -LiteralPath $testRoot) { Remove-Item -LiteralPath $testRoot -Recurse -Force }
}
Write-Host 'Windows portable smoke test passed.'
