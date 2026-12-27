"""
build_executable.py
Empaqueta MUSICTCN Winamp Sync Edition como ejecutable independiente
para Windows (.exe), Linux o macOS usando PyInstaller.

Uso:
    pip install pyinstaller
    python build_executable.py
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def construir_comando_pyinstaller() -> list[str]:
    sep = ";" if os.name == "nt" else ":"
    cmd = [
        sys.executable,
        "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name", "MUSICTCN",
        "--add-data", f"datos/canciones_v7.json{sep}datos",
        "--add-data", f"datos/categorias.json{sep}datos",
    ]
    if os.path.exists(os.path.join(BASE_DIR, "assets", "musictcn.png")):
        cmd.extend(["--add-data", f"assets/musictcn.png{sep}assets"])
    icono_ico = os.path.join(BASE_DIR, "assets", "musictcn.ico")
    if os.name == "nt" and os.path.exists(icono_ico):
        cmd.extend(["--icon", icono_ico])
    cmd.append("musictcn_ui.py")
    return cmd


def main() -> int:
    if shutil.which("pyinstaller") is None:
        try:
            import PyInstaller  # noqa: F401
        except ImportError:
            print("[ERROR] PyInstaller no está instalado. Ejecutá: pip install pyinstaller")
            return 1

    cmd = construir_comando_pyinstaller()
    print("Ejecutando:", " ".join(cmd))
    res = subprocess.run(cmd, cwd=BASE_DIR)
    if res.returncode == 0:
        ext = ".exe" if os.name == "nt" else ""
        print(f"\n[OK] Ejecutable generado en: dist/MUSICTCN{ext}")
    return res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
