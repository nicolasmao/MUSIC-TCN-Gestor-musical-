"""
musictcn_ui.py
Interfaz gráfica liviana estilo Winamp para MUSICTCN (v8 - pure tkinter).

Características principales:
- Sin dependencias externas obligatorias: usa exclusivamente `tkinter` de la stdlib.
- Diseño compacto tipo Winamp con 4 máscaras personalizables en vivo:
  1) Winamp Classic '98
  2) Obsidian Gold
  3) Cyber Synthwave
  4) Arctic Silver
- Selector de plataforma a elección del usuario y sincronización entre
  Spotify y YouTube Music (modo web directo sin instalar las apps + soporte
  opcional para Spotify Web API / ytmusicapi / YouTube Data API v3).
- Regulador de volumen (0-100%, mute y lectura en dB) persistido localmente.
- Slot de reserva preparado para conectar el futuro plugin de ecualizador
  (mediante `audio_plugins.EqualizerPluginBase` y `PluginRegistry`).
- Integración completa con CatalogoMusical (v7): Playlist, Búsqueda BST
  (exacta y autocompletado), y Grafos de artistas (BFS y Dijkstra).
"""
from __future__ import annotations

import os
import random
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Dict, List, Optional

from app_paths import resource_path, user_data_path
from audio_plugins import (
    AUDIO_EXTENSIONS,
    LocalAudioBackend,
    PluginRegistry,
    VolumeController,
    abrir_url_streaming,
    escanear_carpeta_audio,
    obtener_duracion_archivo,
    parsear_metadata_archivo,
)
from equalizer_plugin import WinampEqualizerPlugin
from gestor_musica_v7 import CatalogoMusical
from modelos import Cancion
from streaming_sync import (
    ETIQUETAS_PLATAFORMA,
    PLATAFORMAS_VALIDAS,
    SyncManager,
)
from themes import (
    WinampSkin,
    cargar_skins_personalizadas,
    color_barra_espectro,
    listar_skins,
    obtener_skin,
    obtener_skin_por_nombre,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RUTA_DATOS = resource_path("datos", "canciones_v7.json")
RUTA_CATEGORIAS = resource_path("datos", "categorias.json")
RUTA_ICONO_PNG = resource_path("assets", "musictcn.png")
RUTA_SKINS_CUSTOM = user_data_path("skins_custom.json")


def formatear_tiempo(segundos: int) -> str:
    s = max(0, int(segundos))
    return f"{s // 60:02d}:{s % 60:02d}"


class WinampSlider(tk.Canvas):
    """Slider horizontal liviano estilo Winamp dibujado sobre tk.Canvas."""

    def __init__(
        self,
        master,
        from_: float = 0,
        to: float = 100,
        value: float = 0,
        height: int = 16,
        command=None,
        **kwargs,
    ):
        super().__init__(master, height=height, highlightthickness=0, bd=0, **kwargs)
        self._from = float(from_)
        self._to = float(to)
        self._value = max(self._from, min(self._to, float(value)))
        self._command = command
        self._track_color = "#14161a"
        self._fill_color = "#00cc55"
        self._thumb_color = "#f2d04e"
        self._border_color = "#545a66"
        self._bg_color = "#2b2e35"
        self._dragging = False

        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Button-1>", self._on_pointer)
        self.bind("<B1-Motion>", self._on_pointer)
        self.bind("<ButtonRelease-1>", self._on_release)

    def aplicar_skin(self, skin: WinampSkin, bg: Optional[str] = None):
        self._bg_color = bg or skin.bg_chassis
        self._track_color = skin.slider_track
        self._fill_color = skin.slider_fill
        self._thumb_color = skin.slider_thumb
        self._border_color = skin.border_dark
        self.configure(bg=self._bg_color)
        self._draw()

    def get(self) -> float:
        return self._value

    def set(self, value: float, notify: bool = False):
        nuevo = max(self._from, min(self._to, float(value)))
        self._value = nuevo
        self._draw()
        if notify and self._command:
            self._command(self._value)

    def _ratio(self) -> float:
        span = self._to - self._from
        return 0.0 if span <= 0 else (self._value - self._from) / span

    def _pos_to_value(self, x: int) -> float:
        pad = 6
        w = max(1, self.winfo_width() - pad * 2)
        ratio = max(0.0, min(1.0, (x - pad) / w))
        return self._from + ratio * (self._to - self._from)

    def _on_pointer(self, event):
        self._dragging = True
        self.set(self._pos_to_value(event.x), notify=True)

    def _on_release(self, _event):
        self._dragging = False

    def _draw(self):
        self.delete("all")
        w = max(self.winfo_width(), 40)
        h = max(self.winfo_height(), 14)
        pad = 6
        cy = h // 2
        track_h = 6

        # Ranura de pista
        self.create_rectangle(
            pad, cy - track_h // 2, w - pad, cy + track_h // 2,
            fill=self._track_color, outline=self._border_color,
        )
        # Relleno activo
        tx = pad + int(self._ratio() * (w - pad * 2))
        if tx > pad:
            self.create_rectangle(
                pad, cy - track_h // 2, tx, cy + track_h // 2,
                fill=self._fill_color, outline="",
            )
        # Perilla rectangular clásica
        self.create_rectangle(
            tx - 5, cy - 6, tx + 5, cy + 6,
            fill=self._thumb_color, outline=self._border_color, width=1,
        )


class MusicTCNApp(tk.Tk):
    """Ventana principal compacta y liviana estilo Winamp."""

    NUM_BARRAS = 24

    def __init__(self):
        super().__init__()
        cargar_skins_personalizadas(RUTA_SKINS_CUSTOM)

        # Catálogo y servicios
        self.catalogo = CatalogoMusical()
        try:
            self.catalogo.cargar_desde_json(RUTA_DATOS)
        except Exception as exc:
            print(f"Error cargando canciones: {exc}")
        try:
            self.catalogo.cargar_categorias_desde_json(RUTA_CATEGORIAS)
        except Exception:
            pass

        self.sync_manager = SyncManager()
        self.cfg = self.sync_manager.store.config
        self.skin: WinampSkin = obtener_skin(self.cfg.skin_id)

        self.volume = VolumeController(
            nivel_inicial=self.cfg.volumen,
            silenciado=self.cfg.silenciado,
        )
        self.volume.agregar_listener(self._on_volume_change)

        self.plugins = PluginRegistry()
        self.eq_plugin = WinampEqualizerPlugin()
        self.plugins.registrar(self.eq_plugin, activar=True)
        self.audio_backend = LocalAudioBackend()
        self._restaurar_archivos_locales()
        self._eq_updating = False
        self._eq_sliders: Dict[str, tk.Scale] = {}
        self._eq_val_labels: Dict[str, tk.Label] = {}
        self._icon_img = None
        if os.path.exists(RUTA_ICONO_PNG):
            try:
                self._icon_img = tk.PhotoImage(file=RUTA_ICONO_PNG)
                self.iconphoto(True, self._icon_img)
            except Exception:
                pass

        # Estado de reproducción
        self.playlist: List[Cancion] = self.catalogo.listar()
        self.filtro_playlist = "todas"
        self.current_index = 0
        self.playing = False
        self.paused = False
        self.shuffle = False
        self.repeat = False
        self.elapsed_sec = 0.0
        self.eq_open = False
        self.deck_open = True
        self._bar_levels = [0.08] * self.NUM_BARRAS
        self._bar_peaks = [0.08] * self.NUM_BARRAS
        self._marquee_offset = 0
        self._tick_job: Optional[str] = None
        self._themed_widgets: List[tuple] = []

        # Configuración ventana
        self.title("MUSICTCN — Winamp Sync Edition")
        self.geometry("580x650")
        self.minsize(520, 310)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._style = ttk.Style(self)
        try:
            self._style.theme_use("clam")
        except Exception:
            pass

        self._construir_ui()
        self._aplicar_skin(self.skin)
        self._refrescar_playlist()
        if self.playlist:
            self._mostrar_cancion(self.playlist[0])
        self._actualizar_volumen_ui()
        self._actualizar_estado_sync_ui()
        self._programar_tick()

    # ------------------------------------------------------------------
    # CONSTRUCCIÓN DE UI
    # ------------------------------------------------------------------
    def _reg(self, widget, role: str):
        self._themed_widgets.append((widget, role))
        return widget

    def _construir_ui(self):
        self.outer = self._reg(tk.Frame(self, padx=6, pady=6), "outer")
        self.outer.pack(fill="both", expand=True)

        # chasis principal
        self.chassis = self._reg(tk.Frame(self.outer, bd=2, relief="raised", padx=6, pady=6), "chassis")
        self.chassis.pack(fill="x")

        self._construir_header(self.chassis)
        self._construir_display_lcd(self.chassis)
        self._construir_seek_y_transporte(self.chassis)
        self._construir_volumen_y_eq_slot(self.chassis)

        # Drawer reservado para futuro plugin de ecualizador
        self.eq_drawer = self._reg(tk.Frame(self.outer, bd=2, relief="ridge", padx=8, pady=6), "panel")
        self._construir_drawer_eq(self.eq_drawer)

        # Deck inferior (Playlist / Sync / BST / Grafos)
        self.deck_frame = self._reg(tk.Frame(self.outer, bd=2, relief="raised", padx=4, pady=4), "chassis")
        self.deck_frame.pack(fill="both", expand=True, pady=(6, 0))
        self._construir_deck_tabs(self.deck_frame)

    def _construir_header(self, parent):
        hdr = self._reg(tk.Frame(parent, padx=6, pady=4, bd=1, relief="sunken"), "header")
        hdr.pack(fill="x", pady=(0, 5))

        self.lbl_brand = tk.Label(hdr, text="⚡ MUSICTCN", font=("Courier", 11, "bold"))
        self.lbl_brand.pack(side="left")

        self.lbl_source_badge = tk.Label(hdr, text="[SYNC]", font=("Courier", 9, "bold"), padx=6, pady=1)
        self.lbl_source_badge.pack(side="left", padx=(8, 0))

        # Selector de máscara (skin) en vivo
        right = tk.Frame(hdr)
        self._reg(right, "header")
        right.pack(side="right")

        self.lbl_skin = tk.Label(right, text="Máscara:", font=("Courier", 9))
        self.lbl_skin.pack(side="left", padx=(0, 4))

        skin_names = [s.nombre for s in listar_skins()]
        self.skin_var = tk.StringVar(value=self.skin.nombre)
        self.combo_skin = ttk.Combobox(
            right,
            textvariable=self.skin_var,
            values=skin_names,
            state="readonly",
            width=18,
            font=("Courier", 9),
        )
        self.combo_skin.pack(side="left")
        self.combo_skin.bind("<<ComboboxSelected>>", self._on_skin_selected)

    def _construir_display_lcd(self, parent):
        lcd = self._reg(tk.Frame(parent, bd=2, relief="sunken", padx=8, pady=6), "lcd")
        lcd.pack(fill="x", pady=(0, 5))

        top = self._reg(tk.Frame(lcd), "lcd")
        top.pack(fill="x")

        # Reloj digital grande
        self.lbl_clock = tk.Label(top, text="00:00", font=("Courier", 22, "bold"), width=6, anchor="w")
        self.lbl_clock.pack(side="left")

        # Info principal de pista
        info = self._reg(tk.Frame(top), "lcd")
        info.pack(side="left", fill="x", expand=True, padx=(8, 4))

        self.lbl_track_title = tk.Label(info, text="01. [Sin pista]", font=("Courier", 11, "bold"), anchor="w")
        self.lbl_track_title.pack(fill="x")

        self.lbl_track_sub = tk.Label(info, text="Artista: --- | Género: --- | Año: ----", font=("Courier", 9), anchor="w")
        self.lbl_track_sub.pack(fill="x")

        # Estado y duración
        right_lcd = self._reg(tk.Frame(top), "lcd")
        right_lcd.pack(side="right", anchor="ne")

        self.lbl_status = tk.Label(right_lcd, text="■ STOP", font=("Courier", 9, "bold"), anchor="e")
        self.lbl_status.pack(anchor="e")

        self.lbl_duration = tk.Label(right_lcd, text="/ 03:30", font=("Courier", 9), anchor="e")
        self.lbl_duration.pack(anchor="e")

        self.lbl_meta_chips = tk.Label(right_lcd, text="WEB • SYNC", font=("Courier", 8, "bold"), anchor="e")
        self.lbl_meta_chips.pack(anchor="e")

        # Analizador de espectro en Canvas
        self.viz_canvas = tk.Canvas(lcd, height=44, highlightthickness=1, bd=0)
        self.viz_canvas.pack(fill="x", pady=(6, 0))
        self.viz_canvas.bind("<Configure>", lambda _e: self._dibujar_espectro())

    def _construir_seek_y_transporte(self, parent):
        # Barra de progreso
        self.seek_slider = WinampSlider(
            parent, from_=0, to=100, value=0, height=16, command=self._on_seek
        )
        self.seek_slider.pack(fill="x", pady=(0, 5))

        row = self._reg(tk.Frame(parent), "chassis")
        row.pack(fill="x", pady=(0, 5))

        left = self._reg(tk.Frame(row), "chassis")
        left.pack(side="left")

        btn_cfg = {"font": ("Courier", 10, "bold"), "width": 4, "bd": 2, "relief": "raised", "cursor": "hand2"}
        self.btn_prev = self._reg(tk.Button(left, text="|<", command=self.prev_track, **btn_cfg), "btn")
        self.btn_prev.pack(side="left", padx=1)

        self.btn_play = self._reg(tk.Button(left, text="|>", command=self.play_track, **btn_cfg), "btn_play")
        self.btn_play.pack(side="left", padx=1)

        self.btn_pause = self._reg(tk.Button(left, text="||", command=self.pause_track, **btn_cfg), "btn")
        self.btn_pause.pack(side="left", padx=1)

        self.btn_stop = self._reg(tk.Button(left, text="[]", command=self.stop_track, **btn_cfg), "btn")
        self.btn_stop.pack(side="left", padx=1)

        self.btn_next = self._reg(tk.Button(left, text=">|", command=self.next_track, **btn_cfg), "btn")
        self.btn_next.pack(side="left", padx=1)

        mini_cfg = {"font": ("Courier", 8, "bold"), "width": 4, "bd": 1, "relief": "raised", "cursor": "hand2"}
        self.btn_shuffle = self._reg(tk.Button(left, text="SHF", command=self._toggle_shuffle, **mini_cfg), "btn")
        self.btn_shuffle.pack(side="left", padx=(6, 1))

        self.btn_repeat = self._reg(tk.Button(left, text="RPT", command=self._toggle_repeat, **mini_cfg), "btn")
        self.btn_repeat.pack(side="left", padx=1)

        # Botones de acceso web directo (sin instalar Spotify/YouTube Music)
        right = self._reg(tk.Frame(row), "chassis")
        right.pack(side="right")

        web_cfg = {"font": ("Courier", 8, "bold"), "bd": 1, "relief": "raised", "padx": 6, "cursor": "hand2"}
        self.btn_open_sp = tk.Button(
            right, text="▶ Spotify", command=lambda: self._abrir_en_web("spotify"), **web_cfg
        )
        self.btn_open_sp.pack(side="left", padx=2)

        self.btn_open_yt = tk.Button(
            right, text="▶ YT Music", command=lambda: self._abrir_en_web("youtube_music"), **web_cfg
        )
        self.btn_open_yt.pack(side="left", padx=2)

        self.btn_pl_toggle = self._reg(
            tk.Button(right, text="PL", width=3, command=self._toggle_deck, **web_cfg), "btn"
        )
        self.btn_pl_toggle.pack(side="left", padx=(4, 0))

    def _construir_volumen_y_eq_slot(self, parent):
        vrow = self._reg(tk.Frame(parent, bd=1, relief="sunken", padx=6, pady=4), "panel")
        vrow.pack(fill="x")

        self.btn_mute = self._reg(
            tk.Button(vrow, text="VOL", font=("Courier", 8, "bold"), width=5, bd=1, relief="raised", command=self._toggle_mute, cursor="hand2"),
            "btn",
        )
        self.btn_mute.pack(side="left")

        self.vol_slider = WinampSlider(
            vrow, from_=0, to=100, value=self.volume.nivel, height=16, command=self._on_vol_slider
        )
        self.vol_slider.pack(side="left", fill="x", expand=True, padx=8)

        self.lbl_vol = tk.Label(vrow, text="75% (-2.5 dB)", font=("Courier", 9, "bold"), width=14, anchor="e")
        self.lbl_vol.pack(side="left")

        # Botón para mostrar/ocultar el plugin de ecualizador de 10 bandas
        self.btn_eq = self._reg(
            tk.Button(
                vrow,
                text="EQ ▾",
                font=("Courier", 8, "bold"),
                bd=1,
                relief="raised",
                padx=8,
                command=self._toggle_eq_drawer,
                cursor="hand2",
            ),
            "btn",
        )
        self.btn_eq.pack(side="right", padx=(8, 0))

    def _construir_drawer_eq(self, parent):
        # Fila superior: ON / AUTO / Presets / Guardar / Borrar / Reset
        hdr = self._reg(tk.Frame(parent), "panel")
        hdr.pack(fill="x", pady=(0, 4))

        b_cfg = {"font": ("Courier", 8, "bold"), "bd": 1, "relief": "raised", "padx": 5, "cursor": "hand2"}
        self.btn_eq_on = self._reg(
            tk.Button(hdr, text="ON", width=4, command=self._toggle_eq_on, **b_cfg), "btn"
        )
        self.btn_eq_on.pack(side="left", padx=(0, 2))

        self.btn_eq_auto = self._reg(
            tk.Button(hdr, text="AUTO", width=5, command=self._toggle_eq_auto, **b_cfg), "btn"
        )
        self.btn_eq_auto.pack(side="left", padx=(0, 6))

        self.lbl_eq_preset = tk.Label(hdr, text="Preset:", font=("Courier", 8))
        self.lbl_eq_preset.pack(side="left", padx=(0, 2))

        self.eq_preset_var = tk.StringVar(value=self.eq_plugin.preset_actual)
        self.combo_eq_preset = ttk.Combobox(
            hdr,
            textvariable=self.eq_preset_var,
            values=self.eq_plugin.listar_presets(),
            state="readonly",
            width=12,
            font=("Courier", 8),
        )
        self.combo_eq_preset.pack(side="left", padx=(0, 4))
        self.combo_eq_preset.bind("<<ComboboxSelected>>", self._on_eq_preset_selected)

        self._reg(tk.Button(hdr, text="Guardar", command=self._guardar_eq_preset_ui, **b_cfg), "btn").pack(side="left", padx=1)
        self._reg(tk.Button(hdr, text="Borrar", command=self._borrar_eq_preset_ui, **b_cfg), "btn").pack(side="left", padx=1)
        self._reg(tk.Button(hdr, text="Reset", command=self._reset_eq_ui, **b_cfg), "btn").pack(side="left", padx=1)

        self.lbl_eq_badge = tk.Label(hdr, text="BYPASS", font=("Courier", 8, "bold"))
        self.lbl_eq_badge.pack(side="right")

        # Curva de respuesta en frecuencia en vivo
        self.eq_curve_canvas = tk.Canvas(parent, height=44, highlightthickness=1, bd=0)
        self.eq_curve_canvas.pack(fill="x", pady=(0, 4))
        self.eq_curve_canvas.bind("<Configure>", lambda _e: self._dibujar_curva_eq())

        # Fila de sliders: Preamp + separador + 10 bandas
        bars = self._reg(tk.Frame(parent), "panel")
        bars.pack(fill="x")

        # Preamp
        pre_col = self._reg(tk.Frame(bars, padx=3), "panel")
        pre_col.pack(side="left")
        self.lbl_preamp_val = tk.Label(pre_col, text="+0.0", font=("Courier", 7, "bold"), width=4)
        self.lbl_preamp_val.pack()
        self._reg(self.lbl_preamp_val, "muted_panel")
        self.scale_preamp = tk.Scale(
            pre_col,
            from_=12,
            to=-12,
            resolution=0.5,
            orient="vertical",
            length=66,
            showvalue=False,
            width=9,
            sliderlength=11,
            bd=1,
            highlightthickness=0,
            command=self._on_preamp_change,
        )
        self.scale_preamp.set(self.eq_plugin.preamp)
        self.scale_preamp.pack()
        self._reg(self.scale_preamp, "eq_scale")
        lbl_pre = tk.Label(pre_col, text="PRE", font=("Courier", 7, "bold"))
        lbl_pre.pack()
        self._reg(lbl_pre, "muted_panel")

        sep = tk.Frame(bars, width=2)
        sep.pack(side="left", fill="y", padx=4, pady=4)
        self._reg(sep, "header")

        # 10 bandas de frecuencia
        ganancias = self.eq_plugin.obtener_ganancias()
        for banda in self.eq_plugin.bandas():
            col = self._reg(tk.Frame(bars), "panel")
            col.pack(side="left", expand=True)

            val_lbl = tk.Label(col, text=f"{ganancias[banda]:+.0f}", font=("Courier", 7), width=4)
            val_lbl.pack()
            self._reg(val_lbl, "muted_panel")
            self._eq_val_labels[banda] = val_lbl

            s = tk.Scale(
                col,
                from_=12,
                to=-12,
                resolution=0.5,
                orient="vertical",
                length=66,
                showvalue=False,
                width=9,
                sliderlength=11,
                bd=1,
                highlightthickness=0,
                command=lambda v, b=banda: self._on_eq_band_change(b, v),
            )
            s.set(ganancias[banda])
            s.pack()
            self._eq_sliders[banda] = s
            self._reg(s, "eq_scale")

            lbl = tk.Label(col, text=banda.replace(" Hz", "").replace(" kHz", "k"), font=("Courier", 7))
            lbl.pack()
            self._reg(lbl, "muted_panel")

        self.lbl_eq_title = tk.Label(
            parent,
            text=f"{self.eq_plugin.nombre} — Motor: {self.audio_backend.estado_motor()}",
            font=("Courier", 7),
        )
        self.lbl_eq_title.pack(anchor="w", pady=(3, 0))
        self.lbl_eq_note = self.lbl_eq_title
        self._sync_eq_ui_from_plugin()

    def _construir_deck_tabs(self, parent):
        self.notebook = ttk.Notebook(parent)
        self.notebook.pack(fill="both", expand=True)

        self.tab_playlist = self._reg(tk.Frame(self.notebook, padx=4, pady=4), "panel")
        self.tab_sync = self._reg(tk.Frame(self.notebook, padx=4, pady=4), "panel")
        self.tab_search = self._reg(tk.Frame(self.notebook, padx=4, pady=4), "panel")
        self.tab_graph = self._reg(tk.Frame(self.notebook, padx=4, pady=4), "panel")

        self.notebook.add(self.tab_playlist, text=" Playlist ")
        self.notebook.add(self.tab_sync, text=" Sync Spotify ↔ YT ")
        self.notebook.add(self.tab_search, text=" Buscar (BST) ")
        self.notebook.add(self.tab_graph, text=" Grafos ")

        self._tab_playlist_ui()
        self._tab_sync_ui()
        self._tab_busqueda_ui()
        self._tab_grafo_ui()

    # ------------------------------------------------------------------
    # PESTAÑA 1: PLAYLIST
    # ------------------------------------------------------------------
    def _tab_playlist_ui(self):
        top = self._reg(tk.Frame(self.tab_playlist), "panel")
        top.pack(fill="x", pady=(0, 4))

        self.lbl_pl_count = tk.Label(top, text="0 canciones", font=("Courier", 9, "bold"))
        self.lbl_pl_count.pack(side="left")

        filtro_box = self._reg(tk.Frame(top), "panel")
        filtro_box.pack(side="right")
        self.filtro_var = tk.StringVar(value="Todas")
        combo_f = ttk.Combobox(
            filtro_box,
            textvariable=self.filtro_var,
            values=["Todas", "Sincronizadas [S+Y]", "Spotify [S]", "YT Music [Y]", "Local [L]"],
            state="readonly",
            width=18,
            font=("Courier", 8),
        )
        combo_f.pack(side="left", padx=2)
        combo_f.bind("<<ComboboxSelected>>", lambda _e: self._refrescar_playlist())

        list_wrap = self._reg(tk.Frame(self.tab_playlist), "panel")
        list_wrap.pack(fill="both", expand=True)

        scroll = tk.Scrollbar(list_wrap)
        scroll.pack(side="right", fill="y")

        self.listbox_playlist = tk.Listbox(
            list_wrap,
            font=("Courier", 9),
            activestyle="none",
            selectmode="browse",
            bd=1,
            relief="sunken",
            yscrollcommand=scroll.set,
        )
        self.listbox_playlist.pack(side="left", fill="both", expand=True)
        self.listbox_playlist.bind("<Double-Button-1>", self._on_playlist_dblclick)
        scroll.config(command=self.listbox_playlist.yview)

        actions = self._reg(tk.Frame(self.tab_playlist), "panel")
        actions.pack(fill="x", pady=(4, 0))

        b_cfg = {"font": ("Courier", 8, "bold"), "bd": 1, "relief": "raised", "padx": 5, "cursor": "hand2"}
        self._reg(tk.Button(actions, text="Reproducir", command=self._play_selected_playlist, **b_cfg), "btn_play").pack(side="left", padx=1)
        self._reg(tk.Button(actions, text="+ Archivos", command=self._agregar_archivos_locales_ui, **b_cfg), "btn").pack(side="left", padx=1)
        self._reg(tk.Button(actions, text="+ Carpeta", command=self._agregar_carpeta_local_ui, **b_cfg), "btn").pack(side="left", padx=1)
        self._reg(tk.Button(actions, text="Importar", command=self._importar_playlist_ui, **b_cfg), "btn").pack(side="left", padx=1)
        self._reg(tk.Button(actions, text="M3U8", command=lambda: self._exportar_playlist_ui("m3u8"), **b_cfg), "btn").pack(side="right", padx=1)
        self._reg(tk.Button(actions, text="JSON", command=lambda: self._exportar_playlist_ui("json"), **b_cfg), "btn").pack(side="right", padx=1)

    # ------------------------------------------------------------------
    # PESTAÑA 2: SYNC SPOTIFY ↔ YOUTUBE MUSIC
    # ------------------------------------------------------------------
    def _tab_sync_ui(self):
        # Selector de plataforma por defecto del usuario
        pref_frame = self._reg(tk.LabelFrame(self.tab_sync, text=" Plataforma preferida (sin instalar apps) ", font=("Courier", 9, "bold"), padx=6, pady=6), "labelframe")
        pref_frame.pack(fill="x", pady=(0, 6))

        self.plat_var = tk.StringVar(value=self.sync_manager.plataforma_activa)
        for key in PLATAFORMAS_VALIDAS:
            rb = tk.Radiobutton(
                pref_frame,
                text=ETIQUETAS_PLATAFORMA[key],
                value=key,
                variable=self.plat_var,
                command=self._on_plataforma_changed,
                font=("Courier", 8),
                cursor="hand2",
            )
            rb.pack(side="left", padx=4)
            self._reg(rb, "radio")

        # Estado de conexión
        self.lbl_providers_status = tk.Label(self.tab_sync, text="", font=("Courier", 8), anchor="w")
        self.lbl_providers_status.pack(fill="x", pady=(0, 4))

        # Acciones de sincronización
        sync_btns = self._reg(tk.Frame(self.tab_sync), "panel")
        sync_btns.pack(fill="x", pady=(0, 6))

        b_cfg = {"font": ("Courier", 8, "bold"), "bd": 1, "relief": "raised", "padx": 6, "pady": 3, "cursor": "hand2"}
        self._reg(tk.Button(sync_btns, text="⇄ Sync Bidireccional", command=lambda: self._ejecutar_sync("ambos"), **b_cfg), "btn_play").pack(side="left", padx=2)
        self._reg(tk.Button(sync_btns, text="Spotify → YT", command=lambda: self._ejecutar_sync("spotify_a_yt"), **b_cfg), "btn").pack(side="left", padx=2)
        self._reg(tk.Button(sync_btns, text="YT → Spotify", command=lambda: self._ejecutar_sync("yt_a_spotify"), **b_cfg), "btn").pack(side="left", padx=2)
        self._reg(tk.Button(sync_btns, text="Config APIs", command=self._abrir_dialogo_apis, **b_cfg), "btn").pack(side="right", padx=2)

        # Log de reportes
        self.txt_sync_report = tk.Text(self.tab_sync, height=9, font=("Courier", 8), bd=1, relief="sunken", state="disabled")
        self.txt_sync_report.pack(fill="both", expand=True)

    # ------------------------------------------------------------------
    # PESTAÑA 3: BÚSQUEDA BST
    # ------------------------------------------------------------------
    def _tab_busqueda_ui(self):
        row = self._reg(tk.Frame(self.tab_search), "panel")
        row.pack(fill="x", pady=(0, 4))

        self.entry_search = tk.Entry(row, font=("Courier", 10), bd=1, relief="sunken")
        self.entry_search.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.entry_search.bind("<KeyRelease>", self._on_autocomplete_key)

        b_cfg = {"font": ("Courier", 8, "bold"), "bd": 1, "relief": "raised", "padx": 6, "cursor": "hand2"}
        self._reg(tk.Button(row, text="Exacto O(log n)", command=self._buscar_exacto_ui, **b_cfg), "btn_play").pack(side="left", padx=2)
        self._reg(tk.Button(row, text="Sugerir", command=self._on_autocomplete_key, **b_cfg), "btn").pack(side="left", padx=2)

        self.listbox_search = tk.Listbox(self.tab_search, font=("Courier", 9), bd=1, relief="sunken")
        self.listbox_search.pack(fill="both", expand=True)
        self.listbox_search.bind("<Double-Button-1>", self._on_search_dblclick)
        self._search_hits: List[Cancion] = []

    # ------------------------------------------------------------------
    # PESTAÑA 4: GRAFOS (BFS / DIJKSTRA)
    # ------------------------------------------------------------------
    def _tab_grafo_ui(self):
        row = self._reg(tk.Frame(self.tab_graph), "panel")
        row.pack(fill="x", pady=(0, 4))

        artistas = self.catalogo.artistas()
        self.combo_origen = ttk.Combobox(row, values=artistas, width=16, state="readonly", font=("Courier", 8))
        self.combo_origen.pack(side="left", padx=2)
        if artistas:
            self.combo_origen.set(artistas[0])

        self.combo_destino = ttk.Combobox(row, values=artistas, width=16, state="readonly", font=("Courier", 8))
        self.combo_destino.pack(side="left", padx=2)
        if len(artistas) > 1:
            self.combo_destino.set(artistas[1])

        b_cfg = {"font": ("Courier", 8, "bold"), "bd": 1, "relief": "raised", "padx": 6, "cursor": "hand2"}
        self._reg(tk.Button(row, text="Dijkstra", command=self._calcular_dijkstra_ui, **b_cfg), "btn_play").pack(side="left", padx=2)
        self._reg(tk.Button(row, text="BFS Género", command=self._calcular_bfs_ui, **b_cfg), "btn").pack(side="left", padx=2)

        self.txt_graph = tk.Text(self.tab_graph, height=9, font=("Courier", 9), bd=1, relief="sunken", state="disabled")
        self.txt_graph.pack(fill="both", expand=True)

    # ------------------------------------------------------------------
    # SKINS EN VIVO
    # ------------------------------------------------------------------
    def _on_skin_selected(self, _event=None):
        skin = obtener_skin_por_nombre(self.skin_var.get())
        self.skin = skin
        self.cfg.skin_id = skin.id
        self.sync_manager.store.guardar_config()
        self._aplicar_skin(skin)

    def _aplicar_skin(self, s: WinampSkin):
        self.configure(bg=s.bg_outer)

        # ttk styling
        self._style.configure("TNotebook", background=s.bg_chassis, borderwidth=0)
        self._style.configure(
            "TNotebook.Tab",
            background=s.btn_bg,
            foreground=s.btn_fg,
            font=("Courier", 8, "bold"),
            padding=(8, 3),
        )
        self._style.map(
            "TNotebook.Tab",
            background=[("selected", s.btn_play_bg)],
            foreground=[("selected", s.btn_play_fg)],
        )

        role_bg = {
            "outer": s.bg_outer,
            "chassis": s.bg_chassis,
            "panel": s.bg_panel,
            "header": s.bg_header,
            "lcd": s.lcd_bg,
        }
        for widget, role in self._themed_widgets:
            if role in role_bg:
                widget.configure(bg=role_bg[role])
            elif role == "btn":
                widget.configure(bg=s.btn_bg, fg=s.btn_fg, activebackground=s.btn_active_bg, activeforeground=s.btn_active_fg)
            elif role == "btn_play":
                widget.configure(bg=s.btn_play_bg, fg=s.btn_play_fg, activebackground=s.btn_active_bg, activeforeground=s.btn_active_fg)
            elif role == "labelframe":
                widget.configure(bg=s.bg_panel, fg=s.text_fg)
            elif role == "radio":
                widget.configure(bg=s.bg_panel, fg=s.text_fg, selectcolor=s.lcd_bg, activebackground=s.bg_panel, activeforeground=s.lcd_fg)
            elif role == "muted_panel":
                widget.configure(bg=s.bg_panel, fg=s.text_muted)
            elif role == "eq_scale":
                widget.configure(bg=s.bg_panel, troughcolor=s.slider_track, fg=s.text_muted)

        # Header labels
        self.lbl_brand.configure(bg=s.bg_header, fg=s.lcd_fg)
        self.lbl_skin.configure(bg=s.bg_header, fg="#ffffff" if s.id != "arctic" else "#f8fafc")
        self._actualizar_badge_plataforma()

        # LCD labels
        self.lbl_clock.configure(bg=s.lcd_bg, fg=s.lcd_fg)
        self.lbl_track_title.configure(bg=s.lcd_bg, fg=s.lcd_fg)
        self.lbl_track_sub.configure(bg=s.lcd_bg, fg=s.lcd_sub)
        self.lbl_duration.configure(bg=s.lcd_bg, fg=s.lcd_sub)
        self.lbl_meta_chips.configure(bg=s.lcd_bg, fg=s.lcd_dim)
        self._actualizar_estado_status()

        # Canvas sliders y espectro
        self.viz_canvas.configure(bg=s.viz_bg, highlightbackground=s.lcd_border)
        self.seek_slider.aplicar_skin(s, bg=s.bg_chassis)
        self.vol_slider.aplicar_skin(s, bg=s.bg_panel)

        # Botones web con color distintivo
        self.btn_open_sp.configure(bg=s.spotify_color, fg="#0b140d" if s.id != "arctic" else "#ffffff", activebackground=s.btn_active_bg)
        self.btn_open_yt.configure(bg=s.ytmusic_color, fg="#ffffff", activebackground=s.btn_active_bg)

        # Labels varios
        self.lbl_vol.configure(bg=s.bg_panel, fg=s.text_fg)
        self.lbl_eq_title.configure(bg=s.bg_panel, fg=s.text_muted)
        self.lbl_eq_preset.configure(bg=s.bg_panel, fg=s.text_muted)
        self.lbl_eq_badge.configure(bg=s.bg_panel, fg=s.status_play if self.eq_plugin.activo() else s.text_muted)
        self.lbl_pl_count.configure(bg=s.bg_panel, fg=s.text_muted)
        self.lbl_providers_status.configure(bg=s.bg_panel, fg=s.text_muted)
        self.eq_curve_canvas.configure(bg=s.lcd_bg, highlightbackground=s.lcd_border)

        # Listas e inputs
        for lb in (self.listbox_playlist, self.listbox_search):
            lb.configure(bg=s.list_bg, fg=s.list_fg, selectbackground=s.list_sel_bg, selectforeground=s.list_sel_fg)
        for tx in (self.txt_sync_report, self.txt_graph):
            tx.configure(bg=s.list_bg, fg=s.list_fg, insertbackground=s.lcd_fg)
        self.entry_search.configure(bg=s.list_bg, fg=s.list_fg, insertbackground=s.lcd_fg)

        self._sync_eq_ui_from_plugin()
        self._dibujar_espectro()

    # ------------------------------------------------------------------
    # PLAYLIST Y SELECCIÓN
    # ------------------------------------------------------------------
    def _cancion_pasa_filtro(self, c: Cancion) -> bool:
        f = self.filtro_var.get()
        link = self.sync_manager.store.obtener_link(c)
        if f == "Todas":
            return True
        if "S+Y" in f:
            return link.origen == "ambos"
        if "[S]" in f:
            return link.tiene_spotify()
        if "[Y]" in f:
            return link.tiene_ytmusic()
        if "[L]" in f:
            return link.origen == "local"
        return True

    def _refrescar_playlist(self):
        todas = self.catalogo.listar()
        self.playlist = [c for c in todas if self._cancion_pasa_filtro(c)]
        self.listbox_playlist.delete(0, "end")
        for i, c in enumerate(self.playlist, 1):
            link = self.sync_manager.store.obtener_link(c)
            tag = link.etiqueta_corta()
            self.listbox_playlist.insert(
                "end", f"{i:02d}. {tag:<5} {c.titulo} — {c.artista} ({c.genero})"
            )
        self.lbl_pl_count.configure(text=f"{len(self.playlist)} de {len(todas)} canciones")
        artistas = self.catalogo.artistas()
        self.combo_origen.configure(values=artistas)
        self.combo_destino.configure(values=artistas)
        if self.current_index >= len(self.playlist):
            self.current_index = 0

    def _on_playlist_dblclick(self, _event=None):
        self._play_selected_playlist()

    def _play_selected_playlist(self):
        sel = self.listbox_playlist.curselection()
        if not sel:
            if self.playlist:
                self.play_track_at(self.current_index)
            return
        self.play_track_at(int(sel[0]))

    # ------------------------------------------------------------------
    # ARCHIVOS LOCALES (AUDIO REAL EN PC)
    # ------------------------------------------------------------------
    def _restaurar_archivos_locales(self):
        existentes = {c.titulo.lower() for c in self.catalogo.listar()}
        for link in list(self.sync_manager.store.links.values()):
            if not link.tiene_archivo_local():
                continue
            if link.titulo.lower() in existentes:
                continue
            try:
                cancion = Cancion(
                    id_cancion=self.catalogo.siguiente_id(),
                    titulo=link.titulo,
                    artista=link.artista,
                    genero="local",
                    anio=2025,
                    popularidad=70,
                )
                self.catalogo.agregar_cancion(cancion)
                nuevo_link = self.sync_manager.store.obtener_link(cancion)
                nuevo_link.local_path = link.local_path
                nuevo_link.duracion_seg = link.duracion_seg
                existentes.add(link.titulo.lower())
            except ValueError:
                pass

    def _agregar_archivos_locales_ui(self):
        patrones = " ".join(f"*{ext}" for ext in AUDIO_EXTENSIONS)
        rutas = filedialog.askopenfilenames(
            title="Elegir archivos de música",
            filetypes=[("Audio", patrones), ("Todos", "*.*")],
        )
        if not rutas:
            return
        self._importar_rutas_audio(list(rutas))

    def _agregar_carpeta_local_ui(self):
        carpeta = filedialog.askdirectory(title="Elegir carpeta de música")
        if not carpeta:
            return
        rutas = escanear_carpeta_audio(carpeta)
        if not rutas:
            messagebox.showinfo("Sin archivos", "No se encontraron archivos de audio soportados en esa carpeta.")
            return
        self._importar_rutas_audio(rutas)

    def _importar_rutas_audio(self, rutas: List[str]):
        agregadas = 0
        ultima_idx: Optional[int] = None
        for ruta in rutas:
            titulo, artista = parsear_metadata_archivo(ruta)
            dur = obtener_duracion_archivo(ruta, default=210)
            existente = self.catalogo.buscar_titulo_exacto(titulo)
            if existente is not None:
                link = self.sync_manager.store.obtener_link(existente)
                link.local_path = ruta
                link.duracion_seg = dur
                cancion = existente
            else:
                # Evitar colisión de títulos duplicados agregando sufijo numérico
                titulo_unico = titulo
                n = 2
                while self.catalogo.buscar_titulo_exacto(titulo_unico) is not None:
                    titulo_unico = f"{titulo} ({n})"
                    n += 1
                cancion = Cancion(
                    id_cancion=self.catalogo.siguiente_id(),
                    titulo=titulo_unico,
                    artista=artista,
                    genero="local",
                    anio=2025,
                    popularidad=75,
                )
                self.catalogo.agregar_cancion(cancion)
                link = self.sync_manager.store.obtener_link(cancion)
                link.local_path = ruta
                link.duracion_seg = dur
                agregadas += 1
            if cancion in self.catalogo.listar():
                ultima_idx = self.catalogo.listar().index(cancion)
        self.sync_manager.store.guardar_links()
        self.filtro_var.set("Todas")
        self._refrescar_playlist()
        if agregadas > 0 and not self.audio_backend.disponible():
            messagebox.showinfo(
                "Motor de audio no detectado",
                "Tus archivos se agregaron a la lista.\n\n"
                "Para escuchar audio real con ecualizador en tu PC instalá mpv o ffmpeg:\n"
                "• Windows: winget install mpv\n"
                "• Linux:   sudo apt install mpv\n"
                "• macOS:   brew install mpv",
            )
        if ultima_idx is not None and len(rutas) == 1 and ultima_idx < len(self.playlist):
            self.play_track_at(ultima_idx)

    # ------------------------------------------------------------------
    # REPRODUCCIÓN, VOLUMEN Y EQ
    # ------------------------------------------------------------------
    def _duracion_actual(self) -> int:
        if not self.playlist:
            return 210
        c = self.playlist[self.current_index]
        return max(30, self.sync_manager.store.obtener_link(c).duracion_seg)

    def _mostrar_cancion(self, cancion: Cancion):
        if self.eq_plugin.aplicar_auto_por_genero(cancion.genero):
            self._sync_eq_ui_from_plugin()
        link = self.sync_manager.store.obtener_link(cancion)
        self._marquee_offset = 0
        self.lbl_track_title.configure(text=f"{self.current_index + 1:02d}. {cancion.titulo} — {cancion.artista}")
        self.lbl_track_sub.configure(
            text=f"{cancion.genero} • {cancion.anio} • Pop: {cancion.popularidad} • {link.etiqueta_corta()}"
        )
        self.lbl_duration.configure(text=f"/ {formatear_tiempo(link.duracion_seg)}")
        modo = "AUDIO LOCAL" if link.tiene_archivo_local() else f"WEB • {self.sync_manager.plataforma_activa.upper()}"
        self.lbl_meta_chips.configure(text=modo)
        self.lbl_clock.configure(text=formatear_tiempo(int(self.elapsed_sec)))
        self.listbox_playlist.selection_clear(0, "end")
        if 0 <= self.current_index < self.listbox_playlist.size():
            self.listbox_playlist.selection_set(self.current_index)
            self.listbox_playlist.see(self.current_index)

    def _iniciar_audio_real_si_aplica(self, cancion: Cancion, start_sec: float = 0.0):
        link = self.sync_manager.store.obtener_link(cancion)
        if link.tiene_archivo_local() and self.audio_backend.disponible():
            af = self.eq_plugin.construir_filtro_ffmpeg()
            self.audio_backend.reproducir_archivo(
                link.local_path,  # type: ignore[arg-type]
                volumen=self.volume.nivel_efectivo,
                af_filter=af,
                start_sec=start_sec,
            )
        else:
            self.audio_backend.detener()

    def _aplicar_eq_en_vivo_al_audio(self):
        if self.audio_backend.esta_reproduciendo():
            af = self.eq_plugin.construir_filtro_ffmpeg()
            if not self.audio_backend.set_filtro_eq(af) and self.playlist:
                link = self.sync_manager.store.obtener_link(self.playlist[self.current_index])
                if link.tiene_archivo_local() and self.audio_backend.herramienta == "ffplay":
                    self._iniciar_audio_real_si_aplica(self.playlist[self.current_index], start_sec=self.elapsed_sec)

    def play_track(self):
        if not self.playlist:
            return
        if self.paused:
            self.playing = True
            self.paused = False
            if self.audio_backend.esta_reproduciendo():
                if not self.audio_backend.set_pausa(False):
                    self._iniciar_audio_real_si_aplica(self.playlist[self.current_index], start_sec=self.elapsed_sec)
            else:
                self._iniciar_audio_real_si_aplica(self.playlist[self.current_index], start_sec=self.elapsed_sec)
            self._actualizar_estado_status()
            return
        self.play_track_at(self.current_index)

    def play_track_at(self, index: int):
        if not (0 <= index < len(self.playlist)):
            return
        self.current_index = index
        self.elapsed_sec = 0.0
        self.seek_slider.set(0)
        self.playing = True
        self.paused = False
        cancion = self.playlist[index]
        self._mostrar_cancion(cancion)
        self._iniciar_audio_real_si_aplica(cancion, start_sec=0.0)
        self._actualizar_estado_status()

    def pause_track(self):
        if self.playing:
            self.playing = False
            self.paused = True
            if self.audio_backend.esta_reproduciendo():
                if not self.audio_backend.set_pausa(True):
                    self.audio_backend.detener()
            self._actualizar_estado_status()

    def stop_track(self):
        self.playing = False
        self.paused = False
        self.elapsed_sec = 0.0
        self.audio_backend.detener()
        self.seek_slider.set(0)
        self.lbl_clock.configure(text="00:00")
        self._actualizar_estado_status()

    def next_track(self):
        if not self.playlist:
            return
        if self.shuffle and len(self.playlist) > 1:
            choices = [i for i in range(len(self.playlist)) if i != self.current_index]
            self.play_track_at(random.choice(choices))
        else:
            self.play_track_at((self.current_index + 1) % len(self.playlist))

    def prev_track(self):
        if not self.playlist:
            return
        self.play_track_at((self.current_index - 1) % len(self.playlist))

    def _toggle_shuffle(self):
        self.shuffle = not self.shuffle
        self.btn_shuffle.configure(relief="sunken" if self.shuffle else "raised")

    def _toggle_repeat(self):
        self.repeat = not self.repeat
        self.btn_repeat.configure(relief="sunken" if self.repeat else "raised")

    def _on_seek(self, pct: float):
        dur = self._duracion_actual()
        self.elapsed_sec = (pct / 100.0) * dur
        self.lbl_clock.configure(text=formatear_tiempo(int(self.elapsed_sec)))
        if self.playing and self.playlist and self.audio_backend.esta_reproduciendo():
            if not self.audio_backend.seek(self.elapsed_sec):
                self._iniciar_audio_real_si_aplica(self.playlist[self.current_index], start_sec=self.elapsed_sec)

    def _on_vol_slider(self, val: float):
        self.volume.set_nivel(int(round(val)))

    def _toggle_mute(self):
        self.volume.toggle_mute()

    def _on_volume_change(self, nivel: int, silenciado: bool):
        self.cfg.volumen = nivel
        self.cfg.silenciado = silenciado
        self.sync_manager.store.guardar_config()
        if self.audio_backend.esta_reproduciendo():
            self.audio_backend.set_volumen(self.volume.nivel_efectivo)
        self._actualizar_volumen_ui()

    def _actualizar_volumen_ui(self):
        eff = self.volume.nivel_efectivo
        self.vol_slider.set(self.volume.nivel)
        if self.volume.silenciado or eff == 0:
            self.btn_mute.configure(text="MUTE", relief="sunken")
        else:
            self.btn_mute.configure(text="VOL", relief="raised")
        self.lbl_vol.configure(text=f"{eff:3d}% ({self.volume.db_texto()})")

    def _toggle_eq_drawer(self):
        self.eq_open = not self.eq_open
        if self.eq_open:
            self.eq_drawer.pack(fill="x", pady=(4, 0), before=self.deck_frame)
            self._sync_eq_ui_from_plugin()
        else:
            self.eq_drawer.pack_forget()
        self._actualizar_boton_eq()

    def _actualizar_boton_eq(self):
        flecha = "▴" if self.eq_open else "▾"
        estado = "EQ ON" if self.eq_plugin.activo() else "EQ"
        self.btn_eq.configure(
            text=f"{estado} {flecha}",
            relief="sunken" if (self.eq_open or self.eq_plugin.activo()) else "raised",
        )

    def _toggle_eq_on(self):
        self.eq_plugin.set_activo(not self.eq_plugin.activo())
        self.eq_plugin.guardar_estado()
        self._aplicar_eq_en_vivo_al_audio()
        self._sync_eq_ui_from_plugin()

    def _toggle_eq_auto(self):
        self.eq_plugin.set_auto(not self.eq_plugin.auto)
        if self.eq_plugin.auto and self.playlist:
            self.eq_plugin.aplicar_auto_por_genero(self.playlist[self.current_index].genero)
        self.eq_plugin.guardar_estado()
        self._aplicar_eq_en_vivo_al_audio()
        self._sync_eq_ui_from_plugin()

    def _on_eq_preset_selected(self, _event=None):
        nombre = self.eq_preset_var.get()
        if self.eq_plugin.aplicar_preset(nombre):
            self.eq_plugin.guardar_estado()
            self._aplicar_eq_en_vivo_al_audio()
            self._sync_eq_ui_from_plugin()

    def _guardar_eq_preset_ui(self):
        nombre = simpledialog.askstring(
            "Guardar Preset EQ",
            "Nombre del preset personalizado:",
            parent=self,
        )
        if not nombre:
            return
        try:
            self.eq_plugin.guardar_preset_usuario(nombre)
            self.combo_eq_preset.configure(values=self.eq_plugin.listar_presets())
            self._sync_eq_ui_from_plugin()
        except ValueError as exc:
            messagebox.showwarning("Preset inválido", str(exc))

    def _borrar_eq_preset_ui(self):
        nombre = self.eq_preset_var.get()
        if not self.eq_plugin.es_preset_usuario(nombre):
            messagebox.showinfo("Preset protegido", "Solo se pueden borrar presets personalizados.")
            return
        self.eq_plugin.eliminar_preset_usuario(nombre)
        self.combo_eq_preset.configure(values=self.eq_plugin.listar_presets())
        self._sync_eq_ui_from_plugin()

    def _reset_eq_ui(self):
        self.eq_plugin.reset()
        self.eq_plugin.guardar_estado()
        self._aplicar_eq_en_vivo_al_audio()
        self._sync_eq_ui_from_plugin()

    def _on_preamp_change(self, valor: str):
        if self._eq_updating:
            return
        self.eq_plugin.set_preamp(float(valor))
        self.lbl_preamp_val.configure(text=f"{self.eq_plugin.preamp:+.1f}")
        self._aplicar_eq_en_vivo_al_audio()
        self._dibujar_curva_eq()

    def _on_eq_band_change(self, banda: str, valor: str):
        if self._eq_updating:
            return
        db = float(valor)
        self.eq_plugin.set_ganancia(banda, db)
        self._eq_val_labels[banda].configure(text=f"{db:+.0f}")
        self.eq_preset_var.set(self.eq_plugin.preset_actual)
        self._aplicar_eq_en_vivo_al_audio()
        self._dibujar_curva_eq()

    def _sync_eq_ui_from_plugin(self):
        self._eq_updating = True
        try:
            self.combo_eq_preset.configure(values=self.eq_plugin.listar_presets())
            self.eq_preset_var.set(self.eq_plugin.preset_actual)
            self.scale_preamp.set(self.eq_plugin.preamp)
            self.lbl_preamp_val.configure(text=f"{self.eq_plugin.preamp:+.1f}")
            ganancias = self.eq_plugin.obtener_ganancias()
            for banda, s in self._eq_sliders.items():
                val = ganancias.get(banda, 0.0)
                s.set(val)
                self._eq_val_labels[banda].configure(text=f"{val:+.0f}")
            resumen, _detalle = self.eq_plugin.construir_resumen()
            activo = self.eq_plugin.activo()
            self.btn_eq_on.configure(
                relief="sunken" if activo else "raised",
                bg=self.skin.btn_play_bg if activo else self.skin.btn_bg,
                fg=self.skin.btn_play_fg if activo else self.skin.btn_fg,
            )
            self.btn_eq_auto.configure(
                relief="sunken" if self.eq_plugin.auto else "raised",
                bg=self.skin.btn_play_bg if self.eq_plugin.auto else self.skin.btn_bg,
                fg=self.skin.btn_play_fg if self.eq_plugin.auto else self.skin.btn_fg,
            )
            self.lbl_eq_badge.configure(
                text=resumen,
                fg=self.skin.status_play if activo else self.skin.text_muted,
            )
            self._actualizar_boton_eq()
            self._dibujar_curva_eq()
        finally:
            self._eq_updating = False

    def _dibujar_curva_eq(self):
        c = self.eq_curve_canvas
        c.delete("all")
        w = max(c.winfo_width(), 160)
        h = max(c.winfo_height(), 40)
        pad_x, pad_y = 8, 5
        mid_y = h / 2.0

        # Líneas guía (+12 dB, 0 dB, -12 dB)
        c.create_line(pad_x, mid_y, w - pad_x, mid_y, fill=self.skin.lcd_dim, dash=(3, 3))
        c.create_text(pad_x + 2, pad_y + 4, text="+12", fill=self.skin.lcd_dim, font=("Courier", 6), anchor="w")
        c.create_text(pad_x + 2, h - pad_y - 4, text="-12", fill=self.skin.lcd_dim, font=("Courier", 6), anchor="w")

        curva = self.eq_plugin.curva_respuesta_db(puntos=40)
        coords: List[float] = []
        span_w = max(1.0, w - pad_x * 2)
        span_h = max(1.0, h - pad_y * 2)
        for i, db in enumerate(curva):
            x = pad_x + (i / max(1, len(curva) - 1)) * span_w
            norm = (12.0 - db) / 24.0
            y = pad_y + norm * span_h
            coords.extend([x, y])

        color_linea = self.skin.lcd_fg if self.eq_plugin.activo() else self.skin.lcd_dim
        if len(coords) >= 4:
            # Área sutil bajo la curva hasta 0 dB
            poly = [pad_x, mid_y] + coords + [w - pad_x, mid_y]
            c.create_polygon(poly, fill=self.skin.viz_bg, outline="")
            c.create_line(*coords, fill=color_linea, width=2, smooth=True)

        # Marcadores por banda
        vals = [self.eq_plugin.obtener_ganancias()[b] for b in self.eq_plugin.bandas()]
        for i, g in enumerate(vals):
            x = pad_x + (i / max(1, len(vals) - 1)) * span_w
            y = pad_y + ((12.0 - max(-12.0, min(12.0, g + (self.eq_plugin.preamp * 0.5 if self.eq_plugin.activo() else 0.0)))) / 24.0) * span_h
            c.create_oval(x - 2, y - 2, x + 2, y + 2, fill=self.skin.slider_thumb if self.eq_plugin.activo() else self.skin.lcd_dim, outline="")

    def _toggle_deck(self):
        self.deck_open = not self.deck_open
        if self.deck_open:
            self.deck_frame.pack(fill="both", expand=True, pady=(6, 0))
            self.btn_pl_toggle.configure(relief="raised")
        else:
            self.deck_frame.pack_forget()
            self.btn_pl_toggle.configure(relief="sunken")

    def _actualizar_estado_status(self):
        if self.playing:
            self.lbl_status.configure(text="▶ PLAY", fg=self.skin.status_play)
        elif self.paused:
            self.lbl_status.configure(text="❚❚ PAUSE", fg=self.skin.status_pause)
        else:
            self.lbl_status.configure(text="■ STOP", fg=self.skin.status_stop)

    # ------------------------------------------------------------------
    # ANALIZADOR DE ESPECTRO Y RELOJ (THREAD-SAFE VIA AFTER)
    # ------------------------------------------------------------------
    def _programar_tick(self):
        self._tick()
        self._tick_job = self.after(100, self._programar_tick)

    def _tick(self):
        if self.playing and not self.paused and self.playlist:
            dur = self._duracion_actual()
            self.elapsed_sec += 0.1
            if self.elapsed_sec >= dur:
                if self.repeat:
                    self.elapsed_sec = 0.0
                else:
                    self.next_track()
                    return
            pct = (self.elapsed_sec / dur) * 100.0
            if not self.seek_slider._dragging:
                self.seek_slider.set(pct)
            self.lbl_clock.configure(text=formatear_tiempo(int(self.elapsed_sec)))

            # Animar barras moduladas por el volumen efectivo y el EQ activo
            escala = max(0.12, self.volume.nivel_efectivo / 100.0)
            for i in range(self.NUM_BARRAS):
                curva = 1.0 - 0.35 * (i / max(1, self.NUM_BARRAS - 1))
                eq_mult = self.eq_plugin.factor_escala_banda(i, self.NUM_BARRAS)
                target = min(1.0, random.uniform(0.18, 1.0) * escala * curva * eq_mult)
                self._bar_levels[i] = 0.55 * self._bar_levels[i] + 0.45 * target
                if self._bar_levels[i] > self._bar_peaks[i]:
                    self._bar_peaks[i] = self._bar_levels[i]
                else:
                    self._bar_peaks[i] = max(0.05, self._bar_peaks[i] - 0.03)
        else:
            for i in range(self.NUM_BARRAS):
                self._bar_levels[i] = max(0.04, self._bar_levels[i] * 0.78)
                self._bar_peaks[i] = max(0.04, self._bar_peaks[i] - 0.025)
        self._dibujar_espectro()

    def _dibujar_espectro(self):
        c = self.viz_canvas
        c.delete("all")
        w = max(c.winfo_width(), 120)
        h = max(c.winfo_height(), 36)
        gap = 3
        pad = 4
        bar_w = max(3, (w - pad * 2 - gap * (self.NUM_BARRAS - 1)) / self.NUM_BARRAS)

        for i in range(self.NUM_BARRAS):
            lvl = max(0.03, min(1.0, self._bar_levels[i]))
            x0 = pad + i * (bar_w + gap)
            x1 = x0 + bar_w
            bar_h = int(lvl * (h - 6))
            y0 = h - 3 - bar_h
            y1 = h - 3
            col = color_barra_espectro(self.skin, lvl)
            c.create_rectangle(x0, y0, x1, y1, fill=col, outline="")

            # Peak hold dot
            py = h - 4 - int(min(1.0, self._bar_peaks[i]) * (h - 6))
            c.create_rectangle(x0, py, x1, py + 2, fill=self.skin.viz_peak, outline="")

    # ------------------------------------------------------------------
    # SPOTIFY ↔ YOUTUBE MUSIC SYNC & WEB LAUNCH
    # ------------------------------------------------------------------
    def _actualizar_badge_plataforma(self):
        p = self.sync_manager.plataforma_activa
        col_map = {
            "ambos": self.skin.sync_color,
            "spotify": self.skin.spotify_color,
            "youtube_music": self.skin.ytmusic_color,
            "local": self.skin.local_color,
        }
        lbl_map = {
            "ambos": "SYNC S+Y",
            "spotify": "SPOTIFY",
            "youtube_music": "YT MUSIC",
            "local": "LOCAL",
        }
        self.lbl_source_badge.configure(
            text=lbl_map.get(p, "SYNC"),
            bg=col_map.get(p, self.skin.sync_color),
            fg="#0b1014" if p != "youtube_music" else "#ffffff",
        )

    def _actualizar_estado_sync_ui(self):
        st = self.sync_manager.estado_proveedores()
        self.lbl_providers_status.configure(
            text=f"Spotify: {st['spotify']}  |  YouTube Music: {st['youtube_music']}"
        )
        self._actualizar_badge_plataforma()

    def _on_plataforma_changed(self):
        self.sync_manager.set_plataforma_activa(self.plat_var.get())
        self._actualizar_badge_plataforma()
        if self.playlist:
            self._mostrar_cancion(self.playlist[self.current_index])

    def _abrir_en_web(self, plataforma: Optional[str] = None):
        if not self.playlist:
            return
        cancion = self.playlist[self.current_index]
        resuelta, url = self.sync_manager.url_reproduccion(cancion, plataforma=plataforma)
        if not url:
            messagebox.showinfo("Modo Local", f"'{cancion.titulo}' está configurada como pista local.")
            return
        abrir_url_streaming(url)
        self._escribir_texto(
            self.txt_sync_report,
            f"Abriendo en {ETIQUETAS_PLATAFORMA.get(resuelta, resuelta)}:\n"
            f"• {cancion.titulo} — {cancion.artista}\n• {url}\n",
        )

    def _ejecutar_sync(self, direccion: str):
        reporte = self.sync_manager.sincronizar_catalogo(self.catalogo, direccion=direccion)
        self._escribir_texto(self.txt_sync_report, reporte.resumen_texto())
        self._refrescar_playlist()
        if self.playlist:
            self._mostrar_cancion(self.playlist[self.current_index])
        self._actualizar_estado_sync_ui()

    def _importar_playlist_ui(self):
        ruta = filedialog.askopenfilename(
            title="Importar playlist (JSON / CSV / M3U8)",
            filetypes=[("Playlists", "*.json *.csv *.m3u *.m3u8"), ("Todos", "*.*")],
        )
        if not ruta:
            return
        plat = self.sync_manager.plataforma_activa
        if plat not in ("spotify", "youtube_music"):
            plat = "spotify"
        tracks = self.sync_manager.importar_tracks_desde_archivo(ruta, plataforma_por_defecto=plat)
        reporte = self.sync_manager.sincronizar_tracks_externos(self.catalogo, tracks)
        self._escribir_texto(self.txt_sync_report, reporte.resumen_texto())
        self._refrescar_playlist()
        self.notebook.select(self.tab_sync)

    def _exportar_playlist_ui(self, formato: str):
        ext = ".m3u8" if formato == "m3u8" else ".json"
        ruta = filedialog.asksaveasfilename(
            title=f"Exportar playlist ({formato.upper()})",
            defaultextension=ext,
            filetypes=[(formato.upper(), f"*{ext}")],
        )
        if not ruta:
            return
        if formato == "m3u8":
            n = self.sync_manager.exportar_playlist_m3u8(self.catalogo, ruta)
        else:
            n = self.sync_manager.exportar_playlist_json(self.catalogo, ruta)
        messagebox.showinfo("Exportación completa", f"Se exportaron {n} canciones a:\n{ruta}")

    def _abrir_dialogo_apis(self):
        dlg = tk.Toplevel(self)
        dlg.title("Configuración opcional de APIs (Local)")
        dlg.geometry("430x270")
        dlg.configure(bg=self.skin.bg_chassis)
        dlg.transient(self)
        dlg.grab_set()

        info = tk.Label(
            dlg,
            text="Opcional: guardá tus claves localmente en datos/config_local.json\n"
                 "(también podés usar variables de entorno).\n"
                 "Sin claves funciona el modo Web / Importación.",
            font=("Courier", 8),
            bg=self.skin.bg_chassis,
            fg=self.skin.text_muted,
            justify="left",
        )
        info.pack(fill="x", padx=12, pady=(10, 6))

        campos = [
            ("Spotify Client ID:", "spotify_client_id", False),
            ("Spotify Client Secret:", "spotify_client_secret", True),
            ("YouTube Data API Key:", "ytmusic_api_key", True),
        ]
        vars_map: Dict[str, tk.StringVar] = {}
        for label, attr, secret in campos:
            tk.Label(dlg, text=label, font=("Courier", 9, "bold"), bg=self.skin.bg_chassis, fg=self.skin.text_fg, anchor="w").pack(fill="x", padx=12, pady=(4, 0))
            v = tk.StringVar(value=getattr(self.cfg, attr))
            vars_map[attr] = v
            tk.Entry(dlg, textvariable=v, show="*" if secret else "", font=("Courier", 9), bg=self.skin.list_bg, fg=self.skin.list_fg).pack(fill="x", padx=12, pady=(1, 2))

        def guardar():
            for attr, v in vars_map.items():
                setattr(self.cfg, attr, v.get().strip())
            self.sync_manager.store.guardar_config()
            self._actualizar_estado_sync_ui()
            dlg.destroy()

        tk.Button(
            dlg, text="Guardar", command=guardar,
            font=("Courier", 9, "bold"), bg=self.skin.btn_play_bg, fg=self.skin.btn_play_fg,
            padx=14, pady=4,
        ).pack(pady=10)

    # ------------------------------------------------------------------
    # BÚSQUEDA BST Y GRAFOS
    # ------------------------------------------------------------------
    def _on_autocomplete_key(self, _event=None):
        prefijo = self.entry_search.get().strip()
        self.listbox_search.delete(0, "end")
        if not prefijo:
            self._search_hits = []
            return
        self._search_hits = self.catalogo.autocompletar(prefijo, max_resultados=12)
        for c in self._search_hits:
            link = self.sync_manager.store.obtener_link(c)
            self.listbox_search.insert("end", f"{link.etiqueta_corta():<5} {c.titulo} — {c.artista} ({c.genero})")

    def _buscar_exacto_ui(self):
        titulo = self.entry_search.get().strip()
        self.listbox_search.delete(0, "end")
        if not titulo:
            return
        c = self.catalogo.buscar_titulo_exacto(titulo)
        if c is None:
            self._search_hits = []
            self.listbox_search.insert("end", f"Sin resultado exacto para '{titulo}'.")
        else:
            self._search_hits = [c]
            link = self.sync_manager.store.obtener_link(c)
            self.listbox_search.insert(
                "end", f"[EXACTO] {link.etiqueta_corta()} {c.titulo} — {c.artista} ({c.anio}, Pop: {c.popularidad})"
            )

    def _on_search_dblclick(self, _event=None):
        sel = self.listbox_search.curselection()
        if not sel or sel[0] >= len(self._search_hits):
            return
        objetivo = self._search_hits[int(sel[0])]
        # Asegurar filtro 'Todas' si no está visible en el filtro actual
        if objetivo not in self.playlist:
            self.filtro_var.set("Todas")
            self._refrescar_playlist()
        if objetivo in self.playlist:
            self.play_track_at(self.playlist.index(objetivo))

    def _calcular_dijkstra_ui(self):
        origen = self.combo_origen.get()
        destino = self.combo_destino.get()
        if not origen or not destino:
            return
        res = self.catalogo.camino_minimo_entre_artistas(origen, destino)
        if res is None:
            self._escribir_texto(self.txt_graph, f"Sin camino entre '{origen}' y '{destino}'.")
        else:
            camino, costo = res
            self._escribir_texto(
                self.txt_graph,
                f"Camino mínimo (Dijkstra)\nCosto: {costo:.2f} | Saltos: {len(camino) - 1}\n\n"
                + " -> ".join(camino)
                + "\n\n(Peso = 1 + diferencia de popularidad / 10)",
            )

    def _calcular_bfs_ui(self):
        origen = self.combo_origen.get()
        generos = self.catalogo.generos_disponibles()
        if not origen or not generos:
            return
        gen_orig = self.catalogo.generos_de_artista(origen)
        objetivo = next((g for g in generos if g not in gen_orig), generos[0])
        camino = self.catalogo.artista_mas_cercano_de_genero(origen, objetivo)
        if camino is None:
            self._escribir_texto(self.txt_graph, f"No se alcanza género '{objetivo}' desde '{origen}'.")
        else:
            self._escribir_texto(
                self.txt_graph,
                f"Artista de '{objetivo}' más cercano a '{origen}' (BFS)\n"
                f"Destino: {camino[-1]} ({len(camino) - 1} salto(s))\n\n"
                + " -> ".join(camino),
            )

    @staticmethod
    def _escribir_texto(widget: tk.Text, contenido: str):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("end", contenido)
        widget.configure(state="disabled")

    def _on_close(self):
        try:
            self.audio_backend.detener()
        except Exception:
            pass
        try:
            self.eq_plugin.guardar_estado()
        except Exception:
            pass
        if self._tick_job is not None:
            try:
                self.after_cancel(self._tick_job)
            except Exception:
                pass
        self.destroy()


if __name__ == "__main__":
    app = MusicTCNApp()
    app.mainloop()
