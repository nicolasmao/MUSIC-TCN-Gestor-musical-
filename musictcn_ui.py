"""
musictcn_ui.py
Interfaz gráfica de escritorio con estética retro estilo reproductor clásico para MUSICTCN.
Utiliza `customtkinter` y se conecta directamente con CatalogoMusical (v7).

Características:
- Ventana compacta oscura estilo MusicTCN retro.
- Display LED verde/ámbar con información de reproducción (Título, Artista, Género, Año, Popularidad).
- Botones de transporte estilizados: |< (Anterior), |> (Play), || (Pausa), [] (Stop), >| (Siguiente).
- Barra de progreso / seek bar animada o interactiva.
- Visualizador de frecuencias simulado / animado.
- Pestañas o secciones para:
  1) Catálogo completo / Cola de reproducción con selección de tema.
  2) Búsqueda y Autocompletado utilizando el árbol BST.
  3) Recomendaciones y Conexiones de Artistas usando Grafos (BFS y Dijkstra).
"""

import os
import random
import threading
import time
import customtkinter as ctk

from gestor_musica_v7 import CatalogoMusical
from modelos import Cancion

# Configuración inicial de customtkinter
ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("dark-blue")

# Rutas de datos relativas al archivo actual
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RUTA_DATOS = os.path.join(BASE_DIR, "datos", "canciones_v7.json")
RUTA_CATEGORIAS = os.path.join(BASE_DIR, "datos", "categorias.json")


class MusicTCNApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("MUSICTCN - MusicTCN Edition (v7)")
        self.geometry("540x580")
        self.resizable(False, False)

        # Cargar catálogo musical
        self.catalogo = CatalogoMusical()
        try:
            self.catalogo.cargar_desde_json(RUTA_DATOS)
        except Exception as e:
            print(f"Error cargando datos: {e}")

        try:
            self.catalogo.cargar_categorias_desde_json(RUTA_CATEGORIAS)
        except Exception:
            pass

        self.playlist = self.catalogo.listar()
        self.current_index = 0
        self.playing = False
        self.paused = False
        self.song_progress = 0
        self.song_duration = 100  # duración ficticia en segundos para la barra

        self._crear_interfaz()
        self._iniciar_hilo_visualizador()

        if self.playlist:
            self._actualizar_display_cancion(self.playlist[0])

    def _crear_interfaz(self):
        # Frame principal estilo MusicTCN Main Window
        main_frame = ctk.CTkFrame(self, fg_color="#1e1e1e", corner_radius=6, border_width=2, border_color="#333333")
        main_frame.pack(fill="both", expand=True, padx=8, pady=8)

        # --- TÍTULO / CABECERA RETRO ---
        header_frame = ctk.CTkFrame(main_frame, fg_color="#121212", height=30, corner_radius=4)
        header_frame.pack(fill="x", padx=6, pady=6)
        
        lbl_title = ctk.CTkLabel(header_frame, text="⚡ MUSICTCN PLAYER v1.0", font=("Consolas", 13, "bold"), text_color="#00ff66")
        lbl_title.pack(side="left", padx=10)

        lbl_status = ctk.CTkLabel(header_frame, text="[STOPPED]", font=("Consolas", 11, "bold"), text_color="#ffaa00")
        self.lbl_status = lbl_status
        lbl_status.pack(side="right", padx=10)

        # --- DISPLAY LED (Pantalla verde/ámbar) ---
        display_frame = ctk.CTkFrame(main_frame, fg_color="#0b130b", corner_radius=4, border_width=1, border_color="#00aa44")
        display_frame.pack(fill="x", padx=6, pady=4)

        self.lbl_led_main = ctk.CTkLabel(
            display_frame, 
            text="01. [Sin reproducción]", 
            font=("Consolas", 14, "bold"), 
            text_color="#00ff66",
            anchor="w"
        )
        self.lbl_led_main.pack(fill="x", padx=8, pady=(6, 2))

        self.lbl_led_sub = ctk.CTkLabel(
            display_frame, 
            text="Artista: --- | Género: --- | Año: ---- | Pop: --", 
            font=("Consolas", 11), 
            text_color="#00bb44",
            anchor="w"
        )
        self.lbl_led_sub.pack(fill="x", padx=8, pady=(0, 6))

        # --- VISUALIZADOR DE FRECUENCIAS ANIMADO ---
        viz_frame = ctk.CTkFrame(main_frame, fg_color="#050805", height=45, corner_radius=4)
        viz_frame.pack(fill="x", padx=6, pady=4)
        viz_frame.pack_propagate(False)

        self.canvas_bars = []
        bars_container = ctk.CTkFrame(viz_frame, fg_color="transparent")
        bars_container.pack(expand=True, pady=4)

        for _ in range(18):
            bar = ctk.CTkProgressBar(bars_container, orientation="vertical", width=8, height=30, progress_color="#00ff66")
            bar.set(0.2)
            bar.pack(side="left", padx=2)
            self.canvas_bars.append(bar)

        # --- BARRA DE PROGRESO / SEEK ---
        progress_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        progress_frame.pack(fill="x", padx=8, pady=4)

        self.slider_progress = ctk.CTkSlider(progress_frame, from_=0, to=100, number_of_steps=100, progress_color="#00aa44", button_color="#00ff66", button_hover_color="#00cc55")
        self.slider_progress.set(0)
        self.slider_progress.pack(fill="x", pady=2)

        # --- BOTONES DE TRANSPORTE (MusicTCN style) ---
        trans_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        trans_frame.pack(fill="x", padx=6, pady=6)

        btn_style = {"font": ("Consolas", 12, "bold"), "width": 60, "height": 28, "fg_color": "#2c2c2c", "hover_color": "#3f3f3f"}

        self.btn_prev = ctk.CTkButton(trans_frame, text="|<", command=self.prev_track, **btn_style)
        self.btn_prev.pack(side="left", padx=2)

        # Fix: Using dictionary unpacking to override fg_color and hover_color safely
        self.btn_play = ctk.CTkButton(trans_frame, text="|>", command=self.play_track, **{**btn_style, "fg_color": "#1b4d2b", "hover_color": "#246b3c"})
        self.btn_play.pack(side="left", padx=2)

        self.btn_pause = ctk.CTkButton(trans_frame, text="||", command=self.pause_track, **btn_style)
        self.btn_pause.pack(side="left", padx=2)

        self.btn_stop = ctk.CTkButton(trans_frame, text="[]", command=self.stop_track, **btn_style)
        self.btn_stop.pack(side="left", padx=2)

        self.btn_next = ctk.CTkButton(trans_frame, text=">|", command=self.next_track, **btn_style)
        self.btn_next.pack(side="left", padx=2)

        self.lbl_time = ctk.CTkLabel(trans_frame, text=" 00:00 / 03:30", font=("Consolas", 12, "bold"), text_color="#00ff66")
        self.lbl_time.pack(side="right", padx=10)

        # --- PESTAÑAS FUNCIONALES (Playlist, Búsqueda Árbol, Recomendaciones Grafo) ---
        self.tabview = ctk.CTkTabview(main_frame, fg_color="#151515", segmented_button_fg_color="#222222", segmented_button_selected_color="#1b4d2b")
        self.tabview.pack(fill="both", expand=True, padx=6, pady=6)

        self.tab_playlist = self.tabview.add("Playlist / Catálogo")
        self.tab_search = self.tabview.add("Búsqueda & Árbol")
        self.tab_graph = self.tabview.add("Grafos & Dijkstra")

        self._configurar_pestana_playlist()
        self._configurar_pestana_busqueda()
        self._configurar_pestana_grafo()

    # ==========================================
    # PESTAÑA 1: PLAYLIST / CATÁLOGO
    # ==========================================
    def _configurar_pestana_playlist(self):
        lbl = ctk.CTkLabel(self.tab_playlist, text="Cola de Reproducción / Catálogo Completo:", font=("Consolas", 11, "bold"))
        lbl.pack(anchor="w", padx=4, pady=2)

        self.playlist_box = ctk.CTkTextbox(self.tab_playlist, font=("Consolas", 11), height=140, fg_color="#0f0f0f", text_color="#cccccc")
        self.playlist_box.pack(fill="both", expand=True, padx=2, pady=2)
        self.playlist_box.configure(state="disabled")

        btn_frame = ctk.CTkFrame(self.tab_playlist, fg_color="transparent")
        btn_frame.pack(fill="x", pady=4)

        btn_load_all = ctk.CTkButton(btn_frame, text="Cargar Todo", font=("Consolas", 11), command=self.refrescar_playlist_ui, width=110)
        btn_load_all.pack(side="left", padx=2)

        btn_play_selected = ctk.CTkButton(btn_frame, text="Reproducir Elegido", font=("Consolas", 11), fg_color="#1b4d2b", hover_color="#246b3c", command=self.reproducir_desde_texto, width=130)
        btn_play_selected.pack(side="left", padx=2)

        self.refrescar_playlist_ui()

    def refrescar_playlist_ui(self):
        self.playlist = self.catalogo.listar()
        self.playlist_box.configure(state="normal")
        self.playlist_box.delete("1.0", "end")
        for i, c in enumerate(self.playlist, 1):
            linea = f"{i:02d}. {c.titulo} - {c.artista} ({c.genero}) [Pop: {c.popularidad}]\n"
            self.playlist_box.insert("end", linea)
        self.playlist_box.configure(state="disabled")

    def reproducir_desde_texto(self):
        try:
            # Obtener línea seleccionada o primera si no hay selección clara
            try:
                sel = self.playlist_box.get("sel.first", "sel.last").strip()
                idx_str = sel.split(".")[0]
                idx = int(idx_str) - 1
                if 0 <= idx < len(self.playlist):
                    self.current_index = idx
                    self.play_track_at(self.current_index)
            except Exception:
                # Si no hay selección estricta, reproducir la actual o la primera
                if self.playlist:
                    self.play_track_at(self.current_index)
        except Exception as e:
            print(f"Error reproduciendo: {e}")

    # ==========================================
    # PESTAÑA 2: BÚSQUEDA & ÁRBOL (BST)
    # ==========================================
    def _configurar_pestana_busqueda(self):
        lbl_info = ctk.CTkLabel(self.tab_search, 
                                text="Búsqueda exacta O(log n) y Autocompletar con Árbol BST:", font=("Consolas", 11, "bold"))
        lbl_info.pack(anchor="w", padx=4, pady=2)

        search_frame = ctk.CTkFrame(self.tab_search, fg_color="transparent")
        search_frame.pack(fill="x", pady=4)

        self.entry_search = ctk.CTkEntry(search_frame, placeholder_text="Escribí título o prefijo...", font=("Consolas", 11), width=240)
        self.entry_search.pack(side="left", padx=2)
        self.entry_search.bind("<KeyRelease>", self._on_autocomplete_key)

        btn_exact = ctk.CTkButton(search_frame, text="Buscar Exacto", font=("Consolas", 11), width=100, command=self.buscar_titulo_exacto_ui)
        btn_exact.pack(side="left", padx=2)

        btn_auto = ctk.CTkButton(search_frame, text="Autocompletar", font=("Consolas", 11), width=110, command=self.autocompletar_ui)
        btn_auto.pack(side="left", padx=2)

        self.search_results_box = ctk.CTkTextbox(self.tab_search, font=("Consolas", 11), height=120, fg_color="#0f0f0f", text_color="#00ff66")
        self.search_results_box.pack(fill="both", expand=True, padx=2, pady=2)
        self.search_results_box.configure(state="disabled")

    def _on_autocomplete_key(self, event=None):
        prefijo = self.entry_search.get().strip()
        if not prefijo:
            return
        sugerencias = self.catalogo.autocompletar(prefijo, max_resultados=8)
        self.search_results_box.configure(state="normal")
        self.search_results_box.delete("1.0", "end")
        self.search_results_box.insert("end", f"--- Autocompletar sugerencias para '{prefijo}' ---\n")
        if not sugerencias:
            self.search_results_box.insert("end", "Sin sugerencias.\n")
        else:
            for s in sugerencias:
                self.search_results_box.insert("end", f"• {s.titulo} - {s.artista} ({s.genero})\n")
        self.search_results_box.configure(state="disabled")

    def buscar_titulo_exacto_ui(self):
        titulo = self.entry_search.get().strip()
        if not titulo:
            return
        cancion = self.catalogo.buscar_titulo_exacto(titulo)
        self.search_results_box.configure(state="normal")
        self.search_results_box.delete("1.0", "end")
        if cancion is None:
            self.search_results_box.insert("end", f"No se encontró ninguna canción con título exacto: '{titulo}'\n")
        else:
            self.search_results_box.insert("end", f"[RESULTADO EXACTO ENCONTRADO O(log n)]\n")
            self.search_results_box.insert(
                "end", 
                f"ID: {cancion.id}\nTítulo: {cancion.titulo}\nArtista: {cancion.artista}\n"
                f"Género: {cancion.genero}\nAño: {cancion.anio}\nPopularidad: {cancion.popularidad}\n"
            )
            ruta = self.catalogo.ruta_categoria_de(cancion)
            if ruta:
                self.search_results_box.insert("end", f"Categoría: {ruta}\n")
        self.search_results_box.configure(state="disabled")

    def autocompletar_ui(self):
        self._on_autocomplete_key()

    # ==========================================
    # PESTAÑA 3: GRAFOS & DIJKSTRA
    # ==========================================
    def _configurar_pestana_grafo(self):
        lbl = ctk.CTkLabel(self.tab_graph, text="Recomendaciones y Conexiones de Artistas (Grafos, BFS y Dijkstra):", font=("Consolas", 11, "bold"))
        lbl.pack(anchor="w", padx=4, pady=2)

        ctrl_frame = ctk.CTkFrame(self.tab_graph, fg_color="transparent")
        ctrl_frame.pack(fill="x", pady=2)

        artistas = self.catalogo.artistas()
        self.combo_origen = ctk.CTkComboBox(ctrl_frame, values=artistas if artistas else ["Sin artistas"], font=("Consolas", 11), width=150)
        self.combo_origen.pack(side="left", padx=2)
        if artistas:
            self.combo_origen.set(artistas[0])

        self.combo_destino = ctk.CTkComboBox(ctrl_frame, values=artistas if artistas else ["Sin artistas"], font=("Consolas", 11), width=150)
        self.combo_destino.pack(side="left", padx=2)
        if len(artistas) > 1:
            self.combo_destino.set(artistas[1])

        btn_dijkstra = ctk.CTkButton(ctrl_frame, text="Dijkstra", font=("Consolas", 11), fg_color="#1b4d2b", hover_color="#246b3c", width=80, command=self.calcular_dijkstra_ui)
        btn_dijkstra.pack(side="left", padx=2)

        btn_bfs = ctk.CTkButton(ctrl_frame, text="BFS Género", font=("Consolas", 11), width=90, command=self.calcular_bfs_ui)
        btn_bfs.pack(side="left", padx=2)

        self.graph_results_box = ctk.CTkTextbox(self.tab_graph, font=("Consolas", 11), height=115, fg_color="#0f0f0f", text_color="#00ff66")
        self.graph_results_box.pack(fill="both", expand=True, padx=2, pady=2)
        self.graph_results_box.configure(state="disabled")

    def calcular_dijkstra_ui(self):
        origen = self.combo_origen.get()
        destino = self.combo_destino.get()
        if not origen or not destino:
            return
        
        resultado = self.catalogo.camino_minimo_entre_artistas(origen, destino)
        self.graph_results_box.configure(state="normal")
        self.graph_results_box.delete("1.0", "end")
        if resultado is None:
            self.graph_results_box.insert("end", f"No hay camino entre '{origen}' y '{destino}' (grupos separados).\n")
        else:
            camino, costo = resultado
            self.graph_results_box.insert("end", f"Camino mínimo ponderado (Dijkstra):\n")
            self.graph_results_box.insert("end", f"Costo total: {costo:.2f} | Saltos: {len(camino) - 1}\n")
            self.graph_results_box.insert("end", " -> ".join(camino) + "\n")
            self.graph_results_box.insert("end", "(Peso = 1 + diferencia popularidad / 10)\n")
        self.graph_results_box.configure(state="disabled")

    def calcular_bfs_ui(self):
        origen = self.combo_origen.get()
        generos = self.catalogo.generos_disponibles()
        if not origen or not generos:
            return
        # Elegir un género diferente al del origen si es posible
        generos_origen = self.catalogo.generos_de_artista(origen)
        genero_objetivo = next((g for g in generos if g not in generos_origen), generos[0])

        camino = self.catalogo.artista_mas_cercano_de_genero(origen, genero_objetivo)
        self.graph_results_box.configure(state="normal")
        self.graph_results_box.delete("1.0", "end")
        if camino is None:
            self.graph_results_box.insert("end", f"Desde '{origen}' no se alcanza ningún artista de género '{genero_objetivo}'.\n")
        else:
            destino = camino[-1]
            self.graph_results_box.insert("end", f"Artista de '{genero_objetivo}' más cercano a '{origen}' (BFS):\n")
            self.graph_results_box.insert("end", f"Destino: {destino} ({len(camino) - 1} salto(s))\n")
            self.graph_results_box.insert("end", " -> ".join(camino) + "\n")
        self.graph_results_box.configure(state="disabled")

    # ==========================================
    # CONTROLES DE REPRODUCCIÓN & VISUALIZADOR
    # ==========================================
    def play_track(self):
        self.playing = True
        self.paused = False
        self.lbl_status.configure(text="[PLAYING]", text_color="#00ff66")
        if self.playlist:
            self.play_track_at(self.current_index)

    def pause_track(self):
        if self.playing:
            self.playing = False
            self.paused = True
            self.lbl_status.configure(text="[PAUSED]", text_color="#ffaa00")

    def stop_track(self):
        self.playing = False
        self.paused = False
        self.lbl_status.configure(text="[STOPPED]", text_color="#ffaa00")
        self.slider_progress.set(0)

    def next_track(self):
        if not self.playlist:
            return
        self.current_index = (self.current_index + 1) % len(self.playlist)
        self.play_track_at(self.current_index)

    def prev_track(self):
        if not self.playlist:
            return
        self.current_index = (self.current_index - 1) % len(self.playlist)
        self.play_track_at(self.current_index)

    def play_track_at(self, index: int):
        if 0 <= index < len(self.playlist):
            self.current_index = index
            cancion = self.playlist[index]
            self._actualizar_display_cancion(cancion)
            self.playing = True
            self.paused = False
            self.lbl_status.configure(text="[PLAYING]", text_color="#00ff66")

    def _actualizar_display_cancion(self, cancion: Cancion):
        self.lbl_led_main.configure(text=f"{self.current_index + 1:02d}. {cancion.titulo} - {cancion.artista}")
        self.lbl_led_sub.configure(text=f"Género: {cancion.genero} | Año: {cancion.anio} | Pop: {cancion.popularidad}")
        self.slider_progress.set(0)

    def _iniciar_hilo_visualizador(self):
        def actualizar():
            while True:
                if self.playing and not self.paused:
                    # Animar barras de frecuencias aleatoriamente
                    for bar in self.canvas_bars:
                        val = random.uniform(0.15, 0.95)
                        bar.set(val)
                    
                    # Avanzar barra de progreso
                    val_actual = self.slider_progress.get()
                    if val_actual >= 100:
                        self.next_track()
                    else:
                        self.slider_progress.set(val_actual + 2)
                else:
                    # Bajar barras a cero si está pausado o detenido
                    for bar in self.canvas_bars:
                        bar.set(0.05)
                time.sleep(0.1)

        hilo = threading.Thread(target=actualizar, daemon=True)
        hilo.start()


if __name__ == "__main__":
    app = MusicTCNApp()
    app.mainloop()
