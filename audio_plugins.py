"""
audio_plugins.py
Control de volumen, despacho liviano de reproducción y arquitectura de plugins
preparada para conectar el futuro plugin de ecualizador en MUSICTCN.
"""
from __future__ import annotations

import math
import shutil
import subprocess
import webbrowser
from abc import ABC, abstractmethod
from typing import Callable, Dict, List, Optional


class VolumeController:
    """Gestiona el nivel de volumen (0-100), mute y conversión a decibeles."""

    def __init__(self, nivel_inicial: int = 75, silenciado: bool = False):
        self._nivel = max(0, min(100, int(nivel_inicial)))
        self._ultimo_no_cero = self._nivel if self._nivel > 0 else 75
        self._silenciado = bool(silenciado)
        self._listeners: List[Callable[[int, bool], None]] = []

    @property
    def nivel(self) -> int:
        return self._nivel

    @property
    def silenciado(self) -> bool:
        return self._silenciado

    @property
    def nivel_efectivo(self) -> int:
        return 0 if self._silenciado else self._nivel

    def set_nivel(self, valor: int):
        valor_clamped = max(0, min(100, int(valor)))
        self._nivel = valor_clamped
        if valor_clamped > 0:
            self._ultimo_no_cero = valor_clamped
            self._silenciado = False
        self._notificar()

    def toggle_mute(self) -> bool:
        if self._silenciado:
            self._silenciado = False
            if self._nivel == 0:
                self._nivel = self._ultimo_no_cero
        else:
            if self._nivel > 0:
                self._ultimo_no_cero = self._nivel
            self._silenciado = True
        self._notificar()
        return self._silenciado

    def db_texto(self) -> str:
        eff = self.nivel_efectivo
        if eff == 0:
            return "-∞ dB"
        db = 20.0 * math.log10(eff / 100.0)
        return f"{db:+.1f} dB" if db != 0 else "0.0 dB"

    def agregar_listener(self, cb: Callable[[int, bool], None]):
        self._listeners.append(cb)

    def _notificar(self):
        for cb in list(self._listeners):
            cb(self._nivel, self._silenciado)


# ======================================================================
# CONTRATO DE PLUGINS (preparado para el futuro plugin de Ecualizador)
# ======================================================================
BANDAS_EQ_ESTANDAR = (
    "60 Hz", "170 Hz", "310 Hz", "600 Hz", "1 kHz",
    "3 kHz", "6 kHz", "12 kHz", "14 kHz", "16 kHz",
)


class EqualizerPluginBase(ABC):
    """Interfaz base para futuros plugins de ecualizador DSP."""

    plugin_id: str = "base_eq"
    nombre: str = "Ecualizador Base"
    version: str = "0.1"

    @abstractmethod
    def bandas(self) -> List[str]:
        """Lista de etiquetas de bandas de frecuencia."""

    @abstractmethod
    def set_ganancia(self, banda: str, db: float):
        """Ajusta la ganancia en dB (-12.0 a +12.0) para una banda."""

    @abstractmethod
    def obtener_ganancias(self) -> Dict[str, float]:
        """Devuelve el mapa {banda: db}."""

    @abstractmethod
    def activo(self) -> bool:
        """Indica si el procesamiento EQ está encendido."""

    @abstractmethod
    def set_activo(self, habilitado: bool):
        """Activa o desactiva el ecualizador."""


class BypassEqualizerSlot(EqualizerPluginBase):
    """
    Slot de reserva (bypass) que mantiene la interfaz lista hasta que se
    conecte el plugin real de ecualizador en una versión posterior.
    """

    plugin_id = "bypass_slot"
    nombre = "EQ Slot (Próximamente)"
    version = "1.0-stub"

    def __init__(self):
        self._bandas = list(BANDAS_EQ_ESTANDAR)
        self._ganancias = {b: 0.0 for b in self._bandas}
        self._activo = False

    def bandas(self) -> List[str]:
        return list(self._bandas)

    def set_ganancia(self, banda: str, db: float):
        if banda in self._ganancias:
            self._ganancias[banda] = max(-12.0, min(12.0, float(db)))

    def obtener_ganancias(self) -> Dict[str, float]:
        return dict(self._ganancias)

    def activo(self) -> bool:
        return self._activo

    def set_activo(self, habilitado: bool):
        self._activo = bool(habilitado)


class PluginRegistry:
    """Registro liviano de plugins de audio/ecualización."""

    def __init__(self):
        self._plugins: Dict[str, EqualizerPluginBase] = {}
        self._activo_id: Optional[str] = None
        # Registrar slot por defecto
        self.registrar(BypassEqualizerSlot(), activar=True)

    def registrar(self, plugin: EqualizerPluginBase, activar: bool = False):
        self._plugins[plugin.plugin_id] = plugin
        if activar or self._activo_id is None:
            self._activo_id = plugin.plugin_id

    def listar(self) -> List[EqualizerPluginBase]:
        return list(self._plugins.values())

    def obtener_activo(self) -> EqualizerPluginBase:
        assert self._activo_id is not None
        return self._plugins[self._activo_id]

    def seleccionar(self, plugin_id: str) -> EqualizerPluginBase:
        if plugin_id not in self._plugins:
            raise KeyError(f"Plugin no registrado: {plugin_id}")
        self._activo_id = plugin_id
        return self._plugins[plugin_id]


# ======================================================================
# DETECCIÓN DE REPRODUCTOR LOCAL LIVIANO (OPCIONAL)
# ======================================================================
class LocalAudioBackend:
    """
    Si el usuario tiene `mpv`, `ffplay` o `mpg123` en el sistema, permite
    reproducir archivos locales reales sin cargar librerías pesadas.
    """

    def __init__(self):
        self._proc: Optional[subprocess.Popen] = None
        self.herramienta = self._detectar()

    @staticmethod
    def _detectar() -> Optional[str]:
        for cmd in ("mpv", "ffplay", "mpg123"):
            if shutil.which(cmd):
                return cmd
        return None

    def reproducir_archivo(self, ruta: str, volumen: int = 75, af_filter: str = "") -> bool:
        self.detener()
        if not self.herramienta:
            return False
        if self.herramienta == "mpv":
            cmd = ["mpv", "--no-video", f"--volume={volumen}"]
            if af_filter:
                cmd.append(f"--af=lavfi=[{af_filter}]")
            cmd.append(ruta)
        elif self.herramienta == "ffplay":
            cmd = ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "-volume", str(volumen)]
            if af_filter:
                cmd.extend(["-af", af_filter])
            cmd.append(ruta)
        else:
            cmd = ["mpg123", "-q", ruta]
        try:
            self._proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except Exception:
            self._proc = None
            return False

    def detener(self):
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=1.5)
            except Exception:
                self._proc.kill()
        self._proc = None


def abrir_url_streaming(url: str) -> bool:
    """Abre el reproductor web de Spotify o YouTube Music en el navegador."""
    if not url:
        return False
    try:
        return webbrowser.open(url, new=2)
    except Exception:
        return False
