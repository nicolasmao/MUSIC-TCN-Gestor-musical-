"""
equalizer_plugin.py
Plugin real de ecualizador gráfico de 10 bandas estilo Winamp para MUSICTCN.

Implementa `audio_plugins.EqualizerPluginBase` con:
- 10 bandas clásicas Winamp (60 Hz a 16 kHz), rango -12.0 dB a +12.0 dB.
- Control de Preamp (-12.0 dB a +12.0 dB), interruptor ON/OFF y modo AUTO.
- 10 presets clásicos incorporados + guardado/eliminación de presets propios.
- Persistencia local en `datos/eq_presets.json`.
- Cálculo de curva de respuesta en frecuencia y generación de filtros DSP
  reales para `mpv` / `ffplay` (`equalizer=...`).
"""
from __future__ import annotations

import json
import math
import os
from typing import Dict, List, Optional, Tuple

from app_paths import user_data_path
from audio_plugins import BANDAS_EQ_ESTANDAR, EqualizerPluginBase

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_EQ_PATH = user_data_path("eq_presets.json")

MIN_DB = -12.0
MAX_DB = 12.0

FRECUENCIAS_HZ: Dict[str, int] = {
    "60 Hz": 60,
    "170 Hz": 170,
    "310 Hz": 310,
    "600 Hz": 600,
    "1 kHz": 1000,
    "3 kHz": 3000,
    "6 kHz": 6000,
    "12 kHz": 12000,
    "14 kHz": 14000,
    "16 kHz": 16000,
}

PRESETS_BASE: Dict[str, Dict[str, object]] = {
    "Flat": {
        "preamp": 0.0,
        "bands": [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
    },
    "Rock": {
        "preamp": -1.0,
        "bands": [4.5, 3.0, 1.5, -1.5, -2.0, 1.0, 3.5, 4.5, 5.0, 4.5],
    },
    "Pop": {
        "preamp": -0.5,
        "bands": [-1.5, 1.5, 3.5, 4.0, 2.5, 0.0, -1.0, -1.0, 1.0, 1.5],
    },
    "Bass Boost": {
        "preamp": -2.0,
        "bands": [6.5, 5.5, 4.0, 2.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
    },
    "Classical": {
        "preamp": 0.0,
        "bands": [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, -2.5, -2.5, -2.5, -3.5],
    },
    "Jazz": {
        "preamp": 0.0,
        "bands": [3.0, 2.0, 1.0, 2.0, -1.5, -1.5, 0.0, 1.5, 2.5, 3.0],
    },
    "Vocal": {
        "preamp": 0.0,
        "bands": [-2.5, -2.0, -0.5, 2.0, 4.0, 4.5, 3.0, 1.0, 0.0, -1.0],
    },
    "Electronic": {
        "preamp": -1.5,
        "bands": [5.0, 4.0, 1.5, 0.0, -1.5, 1.5, 3.0, 4.0, 4.5, 5.0],
    },
    "Hip-Hop": {
        "preamp": -1.5,
        "bands": [5.5, 4.5, 1.5, 2.0, -1.0, -1.0, 1.5, 0.0, 2.0, 3.0],
    },
    "Live": {
        "preamp": -0.5,
        "bands": [-2.0, 0.0, 2.0, 3.0, 3.0, 3.0, 2.0, 1.5, 1.5, 1.0],
    },
}

# Mapeo simple de género del catálogo -> preset sugerido cuando AUTO está activo
PRESET_POR_GENERO: Dict[str, str] = {
    "rock": "Rock",
    "pop": "Pop",
    "k-pop": "Pop",
    "rap": "Hip-Hop",
    "folk": "Vocal",
    "jazz": "Jazz",
    "classical": "Classical",
    "electronic": "Electronic",
}


def _clamp_db(valor: float) -> float:
    return round(max(MIN_DB, min(MAX_DB, float(valor))), 1)


class WinampEqualizerPlugin(EqualizerPluginBase):
    """Plugin completo de ecualizador gráfico de 10 bandas estilo Winamp."""

    plugin_id = "winamp_eq_10band"
    nombre = "Winamp 10-Band EQ"
    version = "1.0"

    def __init__(self, ruta_estado: str = DEFAULT_EQ_PATH):
        self.ruta_estado = ruta_estado
        self._bandas: List[str] = list(BANDAS_EQ_ESTANDAR)
        self._ganancias: Dict[str, float] = {b: 0.0 for b in self._bandas}
        self._preamp: float = 0.0
        self._activo: bool = False
        self._auto: bool = False
        self._preset_actual: str = "Flat"
        self._presets_usuario: Dict[str, Dict[str, object]] = {}
        self.cargar_estado()

    # --- Interfaz EqualizerPluginBase ---
    def bandas(self) -> List[str]:
        return list(self._bandas)

    def set_ganancia(self, banda: str, db: float):
        if banda not in self._ganancias:
            raise ValueError(f"Banda desconocida: {banda}")
        self._ganancias[banda] = _clamp_db(db)
        self._preset_actual = "Custom"

    def obtener_ganancias(self) -> Dict[str, float]:
        return dict(self._ganancias)

    def activo(self) -> bool:
        return self._activo

    def set_activo(self, habilitado: bool):
        self._activo = bool(habilitado)

    # --- Preamp y modo AUTO ---
    @property
    def preamp(self) -> float:
        return self._preamp

    def set_preamp(self, db: float):
        self._preamp = _clamp_db(db)

    @property
    def auto(self) -> bool:
        return self._auto

    def set_auto(self, habilitado: bool):
        self._auto = bool(habilitado)

    @property
    def preset_actual(self) -> str:
        return self._preset_actual

    def reset(self):
        self._preamp = 0.0
        for b in self._bandas:
            self._ganancias[b] = 0.0
        self._preset_actual = "Flat"

    # --- Presets (incorporados + personalizados) ---
    def listar_presets(self) -> List[str]:
        base = list(PRESETS_BASE.keys())
        custom = sorted(self._presets_usuario.keys())
        return base + custom

    def es_preset_usuario(self, nombre: str) -> bool:
        return nombre in self._presets_usuario

    def aplicar_preset(self, nombre: str) -> bool:
        data = PRESETS_BASE.get(nombre) or self._presets_usuario.get(nombre)
        if data is None:
            return False
        self._preamp = _clamp_db(float(data.get("preamp", 0.0)))  # type: ignore[arg-type]
        valores = data.get("bands", [])
        for i, banda in enumerate(self._bandas):
            val = float(valores[i]) if isinstance(valores, list) and i < len(valores) else 0.0
            self._ganancias[banda] = _clamp_db(val)
        self._preset_actual = nombre
        return True

    def guardar_preset_usuario(self, nombre: str) -> str:
        limpio = nombre.strip()
        if not limpio:
            raise ValueError("El nombre del preset no puede estar vacío.")
        if limpio in PRESETS_BASE:
            raise ValueError(f"'{limpio}' es un preset base protegido.")
        self._presets_usuario[limpio] = {
            "preamp": self._preamp,
            "bands": [self._ganancias[b] for b in self._bandas],
        }
        self._preset_actual = limpio
        self.guardar_estado()
        return limpio

    def eliminar_preset_usuario(self, nombre: str) -> bool:
        if nombre in self._presets_usuario:
            del self._presets_usuario[nombre]
            if self._preset_actual == nombre:
                self._preset_actual = "Custom"
            self.guardar_estado()
            return True
        return False

    def sugerir_preset_para_genero(self, genero: str) -> Optional[str]:
        clave = (genero or "").strip().lower()
        return PRESET_POR_GENERO.get(clave)

    def aplicar_auto_por_genero(self, genero: str) -> Optional[str]:
        if not self._auto:
            return None
        sugerido = self.sugerir_preset_para_genero(genero)
        if sugerido and self.aplicar_preset(sugerido):
            return sugerido
        return None

    # --- Curva visual y factores de espectro ---
    def curva_respuesta_db(self, puntos: int = 40) -> List[float]:
        """
        Interpolación suave (Catmull/coseno) de la respuesta en dB a lo largo
        del eje logarítmico de frecuencias para dibujar la curva EQ en Canvas.
        """
        vals = [self._ganancias[b] for b in self._bandas]
        if puntos <= 1:
            return [round(vals[0] + self._preamp, 2)]
        n = len(vals)
        curva: List[float] = []
        for i in range(puntos):
            pos = (i / (puntos - 1)) * (n - 1)
            lo = int(math.floor(pos))
            hi = min(n - 1, lo + 1)
            frac = pos - lo
            # interpolación coseno suave
            mu = (1.0 - math.cos(frac * math.pi)) * 0.5
            g = vals[lo] * (1.0 - mu) + vals[hi] * mu
            curva.append(round(max(MIN_DB, min(MAX_DB, g + (self._preamp * 0.5 if self._activo else 0.0))), 2))
        return curva

    def factor_escala_banda(self, indice_barra: int, total_barras: int) -> float:
        """
        Multiplicador visual para el analizador de espectro según el EQ activo.
        Si el ecualizador está apagado (BYPASS), devuelve 1.0.
        """
        if not self._activo or total_barras <= 1:
            return 1.0
        pos = (indice_barra / (total_barras - 1)) * (len(self._bandas) - 1)
        lo = int(math.floor(pos))
        hi = min(len(self._bandas) - 1, lo + 1)
        frac = pos - lo
        db = (
            self._ganancias[self._bandas[lo]] * (1.0 - frac)
            + self._ganancias[self._bandas[hi]] * frac
            + self._preamp * 0.4
        )
        # Mapear [-12, +12] dB a un factor visual suave [0.45, 1.55]
        return max(0.45, min(1.55, 10.0 ** (db / 28.0)))

    # --- Generador DSP real para mpv / ffplay ---
    def construir_filtro_ffmpeg(self) -> str:
        """
        Genera la cadena de filtros `-af` compatible con `ffplay` y `mpv`
        usando filtros paramétricos peaking por banda + preamp global.
        Devuelve "" si el ecualizador está apagado o totalmente plano.
        """
        if not self._activo:
            return ""
        filtros: List[str] = []
        if abs(self._preamp) >= 0.1:
            filtros.append(f"volume={self._preamp:.1f}dB")
        for banda in self._bandas:
            g = self._ganancias[banda]
            if abs(g) >= 0.1:
                freq = FRECUENCIAS_HZ[banda]
                filtros.append(
                    f"equalizer=f={freq}:width_type=o:width=1.0:g={g:.1f}"
                )
        return ",".join(filtros)

    def construir_resumen(self) -> Tuple[str, str]:
        """Devuelve (estado_corto, detalle_preset) para mostrar en la cabecera UI."""
        estado = "ON" if self._activo else "BYPASS"
        auto_tag = " • AUTO" if self._auto else ""
        return f"EQ {estado}{auto_tag}", f"{self._preset_actual} ({self._preamp:+.1f} dB)"

    # --- Persistencia JSON ---
    def cargar_estado(self):
        if not os.path.exists(self.ruta_estado):
            return
        try:
            with open(self.ruta_estado, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if not isinstance(raw, dict):
                return
            self._activo = bool(raw.get("activo", False))
            self._auto = bool(raw.get("auto", False))
            self._preamp = _clamp_db(float(raw.get("preamp", 0.0)))
            self._preset_actual = str(raw.get("preset_actual", "Flat"))
            gains = raw.get("ganancias", {})
            if isinstance(gains, dict):
                for b in self._bandas:
                    if b in gains:
                        self._ganancias[b] = _clamp_db(float(gains[b]))
            custom = raw.get("presets_usuario", {})
            if isinstance(custom, dict):
                self._presets_usuario = {
                    str(k): v for k, v in custom.items() if isinstance(v, dict)
                }
        except Exception:
            pass

    def guardar_estado(self):
        os.makedirs(os.path.dirname(self.ruta_estado) or ".", exist_ok=True)
        payload = {
            "activo": self._activo,
            "auto": self._auto,
            "preamp": self._preamp,
            "preset_actual": self._preset_actual,
            "ganancias": self._ganancias,
            "presets_usuario": self._presets_usuario,
        }
        tmp = self.ruta_estado + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.ruta_estado)
