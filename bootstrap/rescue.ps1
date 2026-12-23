# Independent reduced startup. No Node/npm or third-party dependency loading.
. (Join-Path $PSScriptRoot 'runtime.ps1')
try {
    $python=Get-Python
    $env:TENMIYUKA_SAFE_MODE='1'
    $env:TENMIYUKA_PYTHON=$python
    $env:TENMIYUKA_NODE=''
    Write-Log 'Safe mode: Python diagnostics only.'
    if ($env:TENMIYUKA_CHECK_ONLY -eq '1') {
        & $python -I -B -X utf8 (Join-Path $root 'main.py') --check
    } else {
        & $python -I -B -X utf8 (Join-Path $root 'main.py')
    }
    exit $LASTEXITCODE
} catch { Write-Log "Recovery failed: $($_.Exception.Message)"; exit 21 }
