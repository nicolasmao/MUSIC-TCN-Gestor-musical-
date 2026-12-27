"""
test_packaging_and_local_audio.py
Pruebas unitarias para rutas PyInstaller, importación/reproducción de audio local
y empaquetado de escritorio.
"""
import os
import tempfile
import unittest

import app_paths
import build_executable
from audio_plugins import (
    LocalAudioBackend,
    escanear_carpeta_audio,
    parsear_metadata_archivo,
)
from streaming_sync import TrackLink


class TestAppPathsAndPackaging(unittest.TestCase):
    def test_resource_path_en_desarrollo(self):
        ruta = app_paths.resource_path("datos", "canciones_v7.json")
        self.assertTrue(os.path.exists(ruta))

    def test_user_data_path_en_desarrollo(self):
        ruta = app_paths.user_data_path("config_local.json")
        self.assertTrue(ruta.endswith(os.path.join("datos", "config_local.json")))

    def test_build_executable_comando_valido(self):
        cmd = build_executable.construir_comando_pyinstaller()
        self.assertIn("--onefile", cmd)
        self.assertIn("--windowed", cmd)
        self.assertIn("musictcn_ui.py", cmd)
        self.assertTrue(any("canciones_v7.json" in part for part in cmd))


class TestLocalAudioHelpers(unittest.TestCase):
    def test_parsear_metadata_archivo(self):
        self.assertEqual(
            parsear_metadata_archivo("/musica/01 - Soda Stereo - De Música Ligera.mp3"),
            ("De Música Ligera", "Soda Stereo"),
        )
        self.assertEqual(
            parsear_metadata_archivo("/musica/Daft Punk - One More Time.flac"),
            ("One More Time", "Daft Punk"),
        )
        self.assertEqual(
            parsear_metadata_archivo("/musica/grabacion_demo.wav"),
            ("grabacion_demo", "Archivo Local"),
        )

    def test_escanear_carpeta_audio(self):
        with tempfile.TemporaryDirectory() as td:
            sub = os.path.join(td, "rock")
            os.makedirs(sub)
            for name in ("a.mp3", "b.flac", "readme.txt"):
                with open(os.path.join(sub, name), "wb") as f:
                    f.write(b"data")
            encontrados = escanear_carpeta_audio(td)
            self.assertEqual(len(encontrados), 2)
            self.assertTrue(all(r.endswith((".mp3", ".flac")) for r in encontrados))

    def test_local_audio_backend_comandos(self):
        b = LocalAudioBackend()
        b.herramienta = "mpv"
        cmd_mpv = b.construir_comando(
            "/tmp/song.mp3", volumen=80, af_filter="volume=-1.0dB", start_sec=12.5, ipc_path="/tmp/s.sock"
        )
        self.assertIn("--volume=80", cmd_mpv)
        self.assertIn("--start=12.5", cmd_mpv)
        self.assertIn("--af=lavfi=[volume=-1.0dB]", cmd_mpv)
        self.assertIn("--input-ipc-server=/tmp/s.sock", cmd_mpv)

        b.herramienta = "ffplay"
        cmd_ff = b.construir_comando("/tmp/song.mp3", volumen=60, af_filter="equalizer=f=60:width_type=o:width=1.0:g=4.0", start_sec=5.0)
        self.assertIn("-volume", cmd_ff)
        self.assertIn("60", cmd_ff)
        self.assertIn("-af", cmd_ff)
        self.assertIn("-ss", cmd_ff)

    def test_track_link_local_path_serializacion(self):
        with tempfile.NamedTemporaryFile(suffix=".mp3") as tmp:
            link = TrackLink(cancion_id=99, titulo="Mi Tema", artista="Yo", local_path=tmp.name)
            self.assertTrue(link.tiene_archivo_local())
            self.assertEqual(link.etiqueta_corta(), "[AUD]")
            data = link.to_dict()
            reloaded = TrackLink.from_dict(data)
            self.assertEqual(reloaded.local_path, tmp.name)


if __name__ == "__main__":
    unittest.main()
