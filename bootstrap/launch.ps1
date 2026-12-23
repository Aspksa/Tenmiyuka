# Normal launch: Python is required; Node only for explicit tools or actual dependencies.
. (Join-Path $PSScriptRoot 'runtime.ps1')
try {
    $python=Get-Python
    $manifest=[IO.File]::ReadAllText((Join-Path $root 'package.json'),[Text.Encoding]::UTF8) | ConvertFrom-Json
    $needNode=($env:TENMIYUKA_WITH_NODE -eq '1')
    foreach ($kind in @('dependencies','devDependencies','optionalDependencies')) {
        $property=$manifest.PSObject.Properties[$kind]
        if ($property -and $property.Value -and @($property.Value.PSObject.Properties).Count -gt 0) { $needNode=$true }
    }
    $node=$null
    try { $node=Get-Node $needNode } catch {
        if ($needNode) { throw }
        Write-Log "Optional Node.js unavailable: $($_.Exception.Message)"
    }
    $env:TENMIYUKA_NODE=$node
    $env:TENMIYUKA_PYTHON=$python
    $env:TENMIYUKA_SAFE_MODE='0'
    Write-Log "Python: $(& $python --version)"
    if ($node) { Write-Log "Node.js: $(& $node --version)" }
    else { Write-Log 'Node.js: not needed; full Python server available.' }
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
