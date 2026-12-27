"""
test_equalizer_plugin.py
Pruebas unitarias para el plugin de ecualizador gráfico de 10 bandas (equalizer_plugin.py).
"""
import os
import tempfile
import unittest

from audio_plugins import BANDAS_EQ_ESTANDAR, PluginRegistry
from equalizer_plugin import PRESETS_BASE, WinampEqualizerPlugin


class TestWinampEqualizerPlugin(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.ruta_eq = os.path.join(self.tmpdir.name, "eq_presets.json")
        self.eq = WinampEqualizerPlugin(ruta_estado=self.ruta_eq)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_bandas_y_registro(self):
        self.assertEqual(self.eq.bandas(), list(BANDAS_EQ_ESTANDAR))
        reg = PluginRegistry()
        reg.registrar(self.eq, activar=True)
        self.assertIs(reg.obtener_activo(), self.eq)

    def test_limites_ganancia_y_preamp(self):
        self.eq.set_ganancia("60 Hz", 99.0)
        self.assertEqual(self.eq.obtener_ganancias()["60 Hz"], 12.0)
        self.eq.set_ganancia("16 kHz", -50.0)
        self.assertEqual(self.eq.obtener_ganancias()["16 kHz"], -12.0)
        self.eq.set_preamp(20.0)
        self.assertEqual(self.eq.preamp, 12.0)
        self.eq.set_preamp(-18.0)
        self.assertEqual(self.eq.preamp, -12.0)
        with self.assertRaises(ValueError):
            self.eq.set_ganancia("999 Hz", 2.0)

    def test_presets_base_y_custom_persistencia(self):
        for nombre in ("Flat", "Rock", "Pop", "Bass Boost", "Jazz"):
            self.assertIn(nombre, PRESETS_BASE)
        self.assertTrue(self.eq.aplicar_preset("Rock"))
        self.assertEqual(self.eq.preset_actual, "Rock")
        self.assertGreater(self.eq.obtener_ganancias()["60 Hz"], 0)

        self.eq.set_ganancia("1 kHz", 3.5)
        self.assertEqual(self.eq.preset_actual, "Custom")
        self.eq.guardar_preset_usuario("Mi Mezcla")
        self.eq.set_activo(True)
        self.eq.set_auto(True)
        self.eq.guardar_estado()

        # Recargar desde disco
        eq2 = WinampEqualizerPlugin(ruta_estado=self.ruta_eq)
        self.assertTrue(eq2.activo())
        self.assertTrue(eq2.auto)
        self.assertEqual(eq2.preset_actual, "Mi Mezcla")
        self.assertTrue(eq2.es_preset_usuario("Mi Mezcla"))
        self.assertEqual(eq2.obtener_ganancias()["1 kHz"], 3.5)

        # No permite sobrescribir presets base
        with self.assertRaises(ValueError):
            eq2.guardar_preset_usuario("Rock")

        self.assertTrue(eq2.eliminar_preset_usuario("Mi Mezcla"))
        self.assertFalse(eq2.es_preset_usuario("Mi Mezcla"))

    def test_auto_por_genero(self):
        self.eq.set_auto(False)
        self.assertIsNone(self.eq.aplicar_auto_por_genero("rock"))
        self.eq.set_auto(True)
        self.assertEqual(self.eq.aplicar_auto_por_genero("rock"), "Rock")
        self.assertEqual(self.eq.preset_actual, "Rock")
        self.assertEqual(self.eq.aplicar_auto_por_genero("rap"), "Hip-Hop")

    def test_curva_y_escala_espectro(self):
        self.eq.aplicar_preset("Bass Boost")
        self.eq.set_activo(False)
        self.assertEqual(self.eq.factor_escala_banda(0, 24), 1.0)
        self.eq.set_activo(True)
        self.assertGreater(self.eq.factor_escala_banda(0, 24), 1.0)
        curva = self.eq.curva_respuesta_db(puntos=30)
        self.assertEqual(len(curva), 30)
        self.assertTrue(all(-12.0 <= v <= 12.0 for v in curva))

    def test_construir_filtro_ffmpeg(self):
        self.eq.aplicar_preset("Flat")
        self.eq.set_activo(True)
        self.assertEqual(self.eq.construir_filtro_ffmpeg(), "")

        self.eq.aplicar_preset("Rock")
        self.eq.set_activo(False)
        self.assertEqual(self.eq.construir_filtro_ffmpeg(), "")

        self.eq.set_activo(True)
        filtro = self.eq.construir_filtro_ffmpeg()
        self.assertIn("volume=-1.0dB", filtro)
        self.assertIn("equalizer=f=60:", filtro)
        self.assertIn("equalizer=f=16000:", filtro)


if __name__ == "__main__":
    unittest.main()
