"""
streaming_sync.py
Motor unificado de sincronización y cambio entre Spotify y YouTube Music
para MUSICTCN, sin dependencias obligatorias de terceros (usa stdlib `urllib`).

Si el usuario instala librerías opcionales (`spotipy`, `ytmusicapi`) o configura
credenciales locales (`SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET`,
`YTMUSIC_API_KEY` o desde `datos/config_local.json`), el módulo usa las APIs
reales automáticamente. Si no hay credenciales, igualmente permite:
  - Elegir la plataforma preferida (Spotify / YouTube Music / Local / Ambos).
  - Abrir canciones directamente en el reproductor web de Spotify o YT Music
    sin descargar ni instalar ninguna app adicional.
  - Sincronizar metadatos y listas de reproducción importadas (JSON / CSV / M3U8)
    entre Spotify y YouTube Music con coincidencia difusa por título + artista.
  - Persistir vínculos en `datos/sync_links.json` sin alterar `modelos.py` ni
    romper versiones anteriores del catálogo (v1..v7).
"""
from __future__ import annotations

import base64
import csv
import datetime as dt
import difflib
import importlib.util
import json
import os
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, asdict, field
from typing import Dict, List, Optional, Tuple

from app_paths import user_data_path
from modelos import Cancion

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_SYNC_LINKS_PATH = user_data_path("sync_links.json")
DEFAULT_CONFIG_PATH = user_data_path("config_local.json")

PLATAFORMAS_VALIDAS = ("ambos", "spotify", "youtube_music", "local")
ETIQUETAS_PLATAFORMA = {
    "ambos": "Sincronizado (Spotify + YT)",
    "spotify": "Spotify Web",
    "youtube_music": "YouTube Music Web",
    "local": "Catálogo Local",
}


def normalizar_texto(texto: str) -> str:
    """Normaliza acentos, puntuación y mayúsculas para emparejar canciones."""
    s = unicodedata.normalize("NFKD", texto or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    # quitar sufijos típicos de streaming (remaster, official audio, feat., etc.)
    s = re.sub(r"\((remaster.*|official.*|audio|video|lyric.*|feat\.?[^)]*)\)", " ", s)
    s = re.sub(r"\[(remaster.*|official.*|audio|video|lyric.*|feat\.?[^\]]*)\]", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def similitud_cancion(
    titulo_a: str, artista_a: str, titulo_b: str, artista_b: str
) -> float:
    """Calcula un puntaje de coincidencia [0.0, 1.0] entre dos canciones."""
    ta, aa = normalizar_texto(titulo_a), normalizar_texto(artista_a)
    tb, ab = normalizar_texto(titulo_b), normalizar_texto(artista_b)
    if not ta or not tb:
        return 0.0
    score_titulo = difflib.SequenceMatcher(None, ta, tb).ratio()
    if aa and ab:
        score_artista = difflib.SequenceMatcher(None, aa, ab).ratio()
        return round(0.65 * score_titulo + 0.35 * score_artista, 4)
    return round(score_titulo, 4)


@dataclass
class TrackLink:
    """Vínculo multiplataforma asociado a una canción del catálogo local."""

    cancion_id: int
    titulo: str
    artista: str
    spotify_id: Optional[str] = None
    spotify_url: Optional[str] = None
    ytmusic_id: Optional[str] = None
    ytmusic_url: Optional[str] = None
    duracion_seg: int = 210
    origen: str = "local"  # local | spotify | youtube_music | ambos
    ultimo_sync: Optional[str] = None
    local_path: Optional[str] = None

    def tiene_spotify(self) -> bool:
        return bool(self.spotify_id or self.spotify_url)

    def tiene_ytmusic(self) -> bool:
        return bool(self.ytmusic_id or self.ytmusic_url)

    def tiene_archivo_local(self) -> bool:
        return bool(self.local_path and os.path.exists(self.local_path))

    def actualizar_origen(self):
        sp = self.tiene_spotify()
        yt = self.tiene_ytmusic()
        if sp and yt:
            self.origen = "ambos"
        elif sp:
            self.origen = "spotify"
        elif yt:
            self.origen = "youtube_music"
        else:
            self.origen = "local"

    def etiqueta_corta(self) -> str:
        sp = self.tiene_spotify()
        yt = self.tiene_ytmusic()
        if self.local_path and not (sp or yt):
            return "[AUD]"
        if sp and yt:
            return "[S+Y]"
        if sp:
            return "[S]"
        if yt:
            return "[Y]"
        return "[L]"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "TrackLink":
        return cls(
            cancion_id=int(data["cancion_id"]),
            titulo=str(data.get("titulo", "")),
            artista=str(data.get("artista", "")),
            spotify_id=data.get("spotify_id"),
            spotify_url=data.get("spotify_url"),
            ytmusic_id=data.get("ytmusic_id"),
            ytmusic_url=data.get("ytmusic_url"),
            duracion_seg=int(data.get("duracion_seg", 210)),
            origen=str(data.get("origen", "local")),
            ultimo_sync=data.get("ultimo_sync"),
            local_path=data.get("local_path"),
        )


@dataclass
class ExternalTrack:
    """Canción proveniente de Spotify, YouTube Music o un archivo importado."""

    titulo: str
    artista: str
    plataforma: str  # spotify | youtube_music
    track_id: Optional[str] = None
    url: Optional[str] = None
    genero: str = "pop"
    anio: int = 2024
    popularidad: int = 75
    duracion_seg: int = 210


@dataclass
class SyncReport:
    """Resumen detallado de una operación de sincronización."""

    direccion: str
    timestamp: str
    vinculadas: List[str] = field(default_factory=list)
    agregadas: List[str] = field(default_factory=list)
    ya_sincronizadas: List[str] = field(default_factory=list)
    pendientes: List[str] = field(default_factory=list)
    notas: List[str] = field(default_factory=list)

    def resumen_texto(self) -> str:
        lineas = [
            f"=== Reporte de Sync ({self.direccion}) ===",
            f"Fecha: {self.timestamp}",
            f"Vinculadas entre plataformas: {len(self.vinculadas)}",
            f"Nuevas agregadas al catálogo: {len(self.agregadas)}",
            f"Ya sincronizadas: {len(self.ya_sincronizadas)}",
            f"Pendientes de coincidencia: {len(self.pendientes)}",
        ]
        if self.vinculadas:
            lineas.append("\n• Vinculadas:")
            for item in self.vinculadas[:12]:
                lineas.append(f"  - {item}")
        if self.agregadas:
            lineas.append("\n• Agregadas al catálogo:")
            for item in self.agregadas[:12]:
                lineas.append(f"  - {item}")
        if self.pendientes:
            lineas.append("\n• Pendientes (revisar manualmente):")
            for item in self.pendientes[:10]:
                lineas.append(f"  - {item}")
        if self.notas:
            lineas.append("\n• Notas:")
            for nota in self.notas:
                lineas.append(f"  * {nota}")
        return "\n".join(lineas)


@dataclass
class UserConfig:
    """Preferencias locales del usuario (skin, volumen, plataforma, credenciales)."""

    skin_id: str = "classic"
    plataforma_preferida: str = "ambos"
    volumen: int = 75
    silenciado: bool = False
    spotify_client_id: str = ""
    spotify_client_secret: str = ""
    ytmusic_api_key: str = ""

    def efectivo_spotify_id(self) -> str:
        return os.environ.get("SPOTIFY_CLIENT_ID") or self.spotify_client_id

    def efectivo_spotify_secret(self) -> str:
        return os.environ.get("SPOTIFY_CLIENT_SECRET") or self.spotify_client_secret

    def efectivo_ytmusic_key(self) -> str:
        return os.environ.get("YTMUSIC_API_KEY") or self.ytmusic_api_key

    def spotify_configurado(self) -> bool:
        return bool(self.efectivo_spotify_id() and self.efectivo_spotify_secret())

    def ytmusic_configurado(self) -> bool:
        return bool(self.efectivo_ytmusic_key()) or importlib.util.find_spec("ytmusicapi") is not None


class SyncStore:
    """Persistencia JSON atómica de vínculos y preferencias locales."""

    def __init__(
        self,
        links_path: str = DEFAULT_SYNC_LINKS_PATH,
        config_path: str = DEFAULT_CONFIG_PATH,
    ):
        self.links_path = links_path
        self.config_path = config_path
        self.links: Dict[int, TrackLink] = {}
        self.config = UserConfig()
        self.cargar_links()
        self.cargar_config()

    def cargar_links(self):
        if not os.path.exists(self.links_path):
            self.links = {}
            return
        with open(self.links_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        self.links = {}
        if isinstance(raw, list):
            for item in raw:
                link = TrackLink.from_dict(item)
                self.links[link.cancion_id] = link

    def guardar_links(self):
        os.makedirs(os.path.dirname(self.links_path) or ".", exist_ok=True)
        payload = [self.links[k].to_dict() for k in sorted(self.links)]
        tmp = self.links_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.links_path)

    def obtener_link(self, cancion: Cancion) -> TrackLink:
        link = self.links.get(cancion.id)
        if link is None:
            link = TrackLink(
                cancion_id=cancion.id,
                titulo=cancion.titulo,
                artista=cancion.artista,
            )
            self.links[cancion.id] = link
        return link

    def cargar_config(self):
        if not os.path.exists(self.config_path):
            self.config = UserConfig()
            return
        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                self.config = UserConfig(
                    skin_id=str(data.get("skin_id", "classic")),
                    plataforma_preferida=str(data.get("plataforma_preferida", "ambos")),
                    volumen=max(0, min(100, int(data.get("volumen", 75)))),
                    silenciado=bool(data.get("silenciado", False)),
                    spotify_client_id=str(data.get("spotify_client_id", "")),
                    spotify_client_secret=str(data.get("spotify_client_secret", "")),
                    ytmusic_api_key=str(data.get("ytmusic_api_key", "")),
                )
        except Exception:
            self.config = UserConfig()

    def guardar_config(self):
        os.makedirs(os.path.dirname(self.config_path) or ".", exist_ok=True)
        tmp = self.config_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(asdict(self.config), f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.config_path)


class SpotifyProvider:
    """Adaptador liviano de Spotify Web API (stdlib urllib + fallback web)."""

    TOKEN_URL = "https://accounts.spotify.com/api/token"
    API_BASE = "https://api.spotify.com/v1"

    def __init__(self, config: UserConfig):
        self.config = config
        self._access_token: Optional[str] = None

    @staticmethod
    def url_busqueda(titulo: str, artista: str = "") -> str:
        query = f"{titulo} {artista}".strip()
        return f"https://open.spotify.com/search/{urllib.parse.quote(query)}"

    @staticmethod
    def url_track(track_id: str) -> str:
        return f"https://open.spotify.com/track/{urllib.parse.quote(track_id)}"

    def disponible_api(self) -> bool:
        return self.config.spotify_configurado()

    def _obtener_token(self) -> str:
        cid = self.config.efectivo_spotify_id()
        secret = self.config.efectivo_spotify_secret()
        if not cid or not secret:
            raise RuntimeError("Faltan SPOTIFY_CLIENT_ID y SPOTIFY_CLIENT_SECRET.")
        auth = base64.b64encode(f"{cid}:{secret}".encode("utf-8")).decode("ascii")
        body = urllib.parse.urlencode({"grant_type": "client_credentials"}).encode("utf-8")
        req = urllib.request.Request(
            self.TOKEN_URL,
            data=body,
            headers={
                "Authorization": f"Basic {auth}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        self._access_token = data["access_token"]
        return self._access_token

    def buscar_cancion(self, titulo: str, artista: str = "", limit: int = 3) -> List[ExternalTrack]:
        if not self.disponible_api():
            return []
        token = self._access_token or self._obtener_token()
        q = urllib.parse.quote(f"track:{titulo} artist:{artista}".strip() if artista else titulo)
        url = f"{self.API_BASE}/search?q={q}&type=track&limit={limit}"
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                self._access_token = None
                token = self._obtener_token()
                req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
                with urllib.request.urlopen(req, timeout=10) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
            else:
                raise
        resultados: List[ExternalTrack] = []
        for item in data.get("tracks", {}).get("items", []):
            artistas = ", ".join(a.get("name", "") for a in item.get("artists", []))
            fecha = item.get("album", {}).get("release_date", "2024")
            anio = int(fecha[:4]) if fecha[:4].isdigit() else 2024
            tid = item.get("id")
            resultados.append(
                ExternalTrack(
                    titulo=item.get("name", titulo),
                    artista=artistas or artista,
                    plataforma="spotify",
                    track_id=tid,
                    url=item.get("external_urls", {}).get("spotify") or (self.url_track(tid) if tid else None),
                    anio=anio,
                    popularidad=int(item.get("popularity", 75)),
                    duracion_seg=max(1, int(item.get("duration_ms", 210000) / 1000)),
                )
            )
        return resultados


class YouTubeMusicProvider:
    """Adaptador liviano de YouTube Music (ytmusicapi opcional, Data API v3 o fallback web)."""

    YT_SEARCH_API = "https://www.googleapis.com/youtube/v3/search"

    def __init__(self, config: UserConfig):
        self.config = config
        self._ytm = None

    @staticmethod
    def url_busqueda(titulo: str, artista: str = "") -> str:
        query = f"{titulo} {artista}".strip()
        return f"https://music.youtube.com/search?q={urllib.parse.quote_plus(query)}"

    @staticmethod
    def url_track(video_id: str) -> str:
        return f"https://music.youtube.com/watch?v={urllib.parse.quote(video_id)}"

    def disponible_api(self) -> bool:
        return self.config.ytmusic_configurado()

    def _cargar_ytmusicapi(self):
        if self._ytm is not None:
            return self._ytm
        if importlib.util.find_spec("ytmusicapi") is None:
            return None
        from ytmusicapi import YTMusic  # type: ignore

        self._ytm = YTMusic()
        return self._ytm

    def buscar_cancion(self, titulo: str, artista: str = "", limit: int = 3) -> List[ExternalTrack]:
        query = f"{titulo} {artista}".strip()
        # 1) Si ytmusicapi está instalado, usarlo directamente (sin API key)
        ytm = self._cargar_ytmusicapi()
        if ytm is not None:
            hits = ytm.search(query, filter="songs", limit=limit)
            resultados: List[ExternalTrack] = []
            for h in hits:
                vid = h.get("videoId")
                if not vid:
                    continue
                artistas = ", ".join(a.get("name", "") for a in h.get("artists", []))
                dur = int(h.get("duration_seconds") or 210)
                resultados.append(
                    ExternalTrack(
                        titulo=h.get("title", titulo),
                        artista=artistas or artista,
                        plataforma="youtube_music",
                        track_id=vid,
                        url=self.url_track(vid),
                        duracion_seg=dur,
                    )
                )
            return resultados

        # 2) Fallback: YouTube Data API v3 con clave configurada
        api_key = self.config.efectivo_ytmusic_key()
        if not api_key:
            return []
        params = urllib.parse.urlencode(
            {
                "part": "snippet",
                "q": query,
                "type": "video",
                "videoCategoryId": "10",  # Música
                "maxResults": limit,
                "key": api_key,
            }
        )
        url = f"{self.YT_SEARCH_API}?{params}"
        with urllib.request.urlopen(url, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        resultados = []
        for item in data.get("items", []):
            vid = item.get("id", {}).get("videoId")
            snippet = item.get("snippet", {})
            if not vid:
                continue
            resultados.append(
                ExternalTrack(
                    titulo=snippet.get("title", titulo),
                    artista=snippet.get("channelTitle", artista),
                    plataforma="youtube_music",
                    track_id=vid,
                    url=self.url_track(vid),
                )
            )
        return resultados


class SyncManager:
    """Coordina la sincronización bidireccional, selección de fuente y playlists."""

    def __init__(self, store: Optional[SyncStore] = None):
        self.store = store or SyncStore()
        self.spotify = SpotifyProvider(self.store.config)
        self.ytmusic = YouTubeMusicProvider(self.store.config)

    @property
    def plataforma_activa(self) -> str:
        p = self.store.config.plataforma_preferida
        return p if p in PLATAFORMAS_VALIDAS else "ambos"

    def set_plataforma_activa(self, plataforma: str):
        if plataforma not in PLATAFORMAS_VALIDAS:
            raise ValueError(f"Plataforma no válida: {plataforma}")
        self.store.config.plataforma_preferida = plataforma
        self.store.guardar_config()

    def estado_proveedores(self) -> Dict[str, str]:
        sp = "API conectada" if self.spotify.disponible_api() else "Modo Web / Importación"
        if importlib.util.find_spec("ytmusicapi") is not None:
            yt = "ytmusicapi listo"
        elif self.ytmusic.disponible_api():
            yt = "YouTube API v3 conectada"
        else:
            yt = "Modo Web / Importación"
        return {"spotify": sp, "youtube_music": yt}

    def url_reproduccion(self, cancion: Cancion, plataforma: Optional[str] = None) -> Tuple[str, str]:
        """
        Devuelve (plataforma_resuelta, url_web) según la preferencia del usuario.
        Si la canción tiene vínculo directo lo usa; si no, abre la búsqueda exacta.
        """
        eleccion = plataforma or self.plataforma_activa
        link = self.store.obtener_link(cancion)

        if eleccion == "spotify":
            return "spotify", link.spotify_url or self.spotify.url_busqueda(cancion.titulo, cancion.artista)
        if eleccion == "youtube_music":
            return "youtube_music", link.ytmusic_url or self.ytmusic.url_busqueda(cancion.titulo, cancion.artista)
        if eleccion == "local":
            return "local", ""
        # modo "ambos": prioriza vínculo directo disponible
        if link.spotify_url:
            return "spotify", link.spotify_url
        if link.ytmusic_url:
            return "youtube_music", link.ytmusic_url
        return "spotify", self.spotify.url_busqueda(cancion.titulo, cancion.artista)

    def _buscar_coincidencia_local(
        self, canciones: List[Cancion], titulo: str, artista: str, umbral: float = 0.78
    ) -> Optional[Cancion]:
        mejor_c: Optional[Cancion] = None
        mejor_score = 0.0
        for c in canciones:
            score = similitud_cancion(c.titulo, c.artista, titulo, artista)
            if score > mejor_score:
                mejor_score = score
                mejor_c = c
        return mejor_c if mejor_score >= umbral else None

    def aplicar_link(self, cancion: Cancion, ext: ExternalTrack):
        """Asocia un track externo (Spotify o YT Music) a una canción local."""
        link = self.store.obtener_link(cancion)
        ahora = dt.datetime.now().isoformat(timespec="seconds")
        if ext.plataforma == "spotify":
            link.spotify_id = ext.track_id or link.spotify_id
            link.spotify_url = ext.url or (
                self.spotify.url_track(ext.track_id) if ext.track_id else self.spotify.url_busqueda(cancion.titulo, cancion.artista)
            )
        elif ext.plataforma == "youtube_music":
            link.ytmusic_id = ext.track_id or link.ytmusic_id
            link.ytmusic_url = ext.url or (
                self.ytmusic.url_track(ext.track_id) if ext.track_id else self.ytmusic.url_busqueda(cancion.titulo, cancion.artista)
            )
        if ext.duracion_seg > 0:
            link.duracion_seg = ext.duracion_seg
        link.ultimo_sync = ahora
        link.actualizar_origen()

    def sincronizar_tracks_externos(
        self,
        catalogo,
        tracks_externos: List[ExternalTrack],
        agregar_faltantes: bool = True,
        umbral: float = 0.78,
    ) -> SyncReport:
        """
        Sincroniza una lista de tracks de Spotify y/o YouTube Music contra el
        CatalogoMusical (v7), emparejando por título+artista difuso.
        """
        ahora = dt.datetime.now().isoformat(timespec="seconds")
        reporte = SyncReport(direccion="Importación → Catálogo + Links", timestamp=ahora)
        canciones = list(catalogo.listar())

        for ext in tracks_externos:
            coincidencia = self._buscar_coincidencia_local(
                canciones, ext.titulo, ext.artista, umbral=umbral
            )
            etiqueta = f"{ext.titulo} - {ext.artista} [{ext.plataforma}]"
            if coincidencia is not None:
                link = self.store.obtener_link(coincidencia)
                ya_tenia = (
                    (ext.plataforma == "spotify" and link.tiene_spotify())
                    or (ext.plataforma == "youtube_music" and link.tiene_ytmusic())
                )
                self.aplicar_link(coincidencia, ext)
                if ya_tenia:
                    reporte.ya_sincronizadas.append(etiqueta)
                else:
                    reporte.vinculadas.append(f"{etiqueta} ↔ {coincidencia.titulo} ({link.etiqueta_corta()})")
            elif agregar_faltantes:
                nuevo_id = catalogo.siguiente_id()
                nueva = Cancion(
                    id_cancion=nuevo_id,
                    titulo=ext.titulo,
                    artista=ext.artista,
                    genero=ext.genero or "pop",
                    anio=ext.anio or 2024,
                    popularidad=max(0, min(100, int(ext.popularidad))),
                )
                try:
                    catalogo.agregar_cancion(nueva)
                    canciones.append(nueva)
                    self.aplicar_link(nueva, ext)
                    reporte.agregadas.append(etiqueta)
                except ValueError:
                    reporte.pendientes.append(etiqueta)
            else:
                reporte.pendientes.append(etiqueta)

        self.store.guardar_links()
        return reporte

    def sincronizar_catalogo(
        self,
        catalogo,
        direccion: str = "ambos",
        umbral: float = 0.78,
    ) -> SyncReport:
        """
        Sincroniza canciones del catálogo local entre Spotify y YouTube Music.
        direccion: 'spotify_a_yt' | 'yt_a_spotify' | 'ambos'
        - Si hay APIs configuradas, consulta IDs/URLs reales.
        - Si no hay APIs, genera vínculos web directos de búsqueda instantánea
          para que el usuario pueda alternar sin instalar apps.
        """
        ahora = dt.datetime.now().isoformat(timespec="seconds")
        etiqueta_dir = {
            "spotify_a_yt": "Spotify → YouTube Music",
            "yt_a_spotify": "YouTube Music → Spotify",
            "ambos": "Bidireccional (Spotify ↔ YouTube Music)",
        }.get(direccion, direccion)
        reporte = SyncReport(direccion=etiqueta_dir, timestamp=ahora)

        quiere_sp = direccion in ("yt_a_spotify", "ambos")
        quiere_yt = direccion in ("spotify_a_yt", "ambos")

        if quiere_sp and not self.spotify.disponible_api():
            reporte.notas.append(
                "Spotify sin API keys: se crearon enlaces web directos para escuchar sin instalar la app."
            )
        if quiere_yt and not self.ytmusic.disponible_api():
            reporte.notas.append(
                "YouTube Music sin API key/ytmusicapi: se crearon enlaces web directos."
            )

        for c in catalogo.listar():
            link = self.store.obtener_link(c)
            cambios = False

            if quiere_sp and not link.tiene_spotify():
                ext_sp: Optional[ExternalTrack] = None
                if self.spotify.disponible_api():
                    try:
                        hits = self.spotify.buscar_cancion(c.titulo, c.artista, limit=3)
                        mejor = max(
                            hits,
                            key=lambda h: similitud_cancion(c.titulo, c.artista, h.titulo, h.artista),
                            default=None,
                        )
                        if mejor and similitud_cancion(c.titulo, c.artista, mejor.titulo, mejor.artista) >= umbral:
                            ext_sp = mejor
                    except Exception as exc:
                        reporte.notas.append(f"Spotify ({c.titulo}): {exc}")
                if ext_sp is None:
                    ext_sp = ExternalTrack(
                        titulo=c.titulo,
                        artista=c.artista,
                        plataforma="spotify",
                        url=self.spotify.url_busqueda(c.titulo, c.artista),
                    )
                self.aplicar_link(c, ext_sp)
                cambios = True

            if quiere_yt and not link.tiene_ytmusic():
                ext_yt: Optional[ExternalTrack] = None
                if self.ytmusic.disponible_api():
                    try:
                        hits = self.ytmusic.buscar_cancion(c.titulo, c.artista, limit=3)
                        mejor = max(
                            hits,
                            key=lambda h: similitud_cancion(c.titulo, c.artista, h.titulo, h.artista),
                            default=None,
                        )
                        if mejor and similitud_cancion(c.titulo, c.artista, mejor.titulo, mejor.artista) >= umbral:
                            ext_yt = mejor
                    except Exception as exc:
                        reporte.notas.append(f"YT Music ({c.titulo}): {exc}")
                if ext_yt is None:
                    ext_yt = ExternalTrack(
                        titulo=c.titulo,
                        artista=c.artista,
                        plataforma="youtube_music",
                        url=self.ytmusic.url_busqueda(c.titulo, c.artista),
                    )
                self.aplicar_link(c, ext_yt)
                cambios = True

            if cambios:
                reporte.vinculadas.append(f"{c.titulo} - {c.artista} {link.etiqueta_corta()}")
            else:
                reporte.ya_sincronizadas.append(f"{c.titulo} - {c.artista} {link.etiqueta_corta()}")

        self.store.guardar_links()
        return reporte

    def exportar_playlist_json(self, catalogo, ruta: str) -> int:
        """Exporta el catálogo completo con sus vínculos Spotify/YT Music a JSON."""
        items = []
        for c in catalogo.listar():
            link = self.store.obtener_link(c)
            items.append(
                {
                    "id": c.id,
                    "titulo": c.titulo,
                    "artista": c.artista,
                    "genero": c.genero,
                    "anio": c.anio,
                    "popularidad": c.popularidad,
                    "spotify_id": link.spotify_id,
                    "spotify_url": link.spotify_url or self.spotify.url_busqueda(c.titulo, c.artista),
                    "ytmusic_id": link.ytmusic_id,
                    "ytmusic_url": link.ytmusic_url or self.ytmusic.url_busqueda(c.titulo, c.artista),
                    "duracion_seg": link.duracion_seg,
                    "origen": link.origen,
                }
            )
        os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
        with open(ruta, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False, indent=2)
        return len(items)

    def exportar_playlist_m3u8(
        self, catalogo, ruta: str, plataforma: Optional[str] = None
    ) -> int:
        """Exporta una playlist estándar M3U8 usando la plataforma elegida."""
        items = catalogo.listar()
        os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
        with open(ruta, "w", encoding="utf-8") as f:
            f.write("#EXTM3U\n")
            for c in items:
                link = self.store.obtener_link(c)
                _, url = self.url_reproduccion(c, plataforma=plataforma)
                f.write(f"#EXTINF:{link.duracion_seg},{c.artista} - {c.titulo}\n")
                f.write(f"{url or c.titulo}\n")
        return len(items)

    def importar_tracks_desde_archivo(
        self, ruta: str, plataforma_por_defecto: str = "spotify"
    ) -> List[ExternalTrack]:
        """
        Lee tracks desde un archivo JSON, CSV o M3U8 exportado de Spotify/YT Music.
        """
        ext = os.path.splitext(ruta)[1].lower()
        tracks: List[ExternalTrack] = []
        if ext == ".json":
            with open(ruta, "r", encoding="utf-8") as f:
                data = json.load(f)
            for item in data if isinstance(data, list) else []:
                titulo = str(item.get("titulo") or item.get("title") or "").strip()
                artista = str(item.get("artista") or item.get("artist") or "Desconocido").strip()
                if not titulo:
                    continue
                if item.get("spotify_url") or item.get("spotify_id"):
                    tracks.append(
                        ExternalTrack(
                            titulo=titulo,
                            artista=artista,
                            plataforma="spotify",
                            track_id=item.get("spotify_id"),
                            url=item.get("spotify_url"),
                            genero=str(item.get("genero") or item.get("genre") or "pop"),
                            anio=int(item.get("anio") or item.get("year") or 2024),
                            popularidad=int(item.get("popularidad") or item.get("popularity") or 75),
                            duracion_seg=int(item.get("duracion_seg") or 210),
                        )
                    )
                if item.get("ytmusic_url") or item.get("ytmusic_id"):
                    tracks.append(
                        ExternalTrack(
                            titulo=titulo,
                            artista=artista,
                            plataforma="youtube_music",
                            track_id=item.get("ytmusic_id"),
                            url=item.get("ytmusic_url"),
                            genero=str(item.get("genero") or item.get("genre") or "pop"),
                            anio=int(item.get("anio") or item.get("year") or 2024),
                            popularidad=int(item.get("popularidad") or item.get("popularity") or 75),
                            duracion_seg=int(item.get("duracion_seg") or 210),
                        )
                    )
                if not (item.get("spotify_url") or item.get("spotify_id") or item.get("ytmusic_url") or item.get("ytmusic_id")):
                    plat = str(item.get("plataforma") or plataforma_por_defecto)
                    tracks.append(
                        ExternalTrack(
                            titulo=titulo,
                            artista=artista,
                            plataforma=plat if plat in ("spotify", "youtube_music") else plataforma_por_defecto,
                            track_id=item.get("track_id") or item.get("id"),
                            url=item.get("url"),
                            genero=str(item.get("genero") or "pop"),
                            anio=int(item.get("anio") or 2024),
                            popularidad=int(item.get("popularidad") or 75),
                            duracion_seg=int(item.get("duracion_seg") or 210),
                        )
                    )
        elif ext == ".csv":
            with open(ruta, "r", encoding="utf-8", newline="") as f:
                lector = csv.DictReader(f)
                for row in lector:
                    titulo = (row.get("titulo") or row.get("title") or row.get("Track Name") or "").strip()
                    artista = (row.get("artista") or row.get("artist") or row.get("Artist Name(s)") or "Desconocido").strip()
                    if not titulo:
                        continue
                    plat = (row.get("plataforma") or plataforma_por_defecto).strip().lower()
                    url = (row.get("url") or row.get("Track URI") or "").strip() or None
                    if url and url.startswith("spotify:track:"):
                        tid = url.split(":")[-1]
                        url = SpotifyProvider.url_track(tid)
                        plat = "spotify"
                    else:
                        tid = (row.get("track_id") or "").strip() or None
                    tracks.append(
                        ExternalTrack(
                            titulo=titulo,
                            artista=artista,
                            plataforma=plat if plat in ("spotify", "youtube_music") else plataforma_por_defecto,
                            track_id=tid,
                            url=url,
                            genero=(row.get("genero") or "pop").strip(),
                            anio=int(row["anio"]) if (row.get("anio") or "").isdigit() else 2024,
                            popularidad=int(row["popularidad"]) if (row.get("popularidad") or "").isdigit() else 75,
                        )
                    )
        elif ext in (".m3u", ".m3u8"):
            artista_pend = "Desconocido"
            titulo_pend = ""
            dur_pend = 210
            with open(ruta, "r", encoding="utf-8") as f:
                for raw in f:
                    line = raw.strip()
                    if not line:
                        continue
                    if line.startswith("#EXTINF:"):
                        meta = line[8:].split(",", 1)
                        if meta[0].strip().isdigit():
                            dur_pend = int(meta[0].strip())
                        if len(meta) > 1 and " - " in meta[1]:
                            artista_pend, titulo_pend = [p.strip() for p in meta[1].split(" - ", 1)]
                        elif len(meta) > 1:
                            titulo_pend = meta[1].strip()
                    elif not line.startswith("#"):
                        plat = "youtube_music" if "youtu" in line.lower() else (
                            "spotify" if "spotify" in line.lower() else plataforma_por_defecto
                        )
                        tracks.append(
                            ExternalTrack(
                                titulo=titulo_pend or line,
                                artista=artista_pend,
                                plataforma=plat,
                                url=line if line.startswith("http") else None,
                                duracion_seg=dur_pend,
                            )
                        )
                        titulo_pend = ""
                        artista_pend = "Desconocido"
                        dur_pend = 210
        return tracks
