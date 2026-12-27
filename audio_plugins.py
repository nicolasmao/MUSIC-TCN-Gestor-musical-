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
# DETECCIÓN Y CONTROL DE REPRODUCTOR LOCAL LIVIANO (OPCIONAL)
# ======================================================================
AUDIO_EXTENSIONS = (".mp3", ".flac", ".wav", ".ogg", ".m4a", ".aac", ".opus", ".wma")


def parsear_metadata_archivo(ruta: str) -> tuple[str, str]:
    """
    Extrae (titulo, artista) a partir del nombre del archivo.
    Ej: '01 - Soda Stereo - De Música Ligera.mp3' -> ('De Música Ligera', 'Soda Stereo')
        'Daft Punk - One More Time.flac'          -> ('One More Time', 'Daft Punk')
    """
    import os
    import re

    nombre = os.path.splitext(os.path.basename(ruta))[0].strip()
    nombre = re.sub(r"^\d+[\s._-]+", "", nombre).strip()
    if " - " in nombre:
        artista, titulo = nombre.split(" - ", 1)
        return (titulo.strip() or nombre, artista.strip() or "Desconocido")
    return (nombre or "Sin título", "Archivo Local")


def obtener_duracion_archivo(ruta: str, default: int = 210) -> int:
    """Consulta la duración en segundos usando `ffprobe` si está disponible."""
    if not shutil.which("ffprobe"):
        return default
    try:
        out = subprocess.check_output(
            [
                "ffprobe",
                "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                ruta,
            ],
            stderr=subprocess.DEVNULL,
            timeout=3,
        ).decode("utf-8", errors="ignore").strip()
        dur = int(round(float(out)))
        return max(1, dur)
    except Exception:
        return default


def escanear_carpeta_audio(carpeta: str) -> List[str]:
    """Devuelve todas las rutas de archivos de audio soportados dentro de una carpeta."""
    import os

    encontrados: List[str] = []
    if not os.path.isdir(carpeta):
        return encontrados
    for raiz, _dirs, archivos in os.walk(carpeta):
        for nombre in sorted(archivos):
            if os.path.splitext(nombre)[1].lower() in AUDIO_EXTENSIONS:
                encontrados.append(os.path.join(raiz, nombre))
    return encontrados


class LocalAudioBackend:
    """
    Motor de audio real liviano usando `mpv`, `ffplay` o `mpg123` si están
    instalados en el sistema. Con `mpv` (Linux/macOS) soporta control en vivo
    de volumen, pausa, seek y filtro EQ mediante IPC JSON sin reiniciar el audio.
    """

    def __init__(self):
        self._proc: Optional[subprocess.Popen] = None
        self.herramienta = self._detectar()
        self._ipc_path: Optional[str] = None
        self._ruta_actual: Optional[str] = None
        self._pausado: bool = False

    @staticmethod
    def _detectar() -> Optional[str]:
        for cmd in ("mpv", "ffplay", "mpg123"):
            if shutil.which(cmd):
                return cmd
        return None

    def disponible(self) -> bool:
        return self.herramienta is not None

    def estado_motor(self) -> str:
        if self.herramienta == "mpv":
            return "mpv (audio real + volumen y EQ en vivo)"
        if self.herramienta == "ffplay":
            return "ffplay (audio real + EQ DSP)"
        if self.herramienta == "mpg123":
            return "mpg123 (audio real MP3)"
        return "Sin motor local (instalá mpv o ffmpeg para audio real)"

    def construir_comando(
        self,
        ruta: str,
        volumen: int = 75,
        af_filter: str = "",
        start_sec: float = 0.0,
        ipc_path: Optional[str] = None,
    ) -> List[str]:
        vol = max(0, min(100, int(volumen)))
        if self.herramienta == "mpv":
            cmd = ["mpv", "--no-video", "--really-quiet", f"--volume={vol}"]
            if start_sec > 0.5:
                cmd.append(f"--start={start_sec:.1f}")
            if af_filter:
                cmd.append(f"--af=lavfi=[{af_filter}]")
            if ipc_path:
                cmd.append(f"--input-ipc-server={ipc_path}")
            cmd.append(ruta)
            return cmd
        if self.herramienta == "ffplay":
            cmd = ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "-volume", str(vol)]
            if start_sec > 0.5:
                cmd.extend(["-ss", f"{start_sec:.1f}"])
            if af_filter:
                cmd.extend(["-af", af_filter])
            cmd.append(ruta)
            return cmd
        return ["mpg123", "-q", ruta]

    def _enviar_ipc(self, comando: List[object]) -> bool:
        if self.herramienta != "mpv" or not self._ipc_path:
            return False
        import json
        import os
        import socket

        if not hasattr(socket, "AF_UNIX") or not os.path.exists(self._ipc_path):
            return False
        try:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.settimeout(0.35)
            sock.connect(self._ipc_path)
            payload = (json.dumps({"command": comando}) + "\n").encode("utf-8")
            sock.sendall(payload)
            sock.close()
            return True
        except Exception:
            return False

    def reproducir_archivo(
        self,
        ruta: str,
        volumen: int = 75,
        af_filter: str = "",
        start_sec: float = 0.0,
    ) -> bool:
        import os
        import tempfile

        self.detener()
        if not self.herramienta or not os.path.exists(ruta):
            return False
        ipc_path = None
        if self.herramienta == "mpv" and os.name != "nt":
            ipc_path = os.path.join(tempfile.gettempdir(), f"musictcn_mpv_{os.getpid()}.sock")
            if os.path.exists(ipc_path):
                try:
                    os.remove(ipc_path)
                except OSError:
                    pass
        cmd = self.construir_comando(
            ruta, volumen=volumen, af_filter=af_filter, start_sec=start_sec, ipc_path=ipc_path
        )
        try:
            kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
            if os.name == "nt":
                # Evitar ventana de consola negra en Windows
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self._proc = subprocess.Popen(cmd, **kwargs)
            self._ipc_path = ipc_path
            self._ruta_actual = ruta
            self._pausado = False
            return True
        except Exception:
            self._proc = None
            self._ipc_path = None
            return False

    def set_pausa(self, pausado: bool) -> bool:
        self._pausado = bool(pausado)
        return self._enviar_ipc(["set_property", "pause", self._pausado])

    def set_volumen(self, volumen: int) -> bool:
        vol = max(0, min(100, int(volumen)))
        return self._enviar_ipc(["set_property", "volume", vol])

    def set_filtro_eq(self, af_filter: str) -> bool:
        val = f"lavfi=[{af_filter}]" if af_filter else ""
        return self._enviar_ipc(["set_property", "af", val])

    def seek(self, segundos: float) -> bool:
        return self._enviar_ipc(["set_property", "time-pos", max(0.0, float(segundos))])

    def esta_reproduciendo(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def detener(self):
        import os

        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=1.5)
            except Exception:
                self._proc.kill()
        self._proc = None
        if self._ipc_path and os.path.exists(self._ipc_path):
            try:
                os.remove(self._ipc_path)
            except OSError:
                pass
        self._ipc_path = None
        self._ruta_actual = None
        self._pausado = False


def abrir_url_streaming(url: str) -> bool:
    """Abre el reproductor web de Spotify o YouTube Music en el navegador."""
    if not url:
        return False
    try:
        return webbrowser.open(url, new=2)
    except Exception:
        return False
