# Normal launch: both runtimes, locked dependencies and local server.
. (Join-Path $PSScriptRoot 'runtime.ps1')
try {
    $python=Get-Python
    $node=Get-Node
    $env:TENMIYUKA_NODE=$node
    $env:TENMIYUKA_PYTHON=$python
    $env:TENMIYUKA_SAFE_MODE='0'
    Write-Log "Python: $(& $python --version)"
    Write-Log "Node.js: $(& $node --version)"
    & $python -I -B -X utf8 (Join-Path $root 'bootstrap\deps.py')
    if ($LASTEXITCODE -ne 0) { throw 'Dependency provisioning failed.' }
    if ($env:TENMIYUKA_CHECK_ONLY -eq '1') {
        & $python -I -B -X utf8 (Join-Path $root 'main.py') --check
    } else {
        & $python -I -B -X utf8 (Join-Path $root 'main.py')
    }
    exit $LASTEXITCODE
} catch {
    Write-Log "Normal startup failed: $($_.Exception.Message)"
    exit 20
}
