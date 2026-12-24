"""Regenerate release recovery payload after intentional changes to protected files."""
from __future__ import annotations
import base64
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROTECTED = (
    "bootstrap/runtime.ps1", "bootstrap/launch.ps1", "bootstrap/rescue.ps1",
    "bootstrap/deps.py", "main.py", "storage.py", "cloudru.py", "chat.py", "memory.py", "chat_drafts.py", "persona.py", "persona_reply.py", "dialogue_context.py", "experience.py", "conversation_recall.py", "scene_continuity.py", "local_retrieval.py", "scene_checkpoints.py", "semantic_embeddings.py", "memory_graph.py", "persistent_vectors.py", "memory_ledger.py", "scene_threads.py", "lesson_review.py", "growth_profile.py", "growth_timeline.py", "growth_checks.py", "growth_lab.py", "growth_comparison.py", "mind_journal.py", "wisdom_learning.py", "growth_priorities.py", "queen_biography.py", "soul_development.py", "soul_journal.py", "queen_letters.py", "world_research.py", "world_monitor.py", "world_auto.py", "world_insight.py", "world_providers.py","world_feeds.py", "world_paths.py", "world_quality.py", "world_pdf.py", "world_library.py", "world_diagnostics.py", "decision_reasoning.py", "reasoning_frames.py",
    "web/index.html", "web/style.css", "web/chat.js", "web/memory.js", "web/world_history.js",
    "requirements.lock", "package.json", "package-lock.json", "tools/setup_local_embeddings.py", "tools/check_dialogue.py",
)

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

files = []
for relative in PROTECTED:
    data = (ROOT / relative).read_bytes()
    files.append({"path": relative, "sha256": sha(data), "content": base64.b64encode(data).decode("ascii")})
payload = json.dumps({"schema": 1, "files": files}, separators=(",", ":"), ensure_ascii=True).encode("ascii") + b"\n"
for name in ("recovery.json", "recovery.backup.json"):
    (ROOT / "bootstrap" / name).write_bytes(payload)
guard = (ROOT / "bootstrap/guard.ps1").read_bytes()
(ROOT / "bootstrap/guard-rescue.ps1").write_bytes(guard)

# Only short native drive aliases are used; nested mappings shorten very long paths.
# Use plain single quotes within the PowerShell command to keep cmd quoting predictable.
inline = (
    "$ErrorActionPreference='Stop'; $p=$env:TENMIYUKA_BOOT_ROOT; $maps=@(); $code=1; Write-Host ('Project location: '+$p); "
    "$subst=Join-Path $env:SystemRoot 'System32\\subst.exe'; "
    "try { "
    "while ($p.Length -gt 100 -and $p -match '^[A-Za-z]:\\\\') { "
    "$p=$p.TrimEnd('\\'); $cut=$p.Length; "
    "if($cut -gt 180){$cut=$p.LastIndexOf('\\',180); if($cut -le 3){throw 'Cannot shorten this path; move project to a shorter folder.'}}; "
    "$prefix=$p.Substring(0,$cut); $rest=$p.Substring($cut).TrimStart('\\'); $drive=$null; "
    "foreach($letter in 'Z','Y','X','W','V','U','T','S','R','Q','P','O','N','M','L','K','J','I','H','G','F','E','D'){"
    "if(-not (Get-PSDrive -Name $letter -ErrorAction SilentlyContinue) -and -not (Test-Path -LiteralPath ($letter+':\\'))){$drive=$letter+':';break}}; "
    "if(-not $drive){throw 'No free temporary drive letter.'}; "
    "& $subst $drive $prefix; if($LASTEXITCODE -ne 0){throw 'Temporary drive mapping failed.'}; "
    "$maps+= $drive; if(-not (Get-PSDrive -Name ($drive.TrimEnd(':')) -ErrorAction SilentlyContinue)){New-PSDrive -Name ($drive.TrimEnd(':')) -PSProvider FileSystem -Root ($drive+'\\') | Out-Null}; $p=$drive+'\\'+$rest; Write-Host ('Temporary project drive: '+$p+' (from '+$prefix+')') }; "
    "Set-Location -LiteralPath $p; $env:TENMIYUKA_ROOT=$p; "
    "$valid=$null; foreach($name in 'bootstrap\\guard.ps1','bootstrap\\guard-rescue.ps1'){"
    "$candidate=Join-Path $p $name; if([IO.File]::Exists($candidate) -and (Get-FileHash -LiteralPath $candidate -Algorithm SHA256).Hash -ieq $env:TENMIYUKA_GUARD_SHA){$valid=$candidate;break}}; "
    "if(-not $valid){foreach($name in 'bootstrap\\guard.ps1','bootstrap\\guard-rescue.ps1'){$candidate=Join-Path $p $name; if([IO.File]::Exists($candidate)){Write-Host ('Guard hash mismatch: '+$candidate+' '+(Get-FileHash -LiteralPath $candidate -Algorithm SHA256).Hash)}else{Write-Host ('Guard missing: '+$candidate)}}; throw 'Both integrity guards missing or damaged; download a fresh project.'}; "
    "& $valid; $code=$LASTEXITCODE "
    "} catch { Write-Host ('[ERROR] '+$_.Exception.Message); $code=1 } finally { "
    "Set-Location -LiteralPath $env:SystemRoot; for($i=$maps.Count-1;$i -ge 0;$i--){& $subst $maps[$i] /D | Out-Null} }; exit $code"
)
bat = r"""@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Tenmiyuka
chcp 65001 >nul
set "TENMIYUKA_CHECK_ONLY=0"
set "TENMIYUKA_BACKUP_DB=0"
set "TENMIYUKA_FORCE_PORTABLE=0"
set "TENMIYUKA_WITH_NODE=0"
set "TENMIYUKA_OFFLINE=0"
set "TENMIYUKA_SAFE_MODE=0"
set "TENMIYUKA_GUARD_SHA=GUARD_HASH"
set "TENMIYUKA_RECOVERY_SHA=RECOVERY_HASH"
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
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -Command "INLINE_COMMAND"
set "RESULT=%ERRORLEVEL%"
if "%PUSHED%"=="1" popd
if not "%RESULT%"=="0" echo [ERROR] Tenmiyuka stopped with code %RESULT%.
if /i not "%TENMIYUKA_NO_PAUSE%"=="1" pause
exit /b %RESULT%
"""
bat = bat.replace("GUARD_HASH", sha(guard)).replace("RECOVERY_HASH", sha(payload)).replace("INLINE_COMMAND", inline)
(ROOT / "Tenmiyuka.bat").write_bytes(bat.replace("\n", "\r\n").encode("ascii"))
print(f"Recovery sealed: {len(files)} files | {sha(payload)}")
