from __future__ import annotations

import argparse
import shutil
import site
import sys
import zipapp
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "build" / "zipapp"
TARGET = ROOT / "dist" / "serialtool"
PACKAGES = (
    "serialtool",
    "serial",
    "rich",
    "markdown_it",
    "mdurl",
    "pygments",
)


def find_package(name: str) -> Path:
    candidates = [ROOT / "src" / name]
    candidates.extend(Path(p) / name for p in site.getsitepackages())
    candidates.append(Path(sys.prefix) / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "site-packages" / name)

    for candidate in candidates:
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"cannot find package {name!r}; run .venv/bin/python -m pip install -e . first")


def copy_package(name: str) -> None:
    src = find_package(name)
    dst = APP / name
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", "tests"))


def build() -> Path:
    if APP.exists():
        shutil.rmtree(APP)
    if TARGET.exists():
        TARGET.unlink()
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    APP.mkdir(parents=True, exist_ok=True)

    for package in PACKAGES:
        copy_package(package)

    (APP / "__main__.py").write_text(
        "from serialtool.cli import main\n"
        "raise SystemExit(main())\n",
        encoding="utf-8",
    )

    zipapp.create_archive(APP, TARGET, interpreter="/usr/bin/env python3")
    TARGET.chmod(0o755)
    return TARGET


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a single-file executable zipapp.")
    parser.parse_args()
    target = build()
    print(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
