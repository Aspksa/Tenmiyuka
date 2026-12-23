# Tenmiyuka portable Windows bootstrap (Windows PowerShell 5.1+).
[CmdletBinding()]
param(
    [switch]$CheckOnly,
    [switch]$ForcePortable,
    [switch]$Offline
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0
$ProgressPreference = 'SilentlyContinue'

$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$runtime = Join-Path $root '.runtime'
$logDir = Join-Path $root 'logs'
$log = Join-Path $logDir 'launch.log'
$version = '3.14.10'
# SHA-256 values from https://www.python.org/downloads/release/python-31410/
$packages = @{
    AMD64 = @{ Suffix = 'amd64'; Hash = '90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159' }
    X86   = @{ Suffix = 'win32'; Hash = '11a28e8c00a6d8f56b0a6164d52546133a9ed015a5b33e04536917e4fd6e306c' }
    ARM64 = @{ Suffix = 'arm64'; Hash = 'bbe116bb1248820359cbf25127ac5c7794ea161869d83686cfbc9a45203ff836' }
}
$lock = $null
$exitCode = 1

function Write-Log([string]$Message) {
    $line = ('[{0:yyyy-MM-dd HH:mm:ss}] {1}' -f (Get-Date), $Message)
    Write-Host $line
    try {
        [IO.File]::AppendAllText($log, $line + [Environment]::NewLine,
            (New-Object System.Text.UTF8Encoding($false)))
    } catch { Write-Warning "Cannot write log: $($_.Exception.Message)" }
}

function Test-Python([string]$Exe) {
    if (-not $Exe -or -not [IO.File]::Exists($Exe)) { return $false }
    # Store aliases do not guarantee an installed interpreter.
    if ($Exe -match '(?i)\\Microsoft\\WindowsApps\\') { return $false }
    try {
        $ErrorActionPreference = 'Continue'
        & $Exe -I -B -c 'import sys, ssl, sqlite3, hashlib; sys.exit(0 if (3, 13) <= sys.version_info[:2] < (4, 0) else 1)' 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch { return $false }
}

function Get-SystemPython {
    $candidates = New-Object 'System.Collections.Generic.List[string]'
    foreach ($name in @('python.exe', 'python3.exe')) {
        foreach ($cmd in @(Get-Command $name -CommandType Application -All -ErrorAction SilentlyContinue)) {
            if ($cmd) { $candidates.Add($cmd.Source) }
        }
    }
    # Read PEP 514 registry entries (no registry writes or installation).
    foreach ($key in @('HKCU:\Software\Python\PythonCore', 'HKLM:\Software\Python\PythonCore', 'HKLM:\Software\WOW6432Node\Python\PythonCore')) {
        foreach ($tag in @(Get-ChildItem -LiteralPath $key -ErrorAction SilentlyContinue)) {
            $install = Get-Item -LiteralPath ($tag.PSPath + '\InstallPath') -ErrorAction SilentlyContinue
            if ($install) {
                $exe = $install.GetValue('ExecutablePath')
                if ($exe) { $candidates.Add([string]$exe) }
                $dir = $install.GetValue('')
                if ($dir) { $candidates.Add((Join-Path $dir 'python.exe')) }
            }
        }
    }
    foreach ($exe in ($candidates | Select-Object -Unique)) {
        if (Test-Python $exe) { return $exe }
    }
    return $null
}

function Test-Hash([string]$Path, [string]$Expected) {
    return ([IO.File]::Exists($Path) -and
        (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash -ieq $Expected)
}

function Get-PortablePython([hashtable]$Package) {
    $filename = "python-$version-embed-$($Package.Suffix).zip"
    $target = Join-Path $runtime "python-$version-$($Package.Suffix)"
    $python = Join-Path $target 'python.exe'
    if (Test-Python $python) {
        Write-Log "Using cached portable Python: $python"
        return $python
    }

    $downloads = Join-Path $runtime 'downloads'
    [void][IO.Directory]::CreateDirectory($downloads)
    $archive = Join-Path $downloads $filename
    if (-not (Test-Hash $archive $Package.Hash)) {
        if ($Offline) { throw "Offline: place the verified $filename in $downloads or use a compatible installed Python." }
        $url = "https://www.python.org/ftp/python/$version/$filename"
        $downloaded = $false
        $part = $archive + '.part'
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
        for ($attempt = 1; $attempt -le 3; $attempt++) {
            try {
                Write-Log "Downloading official Python archive ($attempt/3): $url"
                if ([IO.File]::Exists($part)) { [IO.File]::Delete($part) }
                Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $part -TimeoutSec 120 -ErrorAction Stop
                if (-not (Test-Hash $part $Package.Hash)) {
                    throw 'SHA-256 mismatch; refusing to run the archive.'
                }
                if ([IO.File]::Exists($archive)) { [IO.File]::Delete($archive) }
                [IO.File]::Move($part, $archive)
                $downloaded = $true
                break
            } catch {
                Write-Log "Download failed: $($_.Exception.Message)"
                if ($attempt -lt 3) { Start-Sleep -Seconds (2 * $attempt) }
            } finally {
                if ([IO.File]::Exists($part)) { [IO.File]::Delete($part) }
            }
        }
        if (-not $downloaded) { throw "Python download failed. Check internet access or place $filename in $downloads." }
    }
    # Verify a cached or manually provided ZIP too, never extract unverified data.
    if (-not (Test-Hash $archive $Package.Hash)) { throw 'Archive verification failed.' }
    Write-Log 'SHA-256 verified. Extracting isolated runtime.'
    $stage = Join-Path $runtime ('stage-' + [Guid]::NewGuid().ToString('N'))
    [void][IO.Directory]::CreateDirectory($stage)
    try {
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::ExtractToDirectory($archive, $stage)
        $stagedPython = Join-Path $stage 'python.exe'
        if (-not (Test-Python $stagedPython)) {
            throw 'Extracted Python failed self-test (version or runtime dependencies).'
        }
        # The embedded Python path file stays isolated; allow project imports using a relative entry.
        # It resolves relative to the runtime directory, even after moving the project.
        $pth = Join-Path $stage ('python' + ($version.Split('.')[0..1] -join '') + '._pth')
        if (-not [IO.File]::Exists($pth)) { throw 'Portable Python path configuration missing.' }
        [IO.File]::AppendAllText($pth, "`r`n..\..`r`n", [Text.Encoding]::ASCII)
        if ([IO.Directory]::Exists($target)) {
            $broken = $target + '.broken-' + [Guid]::NewGuid().ToString('N')
            [IO.Directory]::Move($target, $broken)
            Write-Log "Previous broken runtime preserved: $broken"
        }
        [IO.Directory]::Move($stage, $target)
    } finally {
        if ([IO.Directory]::Exists($stage)) { [IO.Directory]::Delete($stage, $true) }
    }
    if (-not (Test-Python $python)) { throw 'Portable Python failed final self-test.' }
    return $python
}

try {
    Set-Location -LiteralPath $root
    [void][IO.Directory]::CreateDirectory($runtime)
    [void][IO.Directory]::CreateDirectory($logDir)
    try {
        $lock = [IO.File]::Open((Join-Path $runtime 'launch.lock'), [IO.FileMode]::OpenOrCreate,
            [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
    } catch [IO.IOException] { throw 'Another Tenmiyuka launch may be active, or the project is not writable.' }
    Write-Log "Project folder: $root"
    $entry = Join-Path $root 'main.py'
    if (-not [IO.File]::Exists($entry)) { throw 'main.py is missing. Extract the complete project.' }

    $arch = $env:PROCESSOR_ARCHITEW6432
    if (-not $arch) { $arch = $env:PROCESSOR_ARCHITECTURE }
    if (-not $packages.ContainsKey($arch)) { throw "Unsupported Windows architecture: $arch" }
    $package = $packages[$arch]
    $local = Join-Path $runtime "python-$version-$($package.Suffix)\python.exe"
    $python = $null
    if (Test-Python $local) {
        $python = $local
        Write-Log "Using portable Python: $python"
    } elseif (-not $ForcePortable) {
        $python = Get-SystemPython
        if ($python) { Write-Log "Using installed Python: $python" }
    }
    if (-not $python) { $python = Get-PortablePython $package }
    $reportedVersion = & $python -I -B --version
    if ($LASTEXITCODE -ne 0) { throw 'Python version check failed.' }
    Write-Log "$reportedVersion | $python"
    $env:TENMIYUKA_ROOT = $root
    if ($CheckOnly) {
        & $python -I -B -X utf8 $entry --check
    } else {
        & $python -I -B -X utf8 $entry
    }
    $exitCode = $LASTEXITCODE
    Write-Log "Application exit code: $exitCode"
} catch {
    Write-Log "ERROR: $($_.Exception.Message)"
    $exitCode = 1
} finally {
    if ($lock) { $lock.Dispose() }
}
exit $exitCode
