# Verified, machine-local runtime provisioning. Windows PowerShell 5.1+.
Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$script:root = $env:TENMIYUKA_ROOT
if (-not $script:root) { throw 'Start Tenmiyuka.bat.' }
$script:runtime = Join-Path $script:root '.runtime'
$script:logDir = Join-Path $script:root 'logs'
$script:log = Join-Path $script:logDir 'launch.log'
$script:offline = $env:TENMIYUKA_OFFLINE -eq '1'
$script:forcePortable = $env:TENMIYUKA_FORCE_PORTABLE -eq '1'
$script:arch = $env:PROCESSOR_ARCHITEW6432
if (-not $script:arch) { $script:arch = $env:PROCESSOR_ARCHITECTURE }

function Write-Log([string]$Message) {
    $line = ('[{0:yyyy-MM-dd HH:mm:ss}] {1}' -f (Get-Date), $Message)
    Write-Host $line
    try {
        [void][IO.Directory]::CreateDirectory($script:logDir)
        [IO.File]::AppendAllText($script:log, $line + [Environment]::NewLine,
            (New-Object System.Text.UTF8Encoding($false)))
    } catch { Write-Warning $_.Exception.Message }
}
function Test-Hash([string]$Path, [string]$Expected) {
    if (-not [IO.File]::Exists($Path)) { return $false }
    try { return ((Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash -ieq $Expected) }
    catch { return $false }
}
function Get-Archive([string]$Filename, [string]$Url, [string]$Hash) {
    $downloads = Join-Path $script:runtime 'downloads'
    [void][IO.Directory]::CreateDirectory($downloads)
    $archive = Join-Path $downloads $Filename
    if (Test-Hash $archive $Hash) { return $archive }
    if ($script:offline) { throw "Offline: verified archive missing or corrupted: $archive" }
    $part = $archive + '.part'
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    for ($attempt=1; $attempt -le 3; $attempt++) {
        try {
            Write-Log "Downloading $Filename ($attempt/3)"
            if ([IO.File]::Exists($part)) { [IO.File]::Delete($part) }
            Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $part -TimeoutSec 180 -ErrorAction Stop
            if (-not (Test-Hash $part $Hash)) { throw 'SHA-256 mismatch.' }
            if ([IO.File]::Exists($archive)) { [IO.File]::Delete($archive) }
            [IO.File]::Move($part, $archive)
            return $archive
        } catch {
            Write-Log "Download failed: $($_.Exception.Message)"
            if ($attempt -lt 3) { Start-Sleep -Seconds (2*$attempt) }
        } finally {
            if ([IO.File]::Exists($part)) { [IO.File]::Delete($part) }
        }
    }
    throw "Cannot download $Filename"
}
function Get-StreamHash([IO.Stream]$Stream) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($sha.ComputeHash($Stream)) }
    finally { $sha.Dispose() }
}
function Test-ArchiveTree([string]$Archive, [string]$Directory, [string]$Prefix) {
    # Never execute cached files unless their full file set matches the pinned archive.
    if (-not [IO.Directory]::Exists($Directory)) { return $false }
    $zip = $null
    try {
        if (([IO.File]::GetAttributes($Directory) -band [IO.FileAttributes]::ReparsePoint) -ne 0) { return $false }
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $zip = [IO.Compression.ZipFile]::OpenRead($Archive)
        $expected = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
        foreach ($entry in $zip.Entries) {
            if (-not $entry.Name) { continue }
            $name = $entry.FullName.Replace('\','/')
            if ($Prefix) {
                if (-not $name.StartsWith($Prefix,[StringComparison]::Ordinal)) { return $false }
                $name = $name.Substring($Prefix.Length)
            }
            if (-not $name -or $name -match '(^/|(^|/)\.\.(/|$)|:)') { return $false }
            $relative = $name.Replace('/','\')
            if (-not $expected.Add($relative)) { return $false }
            $path = Join-Path $Directory $relative
            if (-not [IO.File]::Exists($path)) { return $false }
            $attrs = [IO.File]::GetAttributes($path)
            if (($attrs -band [IO.FileAttributes]::ReparsePoint) -ne 0) { return $false }
            $a = $entry.Open()
            $b = $null
            try {
                $b = [IO.File]::OpenRead($path)
                if ((Get-StreamHash $a) -ne (Get-StreamHash $b)) { return $false }
            } finally { $a.Dispose(); if ($b) { $b.Dispose() } }
        }
        foreach ($item in @(Get-ChildItem -LiteralPath $Directory -Force -Recurse)) {
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { return $false }
            if (-not $item.PSIsContainer) {
                $rel = $item.FullName.Substring($Directory.TrimEnd('\').Length+1)
                if (-not $expected.Contains($rel)) { return $false }
            }
        }
        return $true
    } catch { return $false }
    finally { if ($zip) { $zip.Dispose() } }
}
function Install-VerifiedRuntime([hashtable]$Spec) {
    $archive = Get-Archive $Spec.File $Spec.Url $Spec.Hash
    $target = Join-Path $script:runtime $Spec.Target
    if (Test-ArchiveTree $archive $target $Spec.Prefix) {
        Write-Log "Runtime integrity OK: $($Spec.Target)"
        return $target
    }
    Write-Log "Installing or repairing $($Spec.Target) from verified ZIP"
    $stage = Join-Path $script:runtime ('stage-' + [Guid]::NewGuid().ToString('N'))
    [void][IO.Directory]::CreateDirectory($stage)
    try {
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::ExtractToDirectory($archive,$stage)
        $candidate = $stage
        if ($Spec.Prefix) { $candidate = Join-Path $stage $Spec.Prefix.TrimEnd('/') }
        if (-not (Test-ArchiveTree $archive $candidate $Spec.Prefix)) { throw 'Extracted runtime integrity failure.' }
        if ([IO.Directory]::Exists($target)) {
            $broken = $target + '.broken-' + [Guid]::NewGuid().ToString('N')
            [IO.Directory]::Move($target,$broken)
            Write-Log "Previous runtime retained: $broken"
        }
        [IO.Directory]::Move($candidate,$target)
    } finally { if ([IO.Directory]::Exists($stage)) { [IO.Directory]::Delete($stage,$true) } }
    return $target
}
function Test-Python([string]$Exe) {
    if (-not $Exe -or -not [IO.File]::Exists($Exe) -or $Exe -match '(?i)\\Microsoft\\WindowsApps\\') { return $false }
    try {
        $ErrorActionPreference='Continue'
        & $Exe -I -B -c 'import sys, ssl, sqlite3, hashlib; sys.exit(0 if (3,13) <= sys.version_info[:2] < (4,0) else 1)' 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch { return $false }
}
function Find-SystemPython {
    $candidates = New-Object 'System.Collections.Generic.List[string]'
    foreach ($name in @('python.exe','python3.exe')) {
        foreach ($cmd in @(Get-Command $name -CommandType Application -All -ErrorAction SilentlyContinue)) {
            if ($cmd) { $candidates.Add($cmd.Source) }
        }
    }
    foreach ($key in @('HKCU:\Software\Python\PythonCore','HKLM:\Software\Python\PythonCore','HKLM:\Software\WOW6432Node\Python\PythonCore')) {
        foreach ($tag in @(Get-ChildItem -LiteralPath $key -ErrorAction SilentlyContinue)) {
            $install = Get-Item -LiteralPath ($tag.PSPath + '\InstallPath') -ErrorAction SilentlyContinue
            if ($install) {
                $exe=$install.GetValue('ExecutablePath'); if ($exe) { $candidates.Add([string]$exe) }
                $dir=$install.GetValue(''); if ($dir) { $candidates.Add((Join-Path $dir 'python.exe')) }
            }
        }
    }
    foreach ($exe in ($candidates | Select-Object -Unique)) {
        if (Test-Python $exe) { return $exe }
    }
    return $null
}
function Get-Python {
    $v='3.14.10'
    # Python.org release checksums.
    $variants=@{
        AMD64=@('amd64','90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159')
        X86=@('win32','11a28e8c00a6d8f56b0a6164d52546133a9ed015a5b33e04536917e4fd6e306c')
        ARM64=@('arm64','bbe116bb1248820359cbf25127ac5c7794ea161869d83686cfbc9a45203ff836')
    }
    if (-not $variants.ContainsKey($script:arch)) { throw "Unsupported architecture: $script:arch" }
    $p=$variants[$script:arch]; $file="python-$v-embed-$($p[0]).zip"
    $spec=@{File=$file;Url="https://www.python.org/ftp/python/$v/$file";Hash=$p[1];Target="python-$v-$($p[0])";Prefix=''}
    $cache=Join-Path $script:runtime "downloads\$file"
    if (-not $script:forcePortable -and -not (Test-Hash $cache $spec.Hash)) {
        $system=Find-SystemPython
        if ($system) { Write-Log "Installed Python: $system"; return $system }
    }
    $dir=Install-VerifiedRuntime $spec
    $exe=Join-Path $dir 'python.exe'
    if (-not (Test-Python $exe)) { throw 'Verified Python failed execution check.' }
    return $exe
}
function Test-Node([string]$Exe) {
    if (-not $Exe -or -not [IO.File]::Exists($Exe) -or $Exe -match '(?i)\\Microsoft\\WindowsApps\\') { return $false }
    $npm=Join-Path ([IO.Path]::GetDirectoryName($Exe)) 'node_modules\npm\bin\npm-cli.js'
    if (-not [IO.File]::Exists($npm)) { return $false }
    try {
        $ErrorActionPreference='Continue'
        $v = & $Exe --version 2>$null
        if ($LASTEXITCODE -ne 0 -or $v -notmatch '^v24\.\d+\.\d+') { return $false }
        & $Exe $npm --version 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch { return $false }
}
function Get-Node([bool]$Required=$false) {
    $v='24.24.0'
    # Node.js LTS security release, checksums from official release page.
    $variants=@{
        AMD64=@('x64','97cde0e6f2bfc44422cdb37ea507ca06f257b8bd70852ee532d44684e46561fc')
        ARM64=@('arm64','e182bd1026a6811c5ef22d8380dcc0bbb78006f752ee911f830f9b418e0da22f')
    }
    if (-not $variants.ContainsKey($script:arch)) {
        if ($Required) { throw "Requested Node.js 24 has no official Windows $script:arch build." }
        return $null
    }
    $p=$variants[$script:arch]; $base="node-v$v-win-$($p[0])"; $file="$base.zip"
    $spec=@{File=$file;Url="https://nodejs.org/dist/v$v/$file";Hash=$p[1];Target=$base;Prefix="$base/"}
    $cache=Join-Path $script:runtime "downloads\$file"
    if (-not $script:forcePortable -and -not (Test-Hash $cache $spec.Hash)) {
        foreach ($cmd in @(Get-Command node.exe -CommandType Application -All -ErrorAction SilentlyContinue)) {
            if ($cmd -and (Test-Node $cmd.Source)) { Write-Log "Installed Node.js: $($cmd.Source)"; return $cmd.Source }
        }
    }
    # An empty dependency manifest never triggers a Node.js download.
    if (-not $Required -and -not (Test-Hash $cache $spec.Hash)) { return $null }
    $dir=Install-VerifiedRuntime $spec; $exe=Join-Path $dir 'node.exe'
    if (-not (Test-Node $exe)) { throw 'Verified Node.js or npm failed execution check.' }
    return $exe
}
