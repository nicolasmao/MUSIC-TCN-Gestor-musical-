"""
test_sync_and_themes.py
Pruebas unitarias para los nuevos módulos de MUSICTCN:
- themes.py (4 máscaras Winamp y carga de skins JSON personalizadas)
- streaming_sync.py (matching difuso, SyncStore, SyncManager, JSON/CSV/M3U8)
- audio_plugins.py (VolumeController, contrato EqualizerPluginBase, PluginRegistry)
- musictcn_ui.py (helpers sin requerir servidor gráfico)
"""
import json
import os
import tempfile
import unittest

from audio_plugins import (
    BypassEqualizerSlot,
    EqualizerPluginBase,
    PluginRegistry,
    VolumeController,
)
from gestor_musica_v7 import CatalogoMusical
from modelos import Cancion
from musictcn_ui import formatear_tiempo
from streaming_sync import (
    ExternalTrack,
    SyncManager,
    SyncStore,
    normalizar_texto,
    similitud_cancion,
)
from themes import (
    SKINS,
    WinampSkin,
    cargar_skins_personalizadas,
    color_barra_espectro,
    listar_skins,
    obtener_skin,
    obtener_skin_por_nombre,
)


class TestThemes(unittest.TestCase):
    def test_cuatro_mascaras_base(self):
        skins = listar_skins()
        self.assertGreaterEqual(len(skins), 4)
        ids = {s.id for s in skins}
        for requerido in ("classic", "obsidian", "synthwave", "arctic"):
            self.assertIn(requerido, ids)

    def test_obtener_skin_fallback(self):
        self.assertEqual(obtener_skin("inexistente").id, "classic")
        self.assertEqual(obtener_skin_por_nombre("Cyber Synthwave").id, "synthwave")

    def test_color_espectro_por_nivel(self):
        skin = obtener_skin("classic")
        self.assertEqual(color_barra_espectro(skin, 0.2), skin.viz_low)
        self.assertEqual(color_barra_espectro(skin, 0.5), skin.viz_mid)
        self.assertEqual(color_barra_espectro(skin, 0.75), skin.viz_high)
        self.assertEqual(color_barra_espectro(skin, 0.95), skin.viz_peak)

    def test_cargar_skin_personalizada_json(self):
        base = obtener_skin("classic").to_dict()
        base["id"] = "test_neon"
        base["nombre"] = "Test Neon"
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tmp:
            json.dump([base], tmp)
            ruta = tmp.name
        try:
            n, errs = cargar_skins_personalizadas(ruta)
            self.assertEqual(n, 1)
            self.assertEqual(errs, [])
            self.assertIsInstance(obtener_skin("test_neon"), WinampSkin)
        finally:
            os.remove(ruta)
            SKINS.pop("test_neon", None)


class TestStreamingSync(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.links_path = os.path.join(self.tmpdir.name, "sync_links.json")
        self.cfg_path = os.path.join(self.tmpdir.name, "config_local.json")
        self.store = SyncStore(links_path=self.links_path, config_path=self.cfg_path)
        self.mgr = SyncManager(store=self.store)
        self.catalogo = CatalogoMusical()
        self.catalogo.cargar_desde_lista(
            [
                Cancion(1, "De Música Ligera", "Soda Stereo", "rock", 1990, 92),
                Cancion(2, "Dynamite", "BTS", "k-pop", 2020, 95),
            ]
        )

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_normalizar_y_similitud(self):
        self.assertEqual(
            normalizar_texto("De Música Ligera (Remastered 2007)"),
            "de musica ligera",
        )
        score = similitud_cancion(
            "De Música Ligera", "Soda Stereo",
            "De Musica Ligera (Official Audio)", "Soda Stereo",
        )
        self.assertGreaterEqual(score, 0.95)

    def test_plataforma_activa_persistencia(self):
        self.mgr.set_plataforma_activa("youtube_music")
        reloaded = SyncStore(links_path=self.links_path, config_path=self.cfg_path)
        self.assertEqual(reloaded.config.plataforma_preferida, "youtube_music")

    def test_plataforma_invalida_falla(self):
        with self.assertRaises(ValueError):
            self.mgr.set_plataforma_activa("napster")

    def test_sincronizar_tracks_externos_vincula_y_agrega(self):
        externos = [
            ExternalTrack(
                titulo="De Musica Ligera (Remaster)",
                artista="Soda Stereo",
                plataforma="spotify",
                track_id="sp123",
                url="https://open.spotify.com/track/sp123",
            ),
            ExternalTrack(
                titulo="De Música Ligera",
                artista="Soda Stereo",
                plataforma="youtube_music",
                track_id="yt456",
                url="https://music.youtube.com/watch?v=yt456",
            ),
            ExternalTrack(
                titulo="Blinding Lights",
                artista="The Weeknd",
                plataforma="spotify",
                track_id="sp999",
                url="https://open.spotify.com/track/sp999",
                genero="pop",
                anio=2020,
                popularidad=97,
            ),
        ]
        reporte = self.mgr.sincronizar_tracks_externos(self.catalogo, externos)
        self.assertEqual(len(reporte.vinculadas), 2)
        self.assertEqual(len(reporte.agregadas), 1)

        soda = self.catalogo.buscar_titulo_exacto("De Música Ligera")
        link_soda = self.store.obtener_link(soda)
        self.assertEqual(link_soda.origen, "ambos")
        self.assertEqual(link_soda.etiqueta_corta(), "[S+Y]")

        plat, url = self.mgr.url_reproduccion(soda, plataforma="youtube_music")
        self.assertEqual(plat, "youtube_music")
        self.assertEqual(url, "https://music.youtube.com/watch?v=yt456")

        # Verificar persistencia en disco
        reloaded = SyncStore(links_path=self.links_path, config_path=self.cfg_path)
        self.assertEqual(reloaded.links[soda.id].spotify_id, "sp123")
        self.assertEqual(reloaded.links[soda.id].ytmusic_id, "yt456")

    def test_sincronizar_catalogo_genera_enlaces_web(self):
        reporte = self.mgr.sincronizar_catalogo(self.catalogo, direccion="ambos")
        self.assertEqual(len(reporte.vinculadas), 2)
        c1 = self.catalogo.listar()[0]
        plat_sp, url_sp = self.mgr.url_reproduccion(c1, plataforma="spotify")
        plat_yt, url_yt = self.mgr.url_reproduccion(c1, plataforma="youtube_music")
        self.assertEqual(plat_sp, "spotify")
        self.assertIn("open.spotify.com", url_sp)
        self.assertEqual(plat_yt, "youtube_music")
        self.assertIn("music.youtube.com", url_yt)

    def test_exportar_e_importar_json_y_m3u8(self):
        self.mgr.sincronizar_catalogo(self.catalogo, direccion="ambos")
        ruta_json = os.path.join(self.tmpdir.name, "pl.json")
        ruta_m3u8 = os.path.join(self.tmpdir.name, "pl.m3u8")

        self.assertEqual(self.mgr.exportar_playlist_json(self.catalogo, ruta_json), 2)
        self.assertEqual(self.mgr.exportar_playlist_m3u8(self.catalogo, ruta_m3u8, "spotify"), 2)

        tracks_j = self.mgr.importar_tracks_desde_archivo(ruta_json)
        self.assertEqual(len(tracks_j), 4)  # 2 canciones * 2 plataformas

        tracks_m = self.mgr.importar_tracks_desde_archivo(ruta_m3u8)
        self.assertEqual(len(tracks_m), 2)
        self.assertEqual(tracks_m[0].plataforma, "spotify")


class TestAudioAndPlugins(unittest.TestCase):
    def test_volume_controller_bounds_y_mute(self):
        eventos = []
        vol = VolumeController(nivel_inicial=60)
        vol.agregar_listener(lambda n, m: eventos.append((n, m)))

        vol.set_nivel(150)
        self.assertEqual(vol.nivel, 100)
        self.assertEqual(vol.db_texto(), "0.0 dB")

        vol.set_nivel(50)
        self.assertEqual(vol.toggle_mute(), True)
        self.assertEqual(vol.nivel_efectivo, 0)
        self.assertEqual(vol.db_texto(), "-∞ dB")

        self.assertEqual(vol.toggle_mute(), False)
        self.assertEqual(vol.nivel_efectivo, 50)
        self.assertGreaterEqual(len(eventos), 4)

    def test_plugin_registry_permite_futuro_ecualizador(self):
        registry = PluginRegistry()
        self.assertIsInstance(registry.obtener_activo(), BypassEqualizerSlot)

        class DummyEQ(EqualizerPluginBase):
            plugin_id = "dummy_10band"
            nombre = "Dummy EQ"
            version = "1.0"

            def __init__(self):
                self._g = {"60 Hz": 0.0}
                self._on = False

            def bandas(self):
                return list(self._g.keys())

            def set_ganancia(self, banda, db):
                self._g[banda] = db

            def obtener_ganancias(self):
                return dict(self._g)

            def activo(self):
                return self._on

            def set_activo(self, habilitado):
                self._on = habilitado

        eq = DummyEQ()
        registry.registrar(eq, activar=True)
        registry.obtener_activo().set_ganancia("60 Hz", 4.5)
        registry.obtener_activo().set_activo(True)
        self.assertTrue(registry.obtener_activo().activo())
        self.assertEqual(registry.obtener_activo().obtener_ganancias()["60 Hz"], 4.5)

    def test_formatear_tiempo(self):
        self.assertEqual(formatear_tiempo(0), "00:00")
        self.assertEqual(formatear_tiempo(125), "02:05")
        self.assertEqual(formatear_tiempo(-3), "00:00")


if __name__ == "__main__":
    unittest.main()
