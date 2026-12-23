"""OPTIONAL explicit public download. Normal program startup never imports this tool.

Windows PowerShell (from project root):
    py -3.13 tools/setup_local_embeddings.py --install
Portable runtime (use the same executable shown in the launch log):
    .\\.runtime\\python-3.14.10-amd64\\python.exe tools/setup_local_embeddings.py --install
Close Tenmiyuka first. Only these pinned public binary wheels & two model assets
are downloaded. No user DB, messages, credentials, or account are read.
"""
from pathlib import Path
import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from semantic_embeddings import ASSETS, MODEL, REVISION, abi, home, verify_asset

# Published CPython 3.13/3.14 x86-64 binary wheels (Linux / Windows).
# No training, GPU, Transformers, HF Hub client, or remote custom model code.
WHEELS = {
    "onnxruntime==1.24.4": ("e30c972bc02e072911aabb6891453ec73795386c0af2b761b65444b8a4c4745f","3b6ba8b0181a3aa88edab00eb01424ffc06f42e71095a91186c2249415fcff93","14ed1f197fab812b695a5eaddb536c635e58a2fbbe50a517c78f082cc6ce9177","311e309f573bf3c12aa5723e23823077f83d5e412a18499d4485c7eb41040858"),
    "numpy==2.3.5": ("11e06aa0af8c0f05104d56450d6093ee639e15f24ecf62d417329d06e522e017","00dc4e846108a382c5869e77c6ed514394bdeb3403461d25a829711041217d5b","fffe29a1ef00883599d1dc2c51aa2e5d80afe49523c261a74933df395c15c520","e6a0bc88393d65807d751a614207b7129a310ca4fe76a74e5c7da5fa5671417e"),
    "tokenizers==0.22.1": ("e2ef6063d7a84994129732b47e7915e8710f27f99f3a3260b8a38fc7ccd083f4","65fd6e3fb11ca1e78a6a93602490f134d1fdeb13bcef99389d5102ea318ed138"),
    "packaging==25.0": ("29572ef2b1f17581046b3a2227d5c611fb25ec70ca1ba8554b24b0e69331a484",),
    "flatbuffers==25.9.23": ("255538574d6cb6d0a79a17ec8bc0d30985913b87513a01cce8bcdb6b4c44d0e2",),
}
PIP_URL="https://files.pythonhosted.org/packages/44/3c/d717024885424591d5376220b5e836c2d5293ce2011523c9de23ff7bf068/pip-25.3-py3-none-any.whl"
PIP_SHA="9655943313a94722b7774661c21049070f6bbb0a1516bf02f7c8d5d9201514cd"


def download(url,dest,max_bytes):
    with urllib.request.urlopen(url,timeout=90) as r,dest.open("xb") as target:
        for chunk in iter(lambda:r.read(1<<20),b""):
            if target.tell()+len(chunk)>max_bytes: raise ValueError("Unexpected artifact size")
            target.write(chunk)


def smoke(base):
    # A missing VC++ runtime or an incompatible CPU must not yield a fake
    # "ready" marker. Use a short-lived separate interpreter (no locked DLLs).
    return subprocess.run([sys.executable,"-I","-B","-c",
        "import pathlib,sys;sys.path.insert(0,sys.argv[1]);from semantic_embeddings import _Onnx;"
        "v=_Onnx(pathlib.Path(sys.argv[2])).encode(['Локальная проверка.']);assert v.shape==(1,384)",
        str(ROOT),str(base)],check=False).returncode==0


def publish_candidate(base, candidate):
    """Publish a verified candidate, retaining the old installation if any move fails.

    Backups live outside the disposable stage: even a failed rollback leaves
    the old files for manual recovery rather than deleting them on cleanup.
    Caller must close the running server first.
    """
    marker = "enabled-" + abi()
    names = (marker, "assets", abi())
    backup = Path(tempfile.mkdtemp(prefix="previous-", dir=base))
    moved_old, installed = [], []
    try:
        for name in names:
            if (base / name).exists():
                (base / name).replace(backup / name)
                moved_old.append(name)
        for name in ("assets", abi(), marker):
            (candidate / name).replace(base / name)
            installed.append(name)
    except BaseException:
        try:
            for name in reversed(installed):
                (base / name).replace(candidate / name)
            for name in reversed(moved_old):
                (backup / name).replace(base / name)
        except OSError:
            raise RuntimeError(f"Не удалось вернуть предыдущую модель автоматически. Её копия: {backup}")
        shutil.rmtree(backup, ignore_errors=True)
        raise
    shutil.rmtree(backup, ignore_errors=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install",action="store_true",help="explicitly download and enable the local CPU model")
    args=parser.parse_args()
    if not args.install:
        parser.print_help()
        return
    if (sys.implementation.name!="cpython" or sys.version_info[:2] not in ((3,13),(3,14))
            or platform.machine().lower() not in ("amd64","x86_64") or sys.platform not in ("win32","linux")
            or sys.maxsize<2**32):
        raise SystemExit("Требуется обычный CPython 3.13 или 3.14 x64 для Windows/Linux. Поиск по словам работает без установки.")
    if os.environ.get("TENMIYUKA_OFFLINE")=="1": raise SystemExit("Указан автономный режим: загрузка отменена.")
    base=home(ROOT);base.mkdir(parents=True,exist_ok=True)
    enabled=base/("enabled-"+abi())
    if enabled.is_file() and (base/abi()).is_dir() and all((base/"assets"/Path(n).name).is_file()
            and verify_asset(base/"assets"/Path(n).name,h) for n,h in ASSETS.items()) and smoke(base):
        print("Локальная модель уже установлена.")
        return
    with tempfile.TemporaryDirectory(prefix="setup-",dir=base) as work:
        stage=Path(work)
        pipfile=stage/PIP_URL.rsplit("/",1)[1]
        download(PIP_URL,pipfile,4<<20)
        with pipfile.open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=PIP_SHA: raise ValueError("pip verification failed")
        candidate=stage/"candidate"
        (candidate/"assets").mkdir(parents=True)
        lock=stage/"wheels.txt"
        lock.write_text("\n".join(k+" "+" ".join("--hash=sha256:"+h for h in values) for k,values in WHEELS.items()),"ascii")
        subprocess.run([sys.executable,"-I","-B","-c","import sys,runpy;sys.path.insert(0,sys.argv.pop(1));runpy.run_module('pip',run_name='__main__')",
                        str(pipfile),"--isolated","--disable-pip-version-check","--no-input","install","--no-cache-dir",
                        "--index-url","https://pypi.org/simple","--no-deps","--only-binary=:all:","--require-hashes",
                        "--target",str(candidate/abi()),"-r",str(lock)],check=True)
        for name,expected in ASSETS.items():
            dest=candidate/"assets"/Path(name).name
            installed=base/"assets"/dest.name
            if installed.is_file() and verify_asset(installed,expected):
                shutil.copyfile(installed,dest)
            else:
                url=f"https://huggingface.co/{MODEL}/resolve/{REVISION}/{name}?download=true"
                download(url,dest,expected[0])
            if not verify_asset(dest,expected): raise ValueError("Model verification failed")
        # Smoke-test the complete candidate before touching old files or marker.
        if not smoke(candidate):
            raise SystemExit("Новая модель не запустилась. Предыдущая установка не изменена; поиск по словам сохранён.")
        (candidate/enabled.name).write_text(REVISION+"\n",encoding="ascii")
        publish_candidate(base,candidate)
    print("Готово. Перезапустите Tenmiyuka.bat. Для отключения удалите файл "+enabled.name+" из .runtime/semantic.")


if __name__=="__main__":
    main()
