"""Install only locked wheel/npm dependencies into this project, never globally."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import urllib.request

ROOT = Path(os.environ["TENMIYUKA_ROOT"])
RUNTIME = ROOT / ".runtime"
OFFLINE = os.environ.get("TENMIYUKA_OFFLINE") == "1"
PIP_FILENAME = "pip-26.2.2-py3-none-any.whl"
PIP_URL = "https://files.pythonhosted.org/packages/3f/06/3e4420302363fbb71be3c7f35ce042f54bfca330e3e66b3a2e3c4cca579f/" + PIP_FILENAME
PIP_HASH = "fd7f4dfa8190e014013b9f08f3e973f4e4c26ffd179a204895533a7254813a70"


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def tree_digest(directory: Path) -> str:
    h = hashlib.sha256()
    if directory.exists():
        for path in sorted(directory.rglob("*")):
            if path.is_symlink():
                raise RuntimeError(f"Unexpected symlink in dependencies: {path}")
            if path.is_file() and "__pycache__" not in path.parts:
                h.update(path.relative_to(directory).as_posix().encode())
                h.update(bytes.fromhex(digest(path)))
    return h.hexdigest()


def run(args: list[str], cwd: Path = ROOT) -> None:
    env = os.environ.copy()
    # Do not let user-level npm or Python configuration install globally.
    env.pop("NODE_OPTIONS", None)
    env.pop("PYTHONPATH", None)
    subprocess.run(args, cwd=cwd, env=env, check=True)


def pip_wheel() -> Path:
    downloads = RUNTIME / "downloads"
    downloads.mkdir(parents=True, exist_ok=True)
    file = downloads / PIP_FILENAME
    if file.is_file() and digest(file) == PIP_HASH:
        return file
    if OFFLINE:
        raise RuntimeError(f"Offline: verified {PIP_FILENAME} is needed.")
    partial = file.with_suffix(".part")
    try:
        with urllib.request.urlopen(PIP_URL, timeout=90) as source, partial.open("wb") as target:
            shutil.copyfileobj(source, target)
        if digest(partial) != PIP_HASH:
            raise RuntimeError("pip wheel SHA-256 mismatch.")
        partial.replace(file)
    finally:
        partial.unlink(missing_ok=True)
    return file


def provision_python() -> None:
    lock = ROOT / "requirements.lock"
    required = [line for line in lock.read_text("utf-8").splitlines() if line.strip() and not line.lstrip().startswith("#")]
    if not required:
        print("Python dependencies: standard library only.", flush=True)
        return
    target = RUNTIME / "site-packages"
    stamp = RUNTIME / "python-deps.json"
    key = hashlib.sha256((digest(lock) + sys.version + sys.platform).encode()).hexdigest()
    try:
        saved = json.loads(stamp.read_text("utf-8"))
        if target.is_dir() and saved == {"lock": key, "tree": tree_digest(target)}:
            print("Python dependencies: verified cached installation.", flush=True)
            return
    except (OSError, ValueError, RuntimeError):
        pass
    wheelhouse = RUNTIME / "wheelhouse"
    wheelhouse.mkdir(exist_ok=True)
    wheel = pip_wheel()
    # Load verified pip directly from its wheel, also works with embeddable Python.
    cmd = [sys.executable, "-I", "-B", "-c",
           "import sys,runpy;sys.path.insert(0,sys.argv.pop(1));runpy.run_module('pip',run_name='__main__')",
           str(wheel), "--isolated", "--disable-pip-version-check", "--no-input"]
    if not OFFLINE:
        run(cmd + ["download", "--require-hashes", "--only-binary=:all:", "--dest", str(wheelhouse),
                   "-r", str(lock)])
    with tempfile.TemporaryDirectory(prefix="deps-", dir=RUNTIME) as tmp:
        stage = Path(tmp) / "site"
        run(cmd + ["install", "--no-index", "--find-links", str(wheelhouse), "--only-binary=:all:",
                   "--require-hashes", "--no-compile", "--target", str(stage), "-r", str(lock)])
        stamp.unlink(missing_ok=True)
        if target.exists():
            shutil.rmtree(target)
        stage.replace(target)
    stamp.write_text(json.dumps({"lock": key, "tree": tree_digest(target)}), "utf-8")
    print("Python dependencies installed and checked.", flush=True)


def provision_node() -> None:
    package = ROOT / "package.json"
    lock = ROOT / "package-lock.json"
    manifest = json.loads(package.read_text("utf-8"))
    locked = json.loads(lock.read_text("utf-8"))
    if locked.get("lockfileVersion") != 3:
        raise RuntimeError("package-lock.json v3 required.")
    # Empty package manifests are genuinely dependency-free.
    if not any(manifest.get(kind) for kind in ("dependencies", "devDependencies", "optionalDependencies")):
        if set(locked.get("packages", {})) != {""}:
            raise RuntimeError("Stale npm lockfile.")
        print("npm dependencies: none.", flush=True)
        return
    node = Path(os.environ["TENMIYUKA_NODE"])
    npm = node.parent / "node_modules/npm/bin/npm-cli.js"
    modules = ROOT / "node_modules"
    stamp = RUNTIME / "npm-deps.json"
    version = subprocess.check_output([str(node), "--version"], text=True).strip()
    key = hashlib.sha256((digest(package) + digest(lock) + version).encode()).hexdigest()
    try:
        if modules.is_dir() and json.loads(stamp.read_text("utf-8")) == {"lock": key, "tree": tree_digest(modules)}:
            print("npm dependencies: verified cached installation.", flush=True)
            return
    except (OSError, ValueError, RuntimeError):
        pass
    stamp.unlink(missing_ok=True)
    cmd = [str(node), str(npm), "ci", "--ignore-scripts", "--no-audit", "--no-fund",
           "--include=dev", "--cache", str(RUNTIME / "npm-cache"), "--no-global"]
    cmd.append("--offline" if OFFLINE else "--prefer-offline")
    run(cmd)
    stamp.write_text(json.dumps({"lock": key, "tree": tree_digest(modules)}), "utf-8")
    print("npm dependencies installed and checked.", flush=True)


if __name__ == "__main__":
    try:
        provision_python()
        provision_node()
    except Exception as exc:
        print(f"Dependencies: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(1)
