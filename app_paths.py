"""
app_paths.py
Resolución segura de rutas tanto ejecutando desde código fuente como
empaquetado con PyInstaller (Windows .exe / Linux / macOS).
"""
from __future__ import annotations

import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def esta_empaquetado() -> bool:
    """True cuando la app corre como ejecutable PyInstaller."""
    return bool(getattr(sys, "frozen", False))


def resource_path(*partes: str) -> str:
    """Ruta a recursos de solo lectura empaquetados (datos base, íconos)."""
    raiz = getattr(sys, "_MEIPASS", BASE_DIR)
    return os.path.join(raiz, *partes)


def user_data_dir() -> str:
    """
    Carpeta escribible para preferencias y datos del usuario:
    - En ejecutable PyInstaller: %APPDATA%\\MUSICTCN (Windows) o ~/.musictcn
    - En modo desarrollo (código fuente): ./datos dentro del repositorio
    """
    if esta_empaquetado():
        if os.name == "nt":
            base = os.environ.get("APPDATA") or os.path.expanduser("~")
            ruta = os.path.join(base, "MUSICTCN")
        else:
            ruta = os.path.join(os.path.expanduser("~"), ".musictcn")
        os.makedirs(ruta, exist_ok=True)
        return ruta
    return os.path.join(BASE_DIR, "datos")


def user_data_path(*partes: str) -> str:
    """Ruta a un archivo de estado editable del usuario."""
    return os.path.join(user_data_dir(), *partes)
