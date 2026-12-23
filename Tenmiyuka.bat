@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Tenmiyuka
chcp 65001 >nul
set "TENMIYUKA_CHECK_ONLY=0"
set "TENMIYUKA_BACKUP_DB=0"
set "TENMIYUKA_FORCE_PORTABLE=0"
set "TENMIYUKA_WITH_NODE=0"
set "TENMIYUKA_OFFLINE=0"
set "TENMIYUKA_SAFE_MODE=0"
set "TENMIYUKA_GUARD_SHA=d54d174cf019459eb9dcb974e5b3472d2c46b489eacba694f5edb0ee33aeb684"
set "TENMIYUKA_RECOVERY_SHA=21c72a12a3b63896b139ef4c721cca0994b966564d5de23e64a47ccbced6a396"
set "TENMIYUKA_BOOT_ROOT=%~dp0"
:args
if "%~1"=="" goto start
if /i "%~1"=="-BackupDB" set "TENMIYUKA_BACKUP_DB=1"
if /i "%~1"=="-CheckOnly" set "TENMIYUKA_CHECK_ONLY=1"
if /i "%~1"=="-ForcePortable" set "TENMIYUKA_FORCE_PORTABLE=1"
if /i "%~1"=="-WithNode" set "TENMIYUKA_WITH_NODE=1"
if /i "%~1"=="-Offline" set "TENMIYUKA_OFFLINE=1"
if /i "%~1"=="-SafeMode" set "TENMIYUKA_SAFE_MODE=1"
if /i "%~1"=="-NoBrowser" set "TENMIYUKA_NO_BROWSER=1"
shift /1
goto args
:start
if "%TENMIYUKA_BACKUP_DB%"=="1" set "TENMIYUKA_SAFE_MODE=1"
set "PUSHED=0"
pushd "%TENMIYUKA_BOOT_ROOT%" >nul 2>nul
if errorlevel 1 goto launch
set "PUSHED=1"
:launch
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $p=$env:TENMIYUKA_BOOT_ROOT; $maps=@(); $code=1; Write-Host ('Project location: '+$p); $subst=Join-Path $env:SystemRoot 'System32\subst.exe'; try { while ($p.Length -gt 100 -and $p -match '^[A-Za-z]:\\') { $p=$p.TrimEnd('\'); $cut=$p.Length; if($cut -gt 180){$cut=$p.LastIndexOf('\',180); if($cut -le 3){throw 'Cannot shorten this path; move project to a shorter folder.'}}; $prefix=$p.Substring(0,$cut); $rest=$p.Substring($cut).TrimStart('\'); $drive=$null; foreach($letter in 'Z','Y','X','W','V','U','T','S','R','Q','P','O','N','M','L','K','J','I','H','G','F','E','D'){if(-not (Get-PSDrive -Name $letter -ErrorAction SilentlyContinue) -and -not (Test-Path -LiteralPath ($letter+':\'))){$drive=$letter+':';break}}; if(-not $drive){throw 'No free temporary drive letter.'}; & $subst $drive $prefix; if($LASTEXITCODE -ne 0){throw 'Temporary drive mapping failed.'}; $maps+= $drive; if(-not (Get-PSDrive -Name ($drive.TrimEnd(':')) -ErrorAction SilentlyContinue)){New-PSDrive -Name ($drive.TrimEnd(':')) -PSProvider FileSystem -Root ($drive+'\') | Out-Null}; $p=$drive+'\'+$rest; Write-Host ('Temporary project drive: '+$p+' (from '+$prefix+')') }; Set-Location -LiteralPath $p; $env:TENMIYUKA_ROOT=$p; $valid=$null; foreach($name in 'bootstrap\guard.ps1','bootstrap\guard-rescue.ps1'){$candidate=Join-Path $p $name; if([IO.File]::Exists($candidate) -and (Get-FileHash -LiteralPath $candidate -Algorithm SHA256).Hash -ieq $env:TENMIYUKA_GUARD_SHA){$valid=$candidate;break}}; if(-not $valid){foreach($name in 'bootstrap\guard.ps1','bootstrap\guard-rescue.ps1'){$candidate=Join-Path $p $name; if([IO.File]::Exists($candidate)){Write-Host ('Guard hash mismatch: '+$candidate+' '+(Get-FileHash -LiteralPath $candidate -Algorithm SHA256).Hash)}else{Write-Host ('Guard missing: '+$candidate)}}; throw 'Both integrity guards missing or damaged; download a fresh project.'}; & $valid; $code=$LASTEXITCODE } catch { Write-Host ('[ERROR] '+$_.Exception.Message); $code=1 } finally { Set-Location -LiteralPath $env:SystemRoot; for($i=$maps.Count-1;$i -ge 0;$i--){& $subst $maps[$i] /D | Out-Null} }; exit $code"
set "RESULT=%ERRORLEVEL%"
if "%PUSHED%"=="1" popd
if not "%RESULT%"=="0" echo [ERROR] Tenmiyuka stopped with code %RESULT%.
if /i not "%TENMIYUKA_NO_PAUSE%"=="1" pause
exit /b %RESULT%
