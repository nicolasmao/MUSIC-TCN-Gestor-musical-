"""
themes.py
Sistema de máscaras (skins) estilo Winamp para MUSICTCN.

Incluye 4 máscaras listas para usar y cambiar en vivo desde la interfaz:
  - classic   : Winamp Classic '98 (chasis gris carbón, LCD verde fósforo)
  - obsidian  : Obsidian Gold (negro mate de estudio, VU dorado/ámbar)
  - synthwave : Cyber Synthwave (índigo profundo, neón magenta y cian)
  - arctic    : Arctic Silver (aluminio cepillado claro, LED azul hielo)

También permite registrar o cargar máscaras personalizadas desde JSON.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, asdict
from typing import Dict, List, Tuple


@dataclass(frozen=True)
class WinampSkin:
    """Define todos los colores y rasgos visuales de una máscara Winamp."""

    id: str
    nombre: str
    descripcion: str
    # Chasis / bordes 3D biselados
    bg_outer: str
    bg_chassis: str
    bg_panel: str
    bg_header: str
    border_light: str
    border_dark: str
    border_accent: str
    # Display LCD / LED
    lcd_bg: str
    lcd_fg: str
    lcd_sub: str
    lcd_dim: str
    lcd_border: str
    # Analizador de espectro (de bajo a pico)
    viz_bg: str
    viz_low: str
    viz_mid: str
    viz_high: str
    viz_peak: str
    # Botones y controles
    btn_bg: str
    btn_fg: str
    btn_active_bg: str
    btn_active_fg: str
    btn_play_bg: str
    btn_play_fg: str
    # Sliders (progreso y volumen)
    slider_track: str
    slider_fill: str
    slider_thumb: str
    # Listas, inputs y texto general
    text_fg: str
    text_muted: str
    list_bg: str
    list_fg: str
    list_sel_bg: str
    list_sel_fg: str
    # Badges de plataforma
    spotify_color: str
    ytmusic_color: str
    local_color: str
    sync_color: str
    # Estado
    status_play: str
    status_pause: str
    status_stop: str

    def to_dict(self) -> dict:
        return asdict(self)


SKINS: Dict[str, WinampSkin] = {
    "classic": WinampSkin(
        id="classic",
        nombre="Winamp Classic '98",
        descripcion="Chasis gris carbón biselado con display LCD verde fósforo clásico.",
        bg_outer="#191b1f",
        bg_chassis="#2b2e35",
        bg_panel="#202329",
        bg_header="#1d2b4f",
        border_light="#545a66",
        border_dark="#111317",
        border_accent="#3d5a99",
        lcd_bg="#070e07",
        lcd_fg="#00ff55",
        lcd_sub="#55dd88",
        lcd_dim="#1e5c31",
        lcd_border="#00aa44",
        viz_bg="#050805",
        viz_low="#00cc44",
        viz_mid="#b8e600",
        viz_high="#ffaa00",
        viz_peak="#ff3322",
        btn_bg="#363a44",
        btn_fg="#e6e9ef",
        btn_active_bg="#4a5160",
        btn_active_fg="#ffffff",
        btn_play_bg="#1d5c32",
        btn_play_fg="#aaffcc",
        slider_track="#14161a",
        slider_fill="#00cc55",
        slider_thumb="#f2d04e",
        text_fg="#e5e7eb",
        text_muted="#9aa3b2",
        list_bg="#0a0f0a",
        list_fg="#44ee77",
        list_sel_bg="#1e4d2d",
        list_sel_fg="#ffffff",
        spotify_color="#1db954",
        ytmusic_color="#ff4e45",
        local_color="#f2d04e",
        sync_color="#38bdf8",
        status_play="#00ff55",
        status_pause="#f2d04e",
        status_stop="#ff6b6b",
    ),
    "obsidian": WinampSkin(
        id="obsidian",
        nombre="Obsidian Gold",
        descripcion="Negro mate de estudio con indicadores VU en oro y ámbar cálido.",
        bg_outer="#0a0a0b",
        bg_chassis="#161619",
        bg_panel="#111114",
        bg_header="#211b10",
        border_light="#3d3527",
        border_dark="#050506",
        border_accent="#c99326",
        lcd_bg="#0d0b06",
        lcd_fg="#f5c542",
        lcd_sub="#c89d3c",
        lcd_dim="#5c471b",
        lcd_border="#99701d",
        viz_bg="#080705",
        viz_low="#b88418",
        viz_mid="#f0b429",
        viz_high="#ff8800",
        viz_peak="#ff4422",
        btn_bg="#232227",
        btn_fg="#ede8dc",
        btn_active_bg="#353129",
        btn_active_fg="#f5c542",
        btn_play_bg="#7a5912",
        btn_play_fg="#fff5cc",
        slider_track="#0c0c0e",
        slider_fill="#f0b429",
        slider_thumb="#ffe08a",
        text_fg="#f1ece1",
        text_muted="#a39b8b",
        list_bg="#0e0d0b",
        list_fg="#e6c87a",
        list_sel_bg="#4a3812",
        list_sel_fg="#fff8e1",
        spotify_color="#22c55e",
        ytmusic_color="#f87171",
        local_color="#f5c542",
        sync_color="#fbbf24",
        status_play="#f5c542",
        status_pause="#ff9933",
        status_stop="#ef4444",
    ),
    "synthwave": WinampSkin(
        id="synthwave",
        nombre="Cyber Synthwave",
        descripcion="Estética retro-futurista índigo con neón magenta y cian eléctrico.",
        bg_outer="#0e091c",
        bg_chassis="#1b1233",
        bg_panel="#140d27",
        bg_header="#2b124d",
        border_light="#5d3891",
        border_dark="#090514",
        border_accent="#ff3ea5",
        lcd_bg="#0c061f",
        lcd_fg="#00f5d4",
        lcd_sub="#ff77c8",
        lcd_dim="#3b2663",
        lcd_border="#ff3ea5",
        viz_bg="#070414",
        viz_low="#00f5d4",
        viz_mid="#9b5de5",
        viz_high="#ff3ea5",
        viz_peak="#fee440",
        btn_bg="#281a4a",
        btn_fg="#f5ecff",
        btn_active_bg="#3e2470",
        btn_active_fg="#00f5d4",
        btn_play_bg="#b82575",
        btn_play_fg="#ffffff",
        slider_track="#100921",
        slider_fill="#ff3ea5",
        slider_thumb="#00f5d4",
        text_fg="#f4efff",
        text_muted="#b6a4d6",
        list_bg="#0e0820",
        list_fg="#7fffe9",
        list_sel_bg="#5b2278",
        list_sel_fg="#ffffff",
        spotify_color="#00f59b",
        ytmusic_color="#ff4d7d",
        local_color="#fee440",
        sync_color="#00bbf9",
        status_play="#00f5d4",
        status_pause="#fee440",
        status_stop="#ff3ea5",
    ),
    "arctic": WinampSkin(
        id="arctic",
        nombre="Arctic Silver",
        descripcion="Aluminio cepillado claro estilo Winamp Modern con LED azul hielo.",
        bg_outer="#b8c1cf",
        bg_chassis="#d6dce6",
        bg_panel="#e4e8ef",
        bg_header="#334155",
        border_light="#f8fafc",
        border_dark="#8592a6",
        border_accent="#0284c7",
        lcd_bg="#121c29",
        lcd_fg="#38bdf8",
        lcd_sub="#93c5fd",
        lcd_dim="#2d4a66",
        lcd_border="#0284c7",
        viz_bg="#0d1520",
        viz_low="#0ea5e9",
        viz_mid="#38bdf8",
        viz_high="#6366f1",
        viz_peak="#f43f5e",
        btn_bg="#cbd5e1",
        btn_fg="#0f172a",
        btn_active_bg="#e2e8f0",
        btn_active_fg="#0369a1",
        btn_play_bg="#0284c7",
        btn_play_fg="#ffffff",
        slider_track="#94a3b8",
        slider_fill="#0284c7",
        slider_thumb="#0f172a",
        text_fg="#0f172a",
        text_muted="#475569",
        list_bg="#f8fafc",
        list_fg="#0f172a",
        list_sel_bg="#0284c7",
        list_sel_fg="#ffffff",
        spotify_color="#15803d",
        ytmusic_color="#dc2626",
        local_color="#b45309",
        sync_color="#0369a1",
        status_play="#38bdf8",
        status_pause="#fbbf24",
        status_stop="#fb7185",
    ),
}

DEFAULT_SKIN_ID = "classic"


def listar_skins() -> List[WinampSkin]:
    """Devuelve todas las máscaras disponibles en orden estable."""
    return list(SKINS.values())


def obtener_skin(skin_id: str) -> WinampSkin:
    """Obtiene una máscara por ID; si no existe, devuelve la clásica."""
    return SKINS.get(skin_id, SKINS[DEFAULT_SKIN_ID])


def obtener_skin_por_nombre(nombre: str) -> WinampSkin:
    """Obtiene una máscara por su nombre visible."""
    for skin in SKINS.values():
        if skin.nombre.lower() == nombre.strip().lower():
            return skin
    return SKINS[DEFAULT_SKIN_ID]


def color_barra_espectro(skin: WinampSkin, nivel: float) -> str:
    """Elige el color del analizador según la altura relativa (0.0 a 1.0)."""
    if nivel >= 0.88:
        return skin.viz_peak
    if nivel >= 0.66:
        return skin.viz_high
    if nivel >= 0.36:
        return skin.viz_mid
    return skin.viz_low


def cargar_skins_personalizadas(ruta_json: str) -> Tuple[int, List[str]]:
    """
    Carga máscaras adicionales definidas por el usuario desde un archivo JSON
    (lista de objetos con los mismos campos que WinampSkin).
    Devuelve (cantidad_cargadas, errores).
    """
    if not os.path.exists(ruta_json):
        return 0, []
    errores: List[str] = []
    cargadas = 0
    campos = set(WinampSkin.__dataclass_fields__.keys())
    try:
        with open(ruta_json, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            return 0, ["El archivo de máscaras debe ser una lista JSON."]
        for idx, item in enumerate(data):
            if not isinstance(item, dict):
                errores.append(f"Entrada #{idx + 1} no es un objeto JSON.")
                continue
            faltantes = sorted(campos - set(item.keys()))
            if faltantes:
                errores.append(f"Skin #{idx + 1} incompleta, faltan: {', '.join(faltantes)}")
                continue
            skin = WinampSkin(**{k: str(item[k]) for k in campos})
            SKINS[skin.id] = skin
            cargadas += 1
    except Exception as exc:
        errores.append(str(exc))
    return cargadas, errores
