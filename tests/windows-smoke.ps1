# End-to-end recovery, integrity, relocation, long paths, and safe mode.
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$testRoot=Join-Path ([IO.Path]::GetTempPath()) ('Tenmiyuka-' + [Guid]::NewGuid().ToString('N').Substring(0,8))
$first=Join-Path $testRoot ('Project with spaces & ' + [char]0x0416 + '!')
$second=Join-Path $testRoot 'Moved'
$env:TENMIYUKA_NO_PAUSE='1'
function Run-Check([string]$Project,[string[]]$Flags) {
    & (Join-Path $Project 'Tenmiyuka.bat') @Flags
    if ($LASTEXITCODE -ne 0) { throw "Launcher failed: $LASTEXITCODE" }
}
try {
    [void][IO.Directory]::CreateDirectory($first)
    foreach ($name in @('Tenmiyuka.bat','main.py','bootstrap','web','requirements.lock','package.json','package-lock.json')) {
        Copy-Item -LiteralPath (Join-Path $root $name) -Destination $first -Recurse
    }
    Push-Location $testRoot
    try {
        Run-Check $first @('-ForcePortable','-CheckOnly')
        Move-Item -LiteralPath $first -Destination $second
        $expected=(Get-FileHash -LiteralPath (Join-Path $second 'main.py')).Hash
        [IO.File]::WriteAllText((Join-Path $second 'main.py'),'broken')
        [IO.File]::Delete((Join-Path $second 'bootstrap\launch.ps1'))
        [IO.File]::WriteAllText((Join-Path $second 'bootstrap\guard.ps1'),'broken')
        [IO.File]::Delete((Join-Path $second 'bootstrap\recovery.json'))
        $python=Get-ChildItem -LiteralPath (Join-Path $second '.runtime') -Directory | Where-Object Name -Like 'python-3.14.10-*' | Select-Object -First 1
        $node=Get-ChildItem -LiteralPath (Join-Path $second '.runtime') -Directory | Where-Object Name -Like 'node-v24.24.0-win-*' | Select-Object -First 1
        if (-not $python -or -not $node) { throw 'Portable runtimes missing.' }
        $pythonExe=Join-Path $python.FullName 'python.exe'
        $nodeExe=Join-Path $node.FullName 'node.exe'
        $pythonHash=(Get-FileHash -LiteralPath $pythonExe).Hash
        $nodeHash=(Get-FileHash -LiteralPath $nodeExe).Hash
        [IO.File]::WriteAllText($pythonExe,'broken')
        [IO.File]::WriteAllText($nodeExe,'broken')
        Run-Check $second @('-ForcePortable','-Offline','-CheckOnly')
        if ((Get-FileHash -LiteralPath (Join-Path $second 'main.py')).Hash -ne $expected) { throw 'Source recovery incorrect.' }
        if ((Get-FileHash -LiteralPath $pythonExe).Hash -ne $pythonHash) { throw 'Python recovery incorrect.' }
        if ((Get-FileHash -LiteralPath $nodeExe).Hash -ne $nodeHash) { throw 'Node recovery incorrect.' }
        if ((Get-FileHash -LiteralPath (Join-Path $second 'bootstrap\guard.ps1')).Hash -ne (Get-FileHash -LiteralPath (Join-Path $second 'bootstrap\guard-rescue.ps1')).Hash) { throw 'Guard recovery incorrect.' }
        # Map a deep directory through a temporary drive. The project is moved, not copied.
        $deep=Join-Path (Join-Path $testRoot ('a'*55)) ('b'*55)
        [void][IO.Directory]::CreateDirectory($deep)
        $deepProject=Join-Path $deep 'Tenmiyuka'
        Move-Item -LiteralPath $second -Destination $deepProject
        try {
            Run-Check $deepProject @('-ForcePortable','-Offline','-CheckOnly')
            Run-Check $deepProject @('-ForcePortable','-Offline','-CheckOnly','-SafeMode')
        } finally { Move-Item -LiteralPath $deepProject -Destination $second }
        if (-not (Test-Path -LiteralPath (Join-Path $second 'logs\launch.log'))) { throw 'Log missing.' }
    } finally { Pop-Location }
} finally {
    if (Test-Path -LiteralPath $testRoot) { Remove-Item -LiteralPath $testRoot -Recurse -Force -ErrorAction SilentlyContinue }
}
Write-Host 'Windows launcher smoke tests passed.'
