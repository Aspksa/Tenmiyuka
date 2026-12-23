"""Tenmiyuka entry point. The AI application will be added in later stages."""
from __future__ import annotations

import argparse
import hashlib
import sqlite3
import ssl
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Tenmiyuka runtime")
    parser.add_argument("--check", action="store_true", help="Run startup self-check")
    args = parser.parse_args()
    if sys.version_info < (3, 13):
        print("Python 3.13 or newer required.", file=sys.stderr)
        return 1
    root = Path(__file__).resolve().parent
    with sqlite3.connect(":memory:") as connection:
        assert connection.execute("SELECT 1").fetchone() == (1,)
    assert hashlib.sha256(b"Tenmiyuka").digest_size == 32
    print(f"Tenmiyuka | Python {sys.version.split()[0]}")
    print(f"Project: {root}")
    print(f"SQLite: {sqlite3.sqlite_version} | TLS: {ssl.OPENSSL_VERSION}")
    print("Runtime check: OK")
    if not args.check:
        print("Starter ready. AI modules are not implemented yet.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
