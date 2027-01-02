# -*- coding: utf-8 -*-
"""
Created on Tue Nov 24 09:05:34 2026

@author: Arh
"""

# MANOLO

import flet as ft
import yt_dlp
import threading
import os
import flet_audio as fta
import flet_permission_handler as fph
import flet_notifications as ftn  
import asyncio
import math
import operator
import shutil
import subprocess
from array import array
import urllib.parse
import urllib.request
import ssl
import time
import re
import json
import random
import hashlib
import base64
import secrets

deno_bin = os.path.join(os.path.expanduser("~"), ".deno", "bin")
if os.path.isdir(deno_bin) and deno_bin not in os.environ.get("PATH", ""):
    os.environ["PATH"] = deno_bin + os.pathsep + os.environ.get("PATH", "")



try:
    import certifi
    os.environ["SSL_CERT_FILE"] = certifi.where()
    os.environ["REQUESTS_CA_BUNDLE"] = certifi.where()
except Exception:
    pass
# Validación TLS del sistema habilitada; no desactivar certificados.


try:
    import flet_video as ftv
except ImportError:
    ftv = None


from concurrent.futures import ThreadPoolExecutor

# Límites conservadores para evitar saturar red, CPU y almacenamiento en móviles.
MAX_HILOS_DESCARGA = max(1, min(3, os.cpu_count() or 2))
MAX_DESCARGAS_FRAGMENTOS = 3

HILOS_PREFERIDOS = [MAX_HILOS_DESCARGA]

def limitar_hilos_descarga(valor=None):
    try:
        solicitado = int(valor or HILOS_PREFERIDOS[0])
    except (TypeError, ValueError):
        solicitado = MAX_HILOS_DESCARGA
    return max(1, min(MAX_HILOS_DESCARGA, solicitado))

try:
    import spaces

    @spaces.GPU
    def _dummy_gpu():
        return None
except Exception:
    pass


def main(page: ft.Page):
    page.title = "AR Player"
    page.vertical_alignment = ft.MainAxisAlignment.CENTER
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = "#121212"
    page.theme = page.dark_theme = ft.Theme(color_scheme_seed="#81C8A0")
    page.padding = 0
    
    if page.web and os.environ.get("SPACE_ID"):
        sid = re.sub(r"[^a-zA-Z0-9_-]", "", str(getattr(page, "session_id", "") or secrets.token_hex(8)))
        raiz_sesion = os.path.join(raiz_assets, "sesiones", sid)
        os.makedirs(raiz_sesion, exist_ok=True)
    else:
        raiz_sesion = raiz_assets

    

    permisos = fph.PermissionHandler()
    prefs = ft.SharedPreferences()

    class _LoggerSilencioso:
        def debug(self, msg): pass
        def warning(self, msg): pass
        def error(self, msg): pass

    # clientes_yt_orden = [
        # ['android_sdkless', 'default'],
        # ['android_sdkless', 'web'],
    # ]
    
    # clientes_yt_orden = [
        # ['ios'],
        # ['android'],
        # ['mweb', 'web_safari'],
    # ]
    clientes_yt_orden = [
        ['default'],          # los que yt-dlp mantiene al día
        ['android_vr'],
        ['tv'],
        ['ios'],
        ['android'],
        ['web'],
    ]






    ultima_caratula_cache = (None, None)
    titulo_stream_actual = None
    caratula_stream_actual = None
    tarea_notif_pendiente = None

    ultimo_clic_notif = 0.0
    ultimo_guardado_pos = 0.0
    ultima_notif_progreso = 0.0


    async def guardar_estado_reproduccion(pos_ms=None):
        if 0 <= indice_actual < len(canciones_locales):
            await prefs.set("ultima_carpeta", ruta_actual)
            await prefs.set("ultima_cancion", canciones_locales[indice_actual])
            if pos_ms is not None:
                await prefs.set("ultima_posicion_ms", int(pos_ms))


    async def manejar_cierre_notificacion():
        limpiar_temporales_stream()
        try:
            await notificaciones.cancel(1001)
        except Exception:
            pass
        try:
            if video_player:
                await video_player.pause()
            elif audio_player:
                await audio_player.pause()
        except Exception:
            pass
        try:
            await page.window.close()
        except Exception:
            pass
        os._exit(0)

    async def manejar_accion_notificacion(e: ftn.NotificationActionEvent):
        nonlocal ultimo_clic_notif
        ahora = time.monotonic()
        if ahora - ultimo_clic_notif < 0.15:
            return
        ultimo_clic_notif = ahora

        if e.action_id == "prev":
            page.run_task(anterior_cancion, None)
        elif e.action_id == "play_pause":
            page.run_task(toggle_play_pause, None)
        elif e.action_id == "next":
            page.run_task(siguiente_cancion, None)
        elif e.action_id == "close":
            page.run_task(manejar_cierre_notificacion)

    notificaciones = ftn.Notifications(on_action=manejar_accion_notificacion)


    page.services.append(notificaciones) if hasattr(page, "services") else page.overlay.append(notificaciones)


    async def _enviar_notificacion_async(titulo, ruta_caratula, reproduciendo):
        nonlocal ultima_caratula_cache
        

        texto_boton = "   ❚❚   " if reproduciendo else "   ▶   "
        large_icon = None

        if ruta_caratula and os.path.isfile(ruta_caratula):
            if ultima_caratula_cache[0] == ruta_caratula:
                large_icon = ultima_caratula_cache[1]
            else:
                try:
                    loop = asyncio.get_running_loop()
                    data = await loop.run_in_executor(None, lambda: open(ruta_caratula, "rb").read())
                    large_icon = ftn.AndroidBytesBitmap(data=data)
                    ultima_caratula_cache = (ruta_caratula, large_icon)
                except Exception:
                    large_icon = None

        try:
            await asyncio.wait_for(
                notificaciones.show(
                    id=1001,
                    title=titulo,
                    body="Reproduciendo" if reproduciendo else "En pausa",
                    actions=[
                        ftn.NotificationAction(
                            id="prev",
                            title=" ◀◀ ",
                            cancel_notification=False,
                            foreground=False,
                            require_authentication=False,
                        ),
                        ftn.NotificationAction(
                            id="play_pause",
                            title=texto_boton,
                            cancel_notification=False,
                            foreground=False,
                            require_authentication=False,
                        ),
                        ftn.NotificationAction(
                            id="next",
                            title=" ▶▶ ",
                            cancel_notification=False,
                            foreground=False,
                            require_authentication=False,
                        ),
                        ftn.NotificationAction(
                            id="close",
                            title=" ✕ ",
                            cancel_notification=True,
                            foreground=False,
                            require_authentication=False,
                        ),
                    ],

                    options=ftn.NotificationOptions(
                        android=ftn.AndroidOptions(
                            ongoing=True,
                            auto_cancel=False,
                            silent=True,
                            only_alert_once=True,
                            large_icon=large_icon,
                            category=ftn.AndroidCategory.TRANSPORT,
                            visibility=ftn.AndroidVisibility.PUBLIC,
                        )

                    ),

                ),
                timeout=1.5,
            )
        except Exception:
            pass

    async def actualizar_notificacion_bloqueo(titulo_custom=None, caratula_custom=None):
        nonlocal tarea_notif_pendiente, titulo_stream_actual, caratula_stream_actual
        if titulo_custom:
            titulo_stream_actual = titulo_custom
            caratula_stream_actual = caratula_custom

        if 0 <= indice_actual < len(canciones_locales):
            nombre_archivo = canciones_locales[indice_actual]
            titulo = os.path.splitext(nombre_archivo)[0]
            ruta_caratula = obtener_caratula(nombre_archivo)
        elif titulo_stream_actual:
            titulo = titulo_stream_actual
            ruta_caratula = caratula_stream_actual
        else:
            return

        if tarea_notif_pendiente and not tarea_notif_pendiente.done():
            try:
                await tarea_notif_pendiente
            except Exception:
                pass

        tarea_notif_pendiente = page.run_task(
            _enviar_notificacion_async, titulo, ruta_caratula, esta_reproduciendo
        )





    
    page.services.append(permisos) if hasattr(page, "services") else page.overlay.append(permisos)

    raiz_storage = "/storage/emulated/0" if os.path.exists("/storage/emulated/0") else os.path.abspath(".")
    ruta_actual = os.path.join(raiz_storage, "Download") if os.path.exists("/storage/emulated/0") else os.path.join(raiz_sesion, "musica")
    os.makedirs(ruta_actual, exist_ok=True)


    def formatear_ruta_corta(ruta):
        partes = [p for p in os.path.normpath(ruta).split(os.sep) if p]
        return os.sep.join(partes[-2:]) if len(partes) >= 2 else ruta

    lbl_ruta_actual = ft.Text(formatear_ruta_corta(ruta_actual), size=12, color=ft.Colors.GREY_400, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS, expand=True)


    def establecer_carpeta(nueva_ruta):
        nonlocal ruta_actual, indice_actual, playlist_local_cargada
        if os.path.isdir(nueva_ruta):
            ruta_actual = nueva_ruta
            indice_actual = -1
            playlist_local_cargada = False
            if video_player:
                video_player.playlist = []
                if not app_en_segundo_plano:
                    video_player.update()
            lbl_ruta_actual.value = formatear_ruta_corta(ruta_actual)
            page.run_task(prefs.set, "ultima_carpeta", nueva_ruta)
            try:
                with open(ruta_ultima, "w", encoding="utf-8") as fh:
                    fh.write(nueva_ruta)
            except OSError:
                pass
            
            escanear_canciones()
            status_text.value = f"Carpeta: {os.path.basename(ruta_actual)}"
        else:
            status_text.value = "No se pudo acceder a la carpeta."
        page.update()




    ruta_ultima = os.path.join(raiz_sesion, ".ultima_carpeta.txt")

    def _explorar_carpetas(inicio):
        dlg = None

        def _cerrar():
            dlg.open = False
            page.update()

        def _ir(ruta):
            try:
                subs = sorted((x.name for x in os.scandir(ruta) if x.is_dir() and not x.name.startswith(".")), key=str.lower)
            except OSError:
                _aviso("No tengo acceso a esa carpeta")
                return
            campo.value = ruta
            lista.controls = [ft.TextButton("⬆ Subir", on_click=lambda e: _ir(os.path.dirname(ruta)))]
            lista.controls += [ft.TextButton(f"📁 {n}", on_click=lambda e, x=n: _ir(os.path.join(ruta, x))) for n in subs]
            page.update()

        def _usar(e):
            ruta = (campo.value or "").strip().strip('"')
            if not os.path.isdir(ruta):
                _aviso("Esa carpeta no existe")
                return
            _cerrar()
            establecer_carpeta(ruta)

        campo = ft.TextField(label="Ruta (puedes pegarla y pulsar Enter)", on_submit=lambda e: _ir(campo.value.strip().strip('"')))
        lista = ft.ListView(height=260, width=320)
        dlg = ft.AlertDialog(
            title=ft.Text("Elegir carpeta"),
            content=ft.Column([campo, lista], tight=True),
            actions=[ft.TextButton("Usar esta carpeta", on_click=_usar), ft.TextButton("Cancelar", on_click=lambda e: _cerrar())],
        )
        page.show_dialog(dlg)
        _ir(inicio if os.path.isdir(inicio) else os.path.expanduser("~"))

    async def abrir_selector_carpeta(e=None):
        if page.web:
            if os.environ.get("SPACE_ID"):
                _aviso("En el servidor público no se pueden explorar carpetas")
            else:
                _explorar_carpetas(os.path.expanduser("~"))
            return
        try:
            await permisos.request(fph.Permission.MANAGE_EXTERNAL_STORAGE)
            await permisos.request(fph.Permission.AUDIO)
            await permisos.request(fph.Permission.STORAGE)
        except Exception:
            pass
        ruta_elegida = await file_picker.get_directory_path(dialog_title="Selecciona carpeta de música")
        if ruta_elegida:
            establecer_carpeta(ruta_elegida)


    file_picker = ft.FilePicker()
    page.services.append(file_picker) if hasattr(page, "services") else page.overlay.append(file_picker)


    canciones_locales = []
    indice_actual = -1
    esta_reproduciendo = False
    pausado_por_usuario = False
    arrastrando_slider = False


    lbl_cancion_actual = ft.Text("Ninguna canción", weight=ft.FontWeight.BOLD, size=14, color=ft.Colors.WHITE, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
    lbl_tiempo = ft.Text("00:00 / 00:00", size=11, color=ft.Colors.GREY_400)
    barra_carga_stream = ft.ProgressBar(height=2, color="#81C8A0", bgcolor=ft.Colors.TRANSPARENT, visible=False)
    slider_progreso = ft.Slider(
        min=0,
        max=100,
        value=0,
        active_color="#81C8A0",
        inactive_color=ft.Colors.GREY_800,
        thumb_color=ft.Colors.WHITE,
        expand=True,
    )
    btn_play_pause = ft.IconButton(
        icon=ft.Icons.PLAY_CIRCLE_FILLED_ROUNDED,
        icon_size=44,
        icon_color=ft.Colors.WHITE,
    )

    
    
    lista_canciones_ui = ft.ListView(expand=True, spacing=4, item_extent=56)

    def formatear_tiempo(ms):
        if not ms or ms < 0:
            return "00:00"
        s = int(ms // 1000)
        return f"{s // 60:02d}:{s % 60:02d}"

    async def on_position_changed(e: fta.AudioPositionChangeEvent):
        nonlocal ultimo_guardado_pos, ignorar_estados_hasta
        if e.control is not audio_player:
            return

        if lbl_tiempo.value == "EN DIRECTO":
            if panel_lyrics_abierto and lineas_lrc_actuales and inicio_lyrics_radio_ms > 0:
                pos_estimada_ms = int((time.monotonic() * 1000.0) - inicio_lyrics_radio_ms)
                actualizar_resaltado_lyrics(pos_estimada_ms)
            return

        pos_ms = e.position.in_milliseconds if hasattr(e.position, "in_milliseconds") else int(e.position or 0)
        pos_ms = max(0, pos_ms)
        _anotar_posicion(pos_ms)
        if not arrastrando_slider and slider_progreso.max > 1000:
            slider_progreso.value = min(pos_ms, slider_progreso.max)
            lbl_tiempo.value = f"{formatear_tiempo(pos_ms)} / {formatear_tiempo(slider_progreso.max)}"

            _comprobar_transicion_global(pos_ms)
            # if (
                # modo_video_yt
                # and esta_reproduciendo
                # and not cambiando_pista
                # and not en_transicion_global
                # and time.monotonic() >= ignorar_estados_hasta
                # and pos_ms > 5000
                # and pos_ms >= (slider_progreso.max - 500)
            # ):

                # ignorar_estados_hasta = time.monotonic() + 2.5
                # page.run_task(siguiente_cancion, None, True)

            ahora = time.monotonic()
            if esta_reproduciendo and (ahora - ultimo_guardado_pos) >= 3.0:
                ultimo_guardado_pos = ahora
                page.run_task(guardar_estado_reproduccion, pos_ms)
            if panel_lyrics_abierto and lineas_lrc_actuales:
                actualizar_resaltado_lyrics(pos_ms)
            if not app_en_segundo_plano:
                try:
                    slider_progreso.update()
                    lbl_tiempo.update()
                    if tabs.selected_index == 6:
                        slider_progreso_coche.max = slider_progreso.max
                        slider_progreso_coche.value = slider_progreso.value
                        lbl_tiempo_coche.value = lbl_tiempo.value
                        slider_progreso_coche.update()
                        lbl_tiempo_coche.update()
                except Exception:
                    pass




    
    async def on_duration_changed(e: fta.AudioDurationChangeEvent):
        _aplicar_ganancia(ganancia_fade)
        if e.control is not audio_player:
            return
        dur_ms = e.duration.in_milliseconds if hasattr(e.duration, "in_milliseconds") else int(e.duration or 0)
        # Los streams por trozos anuncian solo el primer tramo: manda el dato de YouTube
        if duracion_fijada_ms > 0:
            return
        if dur_ms > 0:
            slider_progreso.max = dur_ms
            lbl_tiempo.value = f"{formatear_tiempo(slider_progreso.value)} / {formatear_tiempo(dur_ms)}"
            if not app_en_segundo_plano:
                page.update()
       

    cambiando_pista = False
    ignorar_estados_hasta = 0.0
    duracion_fijada_ms = 0       # duración real conocida del streaming
    ganancia_fade = 1.0          # amplitud 0..1 (fundidos y temporizador)
    cambio_por_fundido = False   # True mientras el fundido cambia de pista

    ajustes = {"volumen": 1.0, "pausa_auriculares": True, "precarga": True,
               "coche_inicio": False, "hilos": MAX_HILOS_DESCARGA}

    def _ruta_ajustes():
        return os.path.join(os.path.dirname(ruta_ultima), "ajustes_ar.json")

    def _guardar_ajustes():
        try:
            with open(_ruta_ajustes(), "w", encoding="utf-8") as fh:
                json.dump(ajustes, fh)
        except Exception:
            pass

    def _volumen_usuario():
        return 0.0 if silenciado else ajustes["volumen"]

    def _aplicar_ganancia(amp):
        nonlocal ganancia_fade
        ganancia_fade = max(0.0, min(1.0, float(amp)))
        try:
            if video_player:
                # El volumen de mpv es cúbico: se compensa con la raíz cúbica
                video_player.volume = round(100.0 * (ganancia_fade * _volumen_usuario()) ** (1.0 / 3.0), 1)
                video_player.update()
            elif audio_player:
                audio_player.volume = round(ganancia_fade * _volumen_usuario(), 3)
                audio_player.update()
        except Exception:
            pass

    async def on_state_changed(e: fta.AudioStateChangeEvent):
        nonlocal esta_reproduciendo
        if e.control is not audio_player:
            return
        ahora = time.monotonic()
        if e.state == fta.AudioState.COMPLETED:
            if cambiando_pista or ahora < ignorar_estados_hasta:
                return
            await siguiente_cancion(None, auto=True)
        elif e.state == fta.AudioState.PLAYING:
            esta_reproduciendo = True
            btn_play_pause.icon = ft.Icons.PAUSE_CIRCLE_FILLED_ROUNDED
            btn_play_pause_coche.icon = ft.Icons.PAUSE_CIRCLE_FILLED_ROUNDED
            if not app_en_segundo_plano:
                page.update()
            page.run_task(actualizar_notificacion_bloqueo)
        elif e.state in (fta.AudioState.PAUSED, fta.AudioState.STOPPED):
            if cambiando_pista or ahora < ignorar_estados_hasta:
                return
            if video_player and esta_reproduciendo:
                await video_player.pause()
            esta_reproduciendo = False
            btn_play_pause.icon = ft.Icons.PLAY_CIRCLE_FILLED_ROUNDED
            btn_play_pause_coche.icon = ft.Icons.PLAY_CIRCLE_FILLED_ROUNDED
            page.run_task(guardar_estado_reproduccion, slider_progreso.value)
            if not app_en_segundo_plano:
                page.update()
            page.run_task(actualizar_notificacion_bloqueo)






    
    app_en_segundo_plano = False
    pantalla_oculta = False   # sin fotogramas: Flutter no aplica cambios de propiedades
    silenciado = False        # mute del modo coche (no se guarda)

    try:
        audio_context = fta.AudioContext(
            focus=fta.AudioFocus.GAIN,
            respect_silence=False,
            stay_awake=True,
        )
    except TypeError:
        audio_context = fta.AudioContext(
            focus=fta.AudioFocus.GAIN,
            respect_silence=False,
        )

    es_android = os.path.exists("/storage/emulated/0")
    audio_player = None
    if not ftv or not es_android:
        try:
            audio_context = fta.AudioContext(
                focus=fta.AudioFocus.GAIN,
                respect_silence=False,
                stay_awake=True,
            )
        except TypeError:
            audio_context = fta.AudioContext(
                focus=fta.AudioFocus.GAIN,
                respect_silence=False,
            )

        audio_player = fta.Audio(
            autoplay=False,
            release_mode=fta.ReleaseMode.STOP,
            context=audio_context,
            on_position_change=on_position_changed,
            on_duration_change=on_duration_changed,
            on_state_change=on_state_changed,
        )
        page.services.append(audio_player) if hasattr(page, "services") else page.overlay.append(audio_player)

    # 1. En la creación de audio_reserva (línea ~365), usa siempre AudioFocus.GAIN:
    audio_reserva = fta.Audio(
        autoplay=False,
        release_mode=fta.ReleaseMode.STOP,
        context=fta.AudioContext(respect_silence=False),
        on_position_change=on_position_changed if audio_player else None,
        on_duration_change=on_duration_changed if audio_player else None,
        on_state_change=on_state_changed if audio_player else None,
    )




    page.services.append(audio_reserva) if hasattr(page, "services") else page.overlay.append(audio_reserva)
    saliente = None          # reproductor de la canción que se está yendo
    pos_activa_ms = 0        # posición del reproductor activo
    resueltas_antes = set()




    videos_yt_actuales = []
    indice_video_yt = -1
    reproduccion_lock = asyncio.Lock()
    token_reproduccion = 0
    modo_video_yt = False
    playlist_local_cargada = False

  

    modo_aleatorio = False
    cola_usuario = []        # "Añadir a la cola"
    historial_pistas = []    # para que "anterior" vuelva a lo escuchado
    sonadas = set()          # aleatorio sin repeticiones
    solo_gustan = False
    orden_biblioteca = "Recientes"
    ruta_biblioteca = os.path.join(raiz_assets, ".biblioteca.json")
    try:
        with open(ruta_biblioteca, encoding="utf-8") as fh:
            _bib = json.load(fh)
        gustan, veces = set(_bib["gustan"]), dict(_bib["veces"])
        listas = dict(_bib.get("listas", {}))
    except (OSError, ValueError, KeyError, TypeError):
        gustan, veces, listas = set(), {}, {}
    lista_activa = None

    def _guardar_biblioteca():
        try:
            with open(ruta_biblioteca + ".tmp", "w", encoding="utf-8") as fh:
                json.dump({"gustan": sorted(gustan), "veces": veces, "listas": listas}, fh)
            os.replace(ruta_biblioteca + ".tmp", ruta_biblioteca)
        except OSError:
            pass

    def _clave(nombre):
        return os.path.join(ruta_actual, nombre)

    def _indices_activos():
        todos = range(len(canciones_locales))
        if lista_activa in listas:
            en_lista = [i for i in todos if _clave(canciones_locales[i]) in listas[lista_activa]]
            if en_lista:
                return en_lista
        if solo_gustan:
            marcados = [i for i in todos if _clave(canciones_locales[i]) in gustan]
            if marcados:
                return marcados
        return list(todos)

    def _aviso(texto):
        try:
            page.show_dialog(ft.SnackBar(ft.Text(texto)))
        except Exception:
            pass

    def alternar_gusta(nombre=None):
        if nombre is None:
            if not (0 <= indice_actual < len(canciones_locales)):
                _aviso("Solo puedes marcar canciones de tu biblioteca")
                return
            nombre = canciones_locales[indice_actual]
        gustan.symmetric_difference_update({_clave(nombre)})
        _guardar_biblioteca()
        _pintar_gusta()
        actualizar_lista_ui()

    def _pintar_gusta():
        si = 0 <= indice_actual < len(canciones_locales) and _clave(canciones_locales[indice_actual]) in gustan
        btn_gusta.icon = ft.Icons.FAVORITE_ROUNDED if si else ft.Icons.FAVORITE_BORDER_ROUNDED
        btn_gusta.icon_color = "#81C8A0" if si else ft.Colors.GREY_400

    def encolar(nombre, primero=False):
        cola_usuario.insert(0 if primero else len(cola_usuario), nombre)
        _aviso("Sonará a continuación" if primero else "Añadida a la cola")

    lbl_calidad = ft.Text("", size=10, color="#81C8A0")

    def _leer_calidad(ruta):
        ext = os.path.splitext(ruta)[1][1:].upper()
        try:
            import mutagen
            info = mutagen.File(ruta).info
        except Exception:
            return ext
        bits = getattr(info, "bits_per_sample", 0)
        hz = getattr(info, "sample_rate", 0)
        if ext in ("FLAC", "WAV") or getattr(info, "codec", "") == "alac":
            sello = "Hi-Res" if bits > 16 or hz > 48000 else "Lossless"
            return f"{sello} {bits}/{hz / 1000:g}"
        kbps = int(getattr(info, "bitrate", 0) / 1000)
        return f"{ext} {kbps}k" if kbps else ext

    async def _mostrar_calidad(ruta):
        lbl_calidad.value = await asyncio.to_thread(_leer_calidad, ruta)
        page.update()

    def toggle_aleatorio(e=None):
        nonlocal modo_aleatorio
        modo_aleatorio = not modo_aleatorio
        sonadas.clear()
        btn_aleatorio.icon_color = "#81C8A0" if modo_aleatorio else ft.Colors.GREY_500
        page.run_task(prefs.set, "modo_aleatorio", modo_aleatorio)
        page.update()

    btn_aleatorio = ft.IconButton(icon=ft.Icons.SHUFFLE_ROUNDED, icon_size=22, icon_color=ft.Colors.GREY_500,
                                  tooltip="Aleatorio", on_click=toggle_aleatorio)
    btn_gusta = ft.IconButton(icon=ft.Icons.FAVORITE_BORDER_ROUNDED, icon_size=22, tooltip="Me gusta",
                              on_click=lambda e: alternar_gusta())
    modo_repetir = "all"  # Opciones: "all" (lista), "one" (una), "none" (no repetir)


    def toggle_repetir(e=None):
        nonlocal modo_repetir
        ciclo = {"all": "one", "one": "none", "none": "all"}
        modo_repetir = ciclo[modo_repetir]

        if modo_repetir == "one":
            btn_repetir.icon = ft.Icons.REPEAT_ONE_ROUNDED
            btn_repetir.icon_color = "#81C8A0"
            btn_repetir.tooltip = "Repetir: Canción actual"
        elif modo_repetir == "all":
            btn_repetir.icon = ft.Icons.REPEAT_ROUNDED
            btn_repetir.icon_color = "#81C8A0"
            btn_repetir.tooltip = "Repetir: Toda la lista"
        else:
            btn_repetir.icon = ft.Icons.REPEAT_ROUNDED
            btn_repetir.icon_color = ft.Colors.GREY_500
            btn_repetir.tooltip = "Repetir: Desactivado"

        page.run_task(prefs.set, "modo_repetir", modo_repetir)
        page.update()

    
    def _fijar_duracion(ms):
        nonlocal duracion_fijada_ms
        duracion_fijada_ms = ms

    async def cortar_todo_audio(detener_radio=True):
        """Detiene al instante cualquier motor activo (local, stream, transición o radio)."""
        nonlocal esta_reproduciendo, transicion_programada, en_transicion_global, ignorar_estados_hasta, duracion_fijada_ms
        ignorar_estados_hasta = time.monotonic() + 3.0
        duracion_fijada_ms = 0
        # Un cambio manual anula el fundido; el automático conserva el volumen bajo
        if not cambio_por_fundido:
            transicion_programada = False
            en_transicion_global = False
            _aplicar_ganancia(1.0)
            if saliente:
                try:
                    await saliente.pause()
                except Exception:
                    pass
        esta_reproduciendo = False

        if detener_radio:
            await detener_radio_activa()

        try:
            if video_player:
                await video_player.pause()
            if audio_player:
                await audio_player.pause()
        except Exception:
            pass


    async def reproducir_indice(indice, volviendo=False):
        nonlocal indice_actual, esta_reproduciendo, pausado_por_usuario, cambiando_pista, ignorar_estados_hasta, token_reproduccion, titulo_stream_actual, url_stream_actual, modo_video_yt, transicion_programada, playlist_local_cargada, playlist_stream_cargada, token_cola_stream
        if not canciones_locales or indice < 0 or indice >= len(canciones_locales):
            return

        if not volviendo and 0 <= indice_actual < len(canciones_locales) and indice_actual != indice:
            historial_pistas.append(canciones_locales[indice_actual])
            del historial_pistas[:-100]
        indice_actual = indice
        sonadas.add(canciones_locales[indice])
        veces[_clave(canciones_locales[indice])] = veces.get(_clave(canciones_locales[indice]), 0) + 1
        _guardar_biblioteca()
        _pintar_gusta()
        page.run_task(_mostrar_calidad, _clave(canciones_locales[indice]))
        token_reproduccion += 1
        token_cola_stream += 1
        mi_token = token_reproduccion
        cambiando_pista = True
        modo_video_yt = False
        playlist_stream_cargada = False


        await cortar_todo_audio(detener_radio=True)
        if mi_token != token_reproduccion:
            return

        nombre = canciones_locales[indice_actual]
        lbl_cancion_actual.value = os.path.splitext(nombre)[0]
        slider_progreso.value = 0
        slider_progreso.max = 100

        if panel_lyrics_abierto:
            cargar_lyrics_cancion_actual()
        if panel_cola_abierto:
            actualizar_lista_cola_ui()
        if panel_caratula_abierto:
            actualizar_panel_caratula()
        if tabs.selected_index == 6:
            actualizar_vista_coche()

        if not pantalla_oculta:
            actualizar_lista_ui()

        await asyncio.sleep(0.15)
        if mi_token != token_reproduccion:
            return

        def _ruta_media(arch):
            if os.path.exists("/storage/emulated/0"):
                return os.path.join(ruta_actual, arch)
            rel = os.path.relpath(os.path.join(ruta_actual, arch), raiz_assets).replace("\\", "/")
            return f"/{rel}"

        async with reproduccion_lock:
            if mi_token != token_reproduccion:
                return

            cambiando_pista = True
            ignorar_estados_hasta = time.monotonic() + 1.2
            ruta_completa = _ruta_media(nombre)
            if page.web:
                seg = await asyncio.to_thread(_duracion_real, os.path.join(ruta_actual, nombre))
                if mi_token != token_reproduccion:
                    return
                if seg > 1:
                    _fijar_duracion(int(seg * 1000))
                    slider_progreso.max = int(seg * 1000)
            if page.web and not os.environ.get("SPACE_ID"):
                ruta_completa = _url_archivo(os.path.join(ruta_actual, nombre))

            try:
                if video_player:
                    configurar_modo_visual_video(False)
                    modo_video_yt = False
                    # Un tramo de 25 pistas (no la carpeta entera, que bloqueaba la app)
                    tramo = None
                    if not (transicion_activa or modo_aleatorio or cola_usuario or modo_repetir == "one"):
                        despues = [i for i in _indices_activos() if i > indice_actual][:24]
                        tramo = [ruta_completa] + [_ruta_media(canciones_locales[i]) for i in despues]
                    await _cargar_en_video(ruta_completa, tramo)
                    if mi_token != token_reproduccion:
                        return
                    if pitch_porcentaje != 0.0: 
                        await _aplicar_pitch_al_motor()
                    esta_reproduciendo = True
                    btn_play_pause.icon = ft.Icons.PAUSE_CIRCLE_FILLED_ROUNDED
                    btn_play_pause_coche.icon = ft.Icons.PAUSE_CIRCLE_FILLED_ROUNDED
                else:
                    audio_player.src = ruta_completa
                    audio_player.update()
                    await asyncio.sleep(0.05)
                    await asyncio.wait_for(audio_player.play(), timeout=5.0)
                    if pitch_porcentaje != 0.0: 
                        await _aplicar_pitch_al_motor()
                    esta_reproduciendo = True
                    btn_play_pause.icon = ft.Icons.PAUSE_CIRCLE_FILLED_ROUNDED
                    btn_play_pause_coche.icon = ft.Icons.PAUSE_CIRCLE_FILLED_ROUNDED

                if not app_en_segundo_plano:
                    page.update()

                registrar_en_historial(os.path.splitext(nombre)[0], "local", os.path.join(ruta_actual, nombre))
                await actualizar_notificacion_bloqueo()
            finally:
                await asyncio.sleep(0.25)
                if mi_token == token_reproduccion:
                    cambiando_pista = False
                    ignorar_estados_hasta = time.monotonic() + 0.5


    async def toggle_play_pause(e):
        nonlocal esta_reproduciendo, pausado_por_usuario
        if radio_actual_url:
            motor = video_player or audio_player
            pausado_por_usuario = esta_reproduciendo
            try:
                if esta_reproduciendo:
                    await motor.pause()
                else:
                    await motor.play()
            except Exception:
                return
            esta_reproduciendo = not esta_reproduciendo
            icono = ft.Icons.PAUSE_CIRCLE_FILLED_ROUNDED if esta_reproduciendo else ft.Icons.PLAY_CIRCLE_FILLED_ROUNDED
            btn_play_pause.icon = icono
            btn_play_pause_coche.icon = icono
            if not app_en_segundo_plano:
                page.update()
            await actualizar_notificacion_bloqueo()
            return
        if not modo_video_yt and (indice_actual < 0 or indice_actual >= len(canciones_locales)):
            if canciones_locales:
                pausado_por_usuario = False
                await reproducir_indice(0)
            return
        if video_player:
            if esta_reproduciendo:
                pausado_por_usuario = True
                await video_player.pause()
                esta_reproduciendo = False
            else:
                pausado_por_usuario = False
                await video_player.play()
                esta_reproduciendo = True
            btn_play_pause.icon = ft.Icons.PAUSE_CIRCLE_FILLED_ROUNDED if esta_reproduciendo else ft.Icons.PLAY_CIRCLE_FILLED_ROUNDED
            btn_play_pause_coche.icon = ft.Icons.PAUSE_CIRCLE_FILLED_ROUNDED if esta_reproduciendo else ft.Icons.PLAY_CIRCLE_FILLED_ROUNDED
            if not app_en_segundo_plano:
                page.update()
            await actualizar_notificacion_bloqueo()
        else:
            if esta_reproduciendo:
                pausado_por_usuario = True
                await audio_player.pause()
            else:
                pausado_por_usuario = False
                await audio_player.play()


    btn_repetir = ft.IconButton(
        icon=ft.Icons.REPEAT_ROUNDED,
        icon_size=22,
        icon_color="#81C8A0",
        tooltip="Repetir: Toda la lista",
        on_click=toggle_repetir,
    )

    async def siguiente_cancion(e, auto=False):
        nonlocal indice_video_yt
        if radio_actual_url and not auto:
            favs = list(radios_favoritas.values())
            if favs:
                urls_favs = [f.get("url_resolved") for f in favs]
                idx_r = (urls_favs.index(radio_actual_url) + 1) % len(favs) if radio_actual_url in urls_favs else 0
                await reproducir_radio(favs[idx_r]["name"], favs[idx_r]["url_resolved"])
            return

        if modo_video_yt and videos_yt_actuales:
            if auto and modo_repetir == "one" and 0 <= indice_video_yt < len(videos_yt_actuales):
                siguiente_idx = indice_video_yt
            elif modo_aleatorio and len(videos_yt_actuales) > 1:
                candidatos = [i for i in range(len(videos_yt_actuales)) if i != indice_video_yt]
                siguiente_idx = random.choice(candidatos)
            else:
                siguiente_idx = (indice_video_yt + 1) % len(videos_yt_actuales)
            indice_video_yt = siguiente_idx
            v_url, titulo = videos_yt_actuales[indice_video_yt]
            await reproducir_video_youtube(v_url, titulo, idx_lista=indice_video_yt)
            return

        if canciones_locales:
            total = len(canciones_locales)
            base = indice_actual if 0 <= indice_actual < total else -1

            if auto and modo_repetir == "one" and base >= 0:
                await reproducir_indice(base)
                return

            while cola_usuario:
                nom = cola_usuario.pop(0)
                if nom in canciones_locales:
                    await reproducir_indice(canciones_locales.index(nom))
                    return

            activos = _indices_activos()
            if modo_aleatorio and len(activos) > 1:
                libres = [i for i in activos if i != base and canciones_locales[i] not in sonadas]
                if not libres:
                    if auto and modo_repetir == "none":
                        return
                    sonadas.clear()
                    libres = [i for i in activos if i != base]
                await reproducir_indice(random.choice(libres))
                return

            despues = [i for i in activos if i > base]
            if not despues and auto and modo_repetir == "none":
                return
            await reproducir_indice(despues[0] if despues else activos[0])

    async def anterior_cancion(e):
        nonlocal indice_video_yt
        # Como en los reproductores comerciales: tras 3 s, "anterior" reinicia la canción
        if not radio_actual_url and slider_progreso.max > 1000 and slider_progreso.value > 3000:
            slider_progreso.value = 0
            motor = video_player or audio_player
            await motor.seek(ft.Duration(milliseconds=0))
            return
        if radio_actual_url:
            favs = list(radios_favoritas.values())
            if favs:
                urls_favs = [f.get("url_resolved") for f in favs]
                idx_r = (urls_favs.index(radio_actual_url) - 1) % len(favs) if radio_actual_url in urls_favs else 0
                await reproducir_radio(favs[idx_r]["name"], favs[idx_r]["url_resolved"])
            return

        if modo_video_yt and videos_yt_actuales:
            anterior_idx = (indice_video_yt - 1) % len(videos_yt_actuales)
            indice_video_yt = anterior_idx
            v_url, titulo = videos_yt_actuales[indice_video_yt]
            await reproducir_video_youtube(v_url, titulo, idx_lista=indice_video_yt)
            return

        if canciones_locales:
            total = len(canciones_locales)
            base = indice_actual if 0 <= indice_actual < total else 0
            while historial_pistas:
                nom = historial_pistas.pop()
                if nom in canciones_locales:
                    await reproducir_indice(canciones_locales.index(nom), volviendo=True)
                    return
            await reproducir_indice((base - 1) % total)





    async def _saltar_a(ms):
        motor = video_player or audio_player
        await motor.seek(ft.Duration(milliseconds=int(ms)))

    def on_slider_start(e):
        nonlocal arrastrando_slider
        arrastrando_slider = True

 
    async def on_slider_end(e):
        nonlocal arrastrando_slider
        arrastrando_slider = False
        ms_destino = int(e.control.value)
        destino = ft.Duration(milliseconds=ms_destino)
        page.run_task(guardar_estado_reproduccion, ms_destino)
        if video_player:
            await video_player.seek(destino)
        else:
            await audio_player.seek(destino)






    lyrics_buscadas = set()
    descargando_lyrics = False
    lineas_lrc_actuales = []   # Lista de tuplas (ms, texto)
    indice_linea_lrc = -1
    panel_lyrics_abierto = False
    inicio_lyrics_radio_ms = 0.0


    def obtener_ruta_lyrics(nombre_archivo):
        base = os.path.splitext(nombre_archivo)[0]
        carpeta_lyrics = os.path.join(ruta_actual, ".lyrics")
        for carpeta in (carpeta_lyrics, ruta_actual):
            for ext in (".lrc", ".txt"):
                ruta_lyr = os.path.join(carpeta, base + ext)
                if os.path.isfile(ruta_lyr):
                    return ruta_lyr
        return None

    def parsear_lrc(contenido):
        patron = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\](.*)")
        resultado = []
        for linea in contenido.splitlines():
            m = patron.match(linea.strip())
            if m:
                mins = int(m.group(1))
                segs = float(m.group(2))
                texto = m.group(3).strip()
                ms = int((mins * 60 + segs) * 1000)
                if texto:
                    resultado.append((ms, texto))
        resultado.sort(key=lambda x: x[0])
        return resultado

    def _buscar_lyrics_online(titulo_busqueda):
        limpio = re.sub(r"\(.*?\)|\[.*?\]|official\s*(music\s*)?video|audio|lyrics|letra", "", titulo_busqueda, flags=re.IGNORECASE).strip()
        for consulta in dict.fromkeys([limpio, titulo_busqueda]):
            if not consulta:
                continue
            try:
                q = urllib.parse.quote(consulta)
                host = "lrclib.net"
                endpoint = "/api/search?q=" + q
                url_api = "https://" + host + endpoint
                req = urllib.request.Request(url_api, headers={"User-Agent": "DescargadorParalelo/1.0"})
                ctx = ssl.create_default_context()
                with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
                    datos = json.loads(resp.read().decode("utf-8", errors="ignore"))
                if isinstance(datos, list) and datos:
                    for item in datos:
                        if item.get("syncedLyrics"):
                            return item["syncedLyrics"], ".lrc"
                    for item in datos:
                        if item.get("plainLyrics"):
                            return item["plainLyrics"], ".txt"
            except Exception:
                continue
        return None, None


    def descargar_lyrics_faltantes():
        nonlocal descargando_lyrics
        if descargando_lyrics:
            return
        descargando_lyrics = True

        def _ini():
            btn_lyrics.disabled = True
            status_text.value = "Buscando letras (lyrics)..."
        ui_sync(_ini)

        try:
            carpeta_snap = ruta_actual
            carpeta_lyrics = os.path.join(carpeta_snap, ".lyrics")
            os.makedirs(carpeta_lyrics, exist_ok=True)
            pendientes = [
                f for f in list(canciones_locales)
                if (carpeta_snap, f) not in lyrics_buscadas and obtener_ruta_lyrics(f) is None
            ]
            if not pendientes:
                ui_sync(lambda: setattr(status_text, "value", "Letras al día"))
                return

            encontradas = 0
            total = len(pendientes)
            for idx, archivo in enumerate(pendientes):
                if ruta_actual != carpeta_snap:
                    return
                lyrics_buscadas.add((carpeta_snap, archivo))
                base_nombre = os.path.splitext(archivo)[0]
                ui_sync(lambda i=idx: setattr(status_text, "value", f"Letra {i + 1}/{total}..."))

                contenido, ext = _buscar_lyrics_online(base_nombre)
                if contenido:
                    with open(os.path.join(carpeta_lyrics, base_nombre + ext), "w", encoding="utf-8") as f:
                        f.write(contenido)
                    encontradas += 1

            ui_sync(lambda: setattr(status_text, "value", f"Letras encontradas: {encontradas}"))
            if panel_lyrics_abierto:
                ui_sync(cargar_lyrics_cancion_actual)
        finally:
            descargando_lyrics = False
            ui_sync(lambda: setattr(btn_lyrics, "disabled", False))

    def iniciar_descarga_lyrics(e=None):
        for k in [k for k in lyrics_buscadas if k[0] == ruta_actual]:
            lyrics_buscadas.discard(k)
        page.run_thread(descargar_lyrics_faltantes)



    
    

    btn_play_pause.on_click = lambda e: page.run_task(toggle_play_pause, e)
    slider_progreso.on_change_start = on_slider_start
    # slider_progreso.on_change_end = on_slider_end
    slider_progreso.on_change_end = lambda e: page.run_task(on_slider_end, e)

    caratulas_buscadas = set()
    descargando_caratulas = False



    def obtener_caratula(nombre_archivo):
        base = os.path.splitext(nombre_archivo)[0]
        carpeta_caratulas = os.path.join(ruta_actual, ".caratulas")

        for carpeta in (carpeta_caratulas, ruta_actual):
            for ext in (".jpg", ".jpeg", ".png", ".webp"):
                ruta_img = os.path.join(carpeta, base + ext)
                if os.path.isfile(ruta_img):
                    return ruta_img
        return None

    def extraer_caratula_embebida(nombre_archivo):
        base = os.path.splitext(nombre_archivo)[0]
        carpeta_caratulas = os.path.join(ruta_actual, ".caratulas")
        try:
            import mutagen
            ruta_audio = os.path.join(ruta_actual, nombre_archivo)
            audio = mutagen.File(ruta_audio)
            datos_img = None
            if audio and getattr(audio, "tags", None):
                for tag in audio.tags.values():
                    if hasattr(tag, "data"):
                        datos_img = tag.data
                        break
                if not datos_img and "covr" in audio.tags:
                    datos_img = bytes(audio.tags["covr"])
            if datos_img:
                os.makedirs(carpeta_caratulas, exist_ok=True)
                ruta_guardada = os.path.join(carpeta_caratulas, base + ".jpg")
                with open(ruta_guardada, "wb") as f:
                    f.write(datos_img)
                return ruta_guardada
        except Exception:
            pass
        return None

    def iniciar_descarga_caratulas(e=None):
        claves_carpeta = [k for k in caratulas_buscadas if k[0] == ruta_actual]
        for k in claves_carpeta:
            caratulas_buscadas.discard(k)
        page.run_thread(descargar_caratulas_faltantes)

    filtro_biblioteca = ""
    fila_subcarpetas_ui = ft.Row(scroll=ft.ScrollMode.AUTO, spacing=6, visible=False)

    def filtrar_biblioteca_local(e):
        nonlocal filtro_biblioteca, inicio_lista
        inicio_lista = 0
        filtro_biblioteca = (e.control.value or "").strip().lower()
        actualizar_lista_ui()

    txt_filtro_musica = ft.TextField(
        hint_text="Filtrar canciones en esta carpeta...",
        prefix_icon=ft.Icons.SEARCH,
        height=38,
        text_size=13,
        content_padding=ft.Padding.symmetric(horizontal=10, vertical=0),
        border=ft.OutlineInputBorder(border_radius=8),
        on_change=filtrar_biblioteca_local,
    )

    def cambiar_orden(e=None):
        nonlocal orden_biblioteca
        ops = ["Recientes", "A-Z", "Más escuchadas"]
        orden_biblioteca = ops[(ops.index(orden_biblioteca) + 1) % len(ops)]
        txt_orden.value = f"Orden: {orden_biblioteca}"
        actualizar_lista_ui()

    def cambiar_solo_gustan(e=None):
        nonlocal solo_gustan
        solo_gustan = not solo_gustan
        txt_gustan.value = "♥ Tus me gusta ✓" if solo_gustan else "♡ Tus me gusta"
        actualizar_lista_ui()

    def abrir_listas(cancion=None):
        dlg = None

        def _cerrar():
            dlg.open = False
            page.update()

        def _elegir(nombre):
            nonlocal lista_activa
            if cancion is None:
                lista_activa = nombre
                txt_listas.value = f"Lista: {nombre}" if nombre else "Listas"
            else:
                pistas = listas[nombre]
                ruta = _clave(cancion)
                if ruta in pistas:
                    pistas.remove(ruta)
                    _aviso(f"Quitada de {nombre}")
                else:
                    pistas.append(ruta)
                    _aviso(f"Añadida a {nombre}")
                _guardar_biblioteca()
            _cerrar()
            actualizar_lista_ui()

        def _borrar(nombre):
            nonlocal lista_activa
            listas.pop(nombre, None)
            if lista_activa == nombre:
                lista_activa = None
                txt_listas.value = "Listas"
            _guardar_biblioteca()
            _cerrar()
            actualizar_lista_ui()

        def _crear(e):
            nombre = (campo.value or "").strip()
            if not nombre:
                return
            listas.setdefault(nombre, [])
            if cancion is not None and _clave(cancion) in listas[nombre]:
                _cerrar()
                return
            _guardar_biblioteca()
            _elegir(nombre)

        campo = ft.TextField(label="Nueva lista", on_submit=_crear)
        filas = [ft.TextButton("Toda la biblioteca", on_click=lambda e: _elegir(None))] if cancion is None else []
        for n, pistas in listas.items():
            marca = "✓ " if cancion is not None and _clave(cancion) in pistas else ""
            filas.append(ft.Row([
                ft.TextButton(f"{marca}{n} ({len(pistas)})", expand=True, on_click=lambda e, x=n: _elegir(x)),
                ft.IconButton(icon=ft.Icons.DELETE_OUTLINE, tooltip="Borrar lista", on_click=lambda e, x=n: _borrar(x)),
            ]))
        dlg = ft.AlertDialog(
            title=ft.Text("Tus listas"),
            content=ft.Column(filas + [campo], tight=True, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Crear", on_click=_crear), ft.TextButton("Cerrar", on_click=lambda e: _cerrar())],
        )
        page.show_dialog(dlg)

    async def iniciar_flow(e=None):
        nonlocal modo_aleatorio
        indices = _indices_activos()
        if not indices:
            return
        # Sorteo ponderado: pesan más tus me gusta y lo que más escuchas
        def _peso(i):
            k = _clave(canciones_locales[i])
            return 1 + min(veces.get(k, 0), 10) + (6 if k in gustan else 0)
        mezcla = sorted(indices, key=lambda i: random.random() ** (1.0 / _peso(i)), reverse=True)
        cola_usuario[:] = [canciones_locales[i] for i in mezcla[1:50]]
        if not modo_aleatorio:
            toggle_aleatorio()
        await reproducir_indice(mezcla[0])

    minutos_apagado = 0
    tarea_apagado = None

    async def _apagar_tras(minutos):
        nonlocal minutos_apagado
        await asyncio.sleep(minutos * 60 - 30)
        try:
            for paso in range(120, -1, -1):
                _aplicar_ganancia((paso / 120.0) ** 2)
                await asyncio.sleep(0.25)
            if esta_reproduciendo:
                await toggle_play_pause(None)
        finally:
            _aplicar_ganancia(1.0)
        minutos_apagado = 0
        txt_apagado.value = "⏱ Apagado"
        page.update()

    def cambiar_apagado(e=None):
        ops = [0, 15, 30, 60]
        actual = ops.index(minutos_apagado) if minutos_apagado in ops else 0
        poner_apagado(ops[(actual + 1) % len(ops)])

    def poner_apagado(minutos):
        nonlocal minutos_apagado, tarea_apagado
        minutos_apagado = minutos
        if tarea_apagado:
            tarea_apagado.cancel()
            tarea_apagado = None
        if minutos_apagado:
            tarea_apagado = page.run_task(_apagar_tras, minutos_apagado)
        txt_apagado.value = f"⏱ {minutos_apagado} min" if minutos_apagado else "⏱ Apagado"
        page.update()

    txt_listas = ft.Text("Listas", size=12)
    txt_apagado = ft.Text("⏱ Apagado", size=12)
    txt_orden = ft.Text("Orden: Recientes", size=12)
    txt_gustan = ft.Text("♡ Tus me gusta", size=12)
    fila_filtros = ft.Row([
        ft.OutlinedButton(content=txt_gustan, on_click=cambiar_solo_gustan),
        ft.OutlinedButton(content=txt_orden, on_click=cambiar_orden),
        ft.OutlinedButton(content=txt_listas, on_click=lambda e: abrir_listas()),
        ft.OutlinedButton("Mi Flow", icon=ft.Icons.AUTO_AWESOME, on_click=iniciar_flow),
        ft.OutlinedButton(content=txt_apagado, on_click=cambiar_apagado),
    ], spacing=8, wrap=True)

    def escanear_canciones(e=None):
        nonlocal canciones_locales, indice_actual, playlist_local_cargada
        exts = (".m4a", ".mp3", ".webm", ".opus", ".ogg", ".wav", ".flac", ".aac")
        try:
            # scandir: una sola pasada, mucho más rápido en carpetas grandes
            fechados = []
            with os.scandir(ruta_actual) as entradas:
                for ent in entradas:
                    try:
                        if ent.name.lower().endswith(exts) and ent.is_file():
                            fechados.append((ent.stat().st_mtime, ent.name))
                    except OSError:
                        continue
            fechados.sort(reverse=True)
            canciones_locales = [nombre for _, nombre in fechados]

            subcarpetas = sorted([
                d for d in os.listdir(ruta_actual)
                if os.path.isdir(os.path.join(ruta_actual, d)) and not d.startswith(".")
            ])
            chips_carpetas = []
            padre = os.path.dirname(ruta_actual)
            if padre and padre != ruta_actual and os.path.isdir(padre):
                chips_carpetas.append(
                    ft.Chip(
                        leading=ft.Icon(ft.Icons.ARROW_UPWARD, size=14),
                        label=ft.Text("..", size=11),
                        tooltip="Volver a carpeta anterior",
                        on_click=lambda _, p=padre: establecer_carpeta(p),
                    )
                )
            for sub in subcarpetas:
                ruta_sub = os.path.join(ruta_actual, sub)
                chips_carpetas.append(
                    ft.Chip(
                        leading=ft.Icon(ft.Icons.FOLDER, size=14, color="#81C8A0"),
                        label=ft.Text(sub, size=11),
                        on_click=lambda _, r=ruta_sub: establecer_carpeta(r),
                    )
                )

            fila_subcarpetas_ui.controls = chips_carpetas
            fila_subcarpetas_ui.visible = bool(chips_carpetas)

            # Si Android bloquea /Download por Scoped Storage, mostrar acceso directo para elegir carpeta
            if not canciones_locales and os.path.exists("/storage/emulated/0"):
                lista_canciones_ui.controls.clear()
                lista_canciones_ui.controls.append(
                    ft.Container(
                        padding=14,
                        content=ft.Column([
                            ft.Text(
                                f"No se ven canciones en '{os.path.basename(ruta_actual)}'. "
                                "En Android 14/15 debes conceder acceso o elegir tu carpeta de música:",
                                color="#81C8A0",
                                size=12,
                            ),
                            ft.Button(
                                "Seleccionar carpeta de música",
                                icon=ft.Icons.FOLDER_OPEN,
                                on_click=lambda _: page.run_task(abrir_selector_carpeta),
                            ),
                        ], spacing=8),
                    )
                )
                page.update()
                return

        except Exception as err:
            canciones_locales = []
            lista_canciones_ui.controls.clear()
            lista_canciones_ui.controls.append(
                ft.Container(
                    padding=14,
                    content=ft.Column([
                        ft.Text(f"Sin permiso en esta carpeta ({err})", color=ft.Colors.RED_300, size=12),
                        ft.Button(
                            "Conceder permiso / Elegir carpeta",
                            icon=ft.Icons.FOLDER_OPEN,
                            on_click=lambda _: page.run_task(abrir_selector_carpeta),
                        ),
                    ], spacing=8),
                )
            )
            page.update()
            return

        playlist_local_cargada = False
        if indice_actual >= len(canciones_locales):
            indice_actual = -1
        actualizar_lista_ui()




 

 



    
           
    url_input = ft.TextField(
        label="Enlace de la lista de reproducción",
        hint_text="https://youtube.com...",
        expand=True
    )

    status_text = ft.Text("Listo para descargar", size=14)
    progress_bar = ft.ProgressBar(width=400, value=0, visible=False)
    log_column = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True)

    
    ui_lock = threading.Lock()
    descarga_en_curso = False

    async def _ejecutar_en_ui(fn):
        try:
            fn()
            page.update()
        except Exception:
            pass

    def ui_sync(fn):
        try:
            page.run_task(_ejecutar_en_ui, fn)
        except Exception:
            pass

    def log(mensaje):
        mensaje = re.sub(r"\x1b?\[[0-9;]*m", "", str(mensaje))  # quita códigos de color
        def _agregar():
            log_column.controls.append(ft.Text(mensaje, size=12, selectable=True))
            if len(log_column.controls) > 150:
                log_column.controls = log_column.controls[-150:]
        ui_sync(_agregar)

    def _descargar_bytes_url(url_img):
        if not url_img:
            return None
        ctx = ssl.create_default_context()
        url_limpia = url_img.split("?")[0]
        candidatas = []
        if "i.ytimg.com" in url_limpia:
            url_jpg = url_limpia.replace("/vi_webp/", "/vi/").replace(".webp", ".jpg")
            candidatas.extend([url_jpg, url_limpia])
        else:
            candidatas.append(url_img)

        for u in dict.fromkeys(candidatas):
            try:
                req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
                    data = resp.read()
                    if data and len(data) > 500:
                        return data
            except Exception:
                continue
        return None

    def incrustar_caratula_en_audio(ruta_audio, thumb_url, carpeta_caratulas, base_nombre):
        os.makedirs(carpeta_caratulas, exist_ok=True)
        datos_img = None

        for ext in (".jpg", ".jpeg", ".png", ".webp"):
            ruta_test = os.path.join(carpeta_caratulas, base_nombre + ext)
            if os.path.isfile(ruta_test):
                with open(ruta_test, "rb") as f:
                    datos_img = f.read()
                break

        if not datos_img and thumb_url:
            datos_img = _descargar_bytes_url(thumb_url)
            if datos_img:
                ext_out = ".webp" if datos_img[:4] == b"RIFF" else ".jpg"
                ruta_guardada = os.path.join(carpeta_caratulas, base_nombre + ext_out)
                with open(ruta_guardada, "wb") as f:
                    f.write(datos_img)

        if not datos_img:
            return False

        try:
            from mutagen.mp4 import MP4, MP4Cover
            from mutagen.id3 import ID3, APIC

            if ruta_audio.lower().endswith((".m4a", ".mp4")):
                audio = MP4(ruta_audio)
                fmt = MP4Cover.FORMAT_PNG if datos_img[:8] == b"\x89PNG\r\n\x1a\n" else MP4Cover.FORMAT_JPEG
                audio["covr"] = [MP4Cover(datos_img, imageformat=fmt)]
                audio.save()
            elif ruta_audio.lower().endswith(".mp3"):
                tags = ID3(ruta_audio)
                tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=datos_img))
                tags.save()
        except Exception:
            pass
        return True

    def _buscar_caratula_itunes(termino):
        try:
            q = urllib.parse.quote(termino)
            # dominio = "://apple.com"
            dominio = "itunes.apple" + ".com"
            ruta = "/search?term=" + q + "&media=music&limit=1"
            url_api = "https" + "://" + dominio + ruta
            data = _descargar_bytes_url(url_api)
            if not data:
                return None
            import json
            res = json.loads(data.decode("utf-8", errors="ignore"))
            items = res.get("results") or []
            if items and items[0].get("artworkUrl100"):
                return items[0]["artworkUrl100"].replace("100x100bb", "600x600bb")
        except Exception:
            pass
        return None

    def descargar_caratulas_faltantes():
        nonlocal descargando_caratulas
        if descargando_caratulas:
            return
        descargando_caratulas = True

        def _iniciar_ui():
            btn_caratulas.disabled = True
            status_text.value = "Buscando carátulas..."
        ui_sync(_iniciar_ui)

        try:
            carpeta_actual_snap = ruta_actual
            carpeta_caratulas = os.path.join(carpeta_actual_snap, ".caratulas")
            copia_canciones = list(canciones_locales)
            hubo_cambios = False

            for archivo in copia_canciones:
                if ruta_actual != carpeta_actual_snap:
                    return
                if obtener_caratula(archivo) is None:
                    if extraer_caratula_embebida(archivo):
                        hubo_cambios = True

            if hubo_cambios and ruta_actual == carpeta_actual_snap:
                ui_sync(actualizar_lista_ui)
                hubo_cambios = False

            pendientes = [
                f for f in copia_canciones
                if (carpeta_actual_snap, f) not in caratulas_buscadas and obtener_caratula(f) is None
            ]
            if not pendientes:
                ui_sync(lambda: setattr(status_text, "value", "Carátulas al día"))
                return

            opts = {
                "extract_flat": True,
                "quiet": True,
                "no_warnings": True,
                "ignoreerrors": True,
                "nocheckcertificate": False,
                "socket_timeout": 10,
                "extractor_args": {"youtube": {"player_client": ["android", "web"]}},
            }
            yt_img_base = "https://i.ytimg.com/vi/"
            encontradas = 0
            ultimo_error = ""
            total_pendientes = len(pendientes)

            with yt_dlp.YoutubeDL(opts) as ydl:
                for idx_p, archivo in enumerate(pendientes):
                    if ruta_actual != carpeta_actual_snap:
                        return
                    caratulas_buscadas.add((carpeta_actual_snap, archivo))
                    base_nombre, _ = os.path.splitext(archivo)
                    ui_sync(lambda i=idx_p: setattr(status_text, "value", f"Carátula {i + 1}/{total_pendientes}..."))

                    thumb_url = None
                    try:
                        info = ydl.extract_info(f"ytsearch1:{base_nombre}", download=False)
                        entries = [e for e in (info.get("entries") or []) if e] if info else []
                        if entries:
                            primer_res = entries[0]
                            vid_id = primer_res.get("id")
                            thumbs = primer_res.get("thumbnails") or []
                            thumb_url = (
                                primer_res.get("thumbnail")
                                or (thumbs[-1].get("url") if thumbs and isinstance(thumbs[-1], dict) else None)
                                or (f"{yt_img_base}{vid_id}/hqdefault.jpg" if vid_id else None)
                            )
                    except Exception as err:
                        ultimo_error = str(err)[:45]

                    if not thumb_url:
                        thumb_url = _buscar_caratula_itunes(base_nombre)

                    if not thumb_url:
                        continue

                    ruta_audio = os.path.join(carpeta_actual_snap, archivo)
                    if incrustar_caratula_en_audio(ruta_audio, thumb_url, carpeta_caratulas, base_nombre):
                        encontradas += 1
                        hubo_cambios = True
                        if encontradas % 5 == 0 and ruta_actual == carpeta_actual_snap:
                            ui_sync(actualizar_lista_ui)
                            hubo_cambios = False

            if hubo_cambios and ruta_actual == carpeta_actual_snap:
                ui_sync(actualizar_lista_ui)

            msg_final = f"Carátulas encontradas: {encontradas}"
            if encontradas == 0 and ultimo_error:
                msg_final += f" ({ultimo_error})"
            ui_sync(lambda: setattr(status_text, "value", msg_final))
        finally:
            descargando_caratulas = False
            ui_sync(lambda: setattr(btn_caratulas, "disabled", False))


    def descargar_playlist(url, max_hilos):
        nonlocal descarga_en_curso
        max_hilos = limitar_hilos_descarga(max_hilos)
        carpeta_destino = ruta_actual
        if descarga_en_curso:
            log("⚠ Ya hay una descarga en curso. Espera a que termine.")
            return

        descarga_en_curso = True
        try:
            os.makedirs(carpeta_destino, exist_ok=True)

            def _prep_ui():
                btn_descargar.disabled = True
                log_column.controls = []
                status_text.value = "Extrayendo canciones de la lista..."
                progress_bar.visible = True
                progress_bar.value = None
            ui_sync(_prep_ui)

            ydl_extract_opts = {
                'extract_flat': 'in_playlist',
                'noplaylist': False,
                'quiet': True,
                'ignoreerrors': True,
                'no_warnings': True,
                'logger': _LoggerSilencioso(),
                'nocheckcertificate': False,
                    'continuedl': True,
                    'overwrites': False,
                    'file_access_retries': 3,
                    'fragment_retries': 5,
                    'concurrent_fragment_downloads': MAX_DESCARGAS_FRAGMENTOS,
            }

            urls_videos = []
            try:
                with yt_dlp.YoutubeDL(ydl_extract_opts) as ydl:
                    info = ydl.extract_info(url, download=False)
                    if info and 'entries' in info and info['entries']:
                        for entry in info['entries']:
                            if not entry:
                                continue
                            vid_id = entry.get('id')
                            v_url = entry.get('url')
                            if v_url and not v_url.startswith("http"):
                                v_url = f"https://www.youtube.com/watch?v={v_url}"
                            elif not v_url and vid_id:
                                v_url = f"https://www.youtube.com/watch?v={vid_id}"
                            if v_url:
                                urls_videos.append((v_url, entry.get('title') or vid_id or "Vídeo"))
                    elif info:
                        urls_videos = [(url, info.get('title') or "Vídeo")]
            except Exception as e:
                def _err_lista():
                    status_text.value = f"Error al leer lista: {str(e)[:65]}"
                    btn_descargar.disabled = False
                    progress_bar.visible = False
                ui_sync(_err_lista)
                return

            total = len(urls_videos)
            if total == 0:
                def _sin_videos():
                    status_text.value = "No se encontraron videos."
                    btn_descargar.disabled = False
                    progress_bar.visible = False
                ui_sync(_sin_videos)
                return

            completadas = 0
            exitosas = 0
            fallidas = 0

            def _inicio_desc():
                progress_bar.value = 0
                status_text.value = f"Descargando 0 de {total} ({max_hilos} hilos)..."
            ui_sync(_inicio_desc)

            def descargar_una(item):
                nonlocal completadas, exitosas, fallidas
                video_url, titulo_previo = item
                carpeta_caratulas = os.path.join(carpeta_destino, ".caratulas")
                os.makedirs(carpeta_caratulas, exist_ok=True)


                clientes_yt = [
                    ['ios', 'mweb'],
                    ['tv_embedded', 'web_safari'],
                    ['android_sdkless', 'default'],
                ]

                descargado_ok = False
                ultimo_err = None

                for clientes in list(clientes_yt_orden):
                    ydl_opts = {
                        'format': 'bestaudio[ext=m4a]/bestaudio/best[ext=mp4]/best/b',
                        'noplaylist': True,
                        'outtmpl': {
                            'default': os.path.join(carpeta_destino, '%(title)s [%(id)s].%(ext)s'),
                            'thumbnail': f'{carpeta_caratulas}/%(title)s.%(ext)s',
                        },
                        'writethumbnail': True,
                        'ignoreerrors': False,
                        'abort_on_error': False,
                        'quiet': True,
                        'no_warnings': True,
                        'logger': _LoggerSilencioso(),
                        'nocheckcertificate': False,
                        'continuedl': True,
                        'overwrites': False,
                        'file_access_retries': 3,
                        'fragment_retries': 5,
                        'concurrent_fragment_downloads': MAX_DESCARGAS_FRAGMENTOS,
                        'retries': 3,
                        'extractor_retries': 3,
                        'extractor_args': {'youtube': {'player_client': clientes}},
                    }
                    if not os.path.exists("/storage/emulated/0") and clientes[0] in ("mweb", "web", "web_safari"):
                        ydl_opts['cookiesfrombrowser'] = ('firefox',)


                    try:
                        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                            info_video = ydl.extract_info(video_url, download=True)
                            if not info_video:
                                raise RuntimeError("Vídeo privado, eliminado o no disponible")
                            ruta_archivo = ydl.prepare_filename(info_video)
                            if not os.path.exists(ruta_archivo):
                                raise RuntimeError("No se generó el archivo descargado")
                            titulo_real = info_video.get('title') or titulo_previo
                            base_nombre, _ = os.path.splitext(os.path.basename(ruta_archivo))

                            try:
                                incrustar_caratula_en_audio(
                                    ruta_archivo, info_video.get("thumbnail"), carpeta_caratulas, base_nombre
                                )
                            except Exception:
                                pass
                            if clientes in clientes_yt_orden and clientes_yt_orden[0] != clientes:
                                clientes_yt_orden.remove(clientes)
                                clientes_yt_orden.insert(0, clientes)
                            with ui_lock:
                                exitosas += 1
                            log(f"✔ [{clientes[0]}] Descarga finalizada: {titulo_real}")
                            descargado_ok = True
                            break
                    except BaseException as e:
                        ultimo_err = e
                        continue



                if not descargado_ok:
                    with ui_lock:
                        fallidas += 1
                    msg_error = str(ultimo_err).replace("ERROR: ", "").strip() or "Error desconocido"
                    log(f"✖ Falló ({titulo_previo}): {msg_error[:300]}")

                with ui_lock:
                    completadas += 1
                    c_snap, e_snap, f_snap = completadas, exitosas, fallidas
                def _prog():
                    progress_bar.value = c_snap / total
                    status_text.value = f"Progreso: {c_snap}/{total} (✔ {e_snap} | ✖ {f_snap})"
                ui_sync(_prog)
            with ThreadPoolExecutor(max_workers=limitar_hilos_descarga(max_hilos)) as executor:
                futures = [executor.submit(descargar_una, item) for item in urls_videos]
                for f in futures:
                    try:
                        f.result()
                    except BaseException:
                        pass

            def _fin_total():
                if ruta_actual == carpeta_destino:
                    escanear_canciones()
                status_text.value = f"¡Finalizado! ✔ {exitosas} descargadas | ✖ {fallidas} fallidas"
                btn_descargar.disabled = False
            ui_sync(_fin_total)
        finally:
            descarga_en_curso = False



    def iniciar_descarga_desde_busqueda(url_destino, hilos):
        url_input.value = url_destino
        tabs.selected_index = 4
        page.update()
        threading.Thread(target=descargar_playlist, args=(url_destino, hilos), daemon=True).start()

    def iniciar_click(e):
        url = url_input.value.strip()
        if not url:
            status_text.value = "Por favor, introduce un enlace válido."
            page.update()
            return
        max_hilos = limitar_hilos_descarga()
        threading.Thread(target=descargar_playlist, args=(url, max_hilos), daemon=True).start()

    btn_descargar = ft.Button("Descargar Todo", icon=ft.Icons.DOWNLOAD, on_click=iniciar_click)

    # escanear_canciones()  
    btn_caratulas = ft.Button("Carátulas", icon=ft.Icons.IMAGE_SEARCH, on_click=iniciar_descarga_caratulas)
    btn_lyrics = ft.Button("Lyrics", icon=ft.Icons.LYRICS, on_click=iniciar_descarga_lyrics)

    def _icono(icono, ayuda, accion, texto_estado=None):
        async def _pulsar(e):
            resultado = accion()
            if asyncio.iscoroutine(resultado):
                await resultado
            if texto_estado:
                _aviso(texto_estado.value)
        return ft.IconButton(icon=icono, tooltip=ayuda, icon_size=22, width=40, height=40, padding=0, on_click=_pulsar)

    def _alternar_solo_gustan():
        cambiar_solo_gustan()
        btn_solo_gustan.icon = ft.Icons.FAVORITE if solo_gustan else ft.Icons.FAVORITE_BORDER
        page.update()

    btn_solo_gustan = _icono(ft.Icons.FAVORITE_BORDER, "Tus me gusta", _alternar_solo_gustan)
    fila_iconos_musica = ft.Row([
        _icono(ft.Icons.FOLDER_OPEN, "Elegir carpeta", abrir_selector_carpeta),
        _icono(ft.Icons.IMAGE_SEARCH, "Carátulas", lambda: None if btn_caratulas.disabled else iniciar_descarga_caratulas()),
        _icono(ft.Icons.LYRICS, "Letras", lambda: None if btn_lyrics.disabled else iniciar_descarga_lyrics()),
        _icono(ft.Icons.REFRESH, "Actualizar", escanear_canciones),
        btn_solo_gustan,
        _icono(ft.Icons.SORT, "Orden", cambiar_orden, txt_orden),
        _icono(ft.Icons.QUEUE_MUSIC, "Listas", abrir_listas),
        _icono(ft.Icons.AUTO_AWESOME, "Mi Flow", iniciar_flow),
        _icono(ft.Icons.BEDTIME, "Temporizador de apagado", cambiar_apagado, txt_apagado),
    ], spacing=0, alignment=ft.MainAxisAlignment.SPACE_BETWEEN, scroll=ft.ScrollMode.AUTO)

    vista_biblioteca = ft.Container(
        padding=ft.Padding.symmetric(horizontal=12, vertical=8),
        expand=True,
        content=ft.Column([
            fila_iconos_musica,
            fila_subcarpetas_ui,
            txt_filtro_musica,
            ft.Divider(height=1),
            lista_canciones_ui
        ], expand=True, spacing=8)
    )



    vista_descargador = ft.Container(
        padding=ft.Padding.symmetric(horizontal=12, vertical=8),
        expand=True,
        content=ft.Column([
            ft.Row([url_input]),
            ft.Row([btn_descargar, status_text], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            progress_bar,
            ft.Divider(height=1),
            log_column
        ], expand=True, spacing=10)
    )

    fuente_busqueda = "youtube"  # Opciones: "youtube" o "spotify"

    def cambiar_fuente_busqueda(e=None):
        nonlocal fuente_busqueda
        if fuente_busqueda == "youtube":
            fuente_busqueda = "spotify"
            btn_fuente_busqueda.icon = ft.Icons.ALBUM
            btn_fuente_busqueda.icon_color = "#81C8A0"
            btn_fuente_busqueda.tooltip = "Buscando en Spotify (pulsa para cambiar a YouTube)"
            busqueda_input.label = "Buscar en Spotify"
            busqueda_input.hint_text = "Canciones o playlists en Spotify..."
        else:
            fuente_busqueda = "youtube"
            btn_fuente_busqueda.icon = ft.Icons.ONDEMAND_VIDEO
            btn_fuente_busqueda.icon_color = ft.Colors.RED_400
            btn_fuente_busqueda.tooltip = "Buscando en YouTube (pulsa para cambiar a Spotify)"
            busqueda_input.label = "Buscar en YouTube"
            busqueda_input.hint_text = "Artista, canción o vídeo..."
        page.update()

    btn_fuente_busqueda = ft.IconButton(
        icon=ft.Icons.ONDEMAND_VIDEO,
        icon_color=ft.Colors.RED_400,
        tooltip="Buscando en YouTube (pulsa para cambiar a Spotify)",
        on_click=cambiar_fuente_busqueda,
    )

    busqueda_input = ft.TextField(
        label="Buscar en YouTube",
        hint_text="Artista, canción o vídeo...",
        expand=True,
        on_submit=lambda e: ejecutar_busqueda(e),
    )
    status_busqueda = ft.Text("Escribe algo para buscar", size=12, color=ft.Colors.GREY_400)
    lista_resultados_yt = ft.ListView(expand=True, spacing=6)

    transicion_programada = False

    def _comprobar_transicion_global(pos_ms):
        nonlocal transicion_programada
        if (
            not transicion_activa
            or en_transicion_global
            or transicion_programada
            or not esta_reproduciendo
            or arrastrando_slider
            or lbl_tiempo.value == "EN DIRECTO"
            or slider_progreso.max <= 0
        ):
            return

        duracion = max(2, min(20, int(segundos_transicion)))
        restante_s = max(0.0, (slider_progreso.max - pos_ms) / 1000.0) / (1.0 + pitch_porcentaje / 100.0)

        if modo_dj and not modo_video_yt and restante_s <= duracion + 60:
            clave_dj = _clave(canciones_locales[indice_actual]) if 0 <= indice_actual < len(canciones_locales) else None
            if clave_dj and clave_dj not in pendientes_dj:
                pendientes_dj.add(clave_dj)
                page.run_thread(_preparar_dj)

        # Buscar con antelación el enlace de la siguiente en streaming
        if modo_video_yt and videos_yt_actuales and not modo_aleatorio and restante_s <= duracion + 20:
            sig = videos_yt_actuales[(indice_video_yt + 1) % len(videos_yt_actuales)][0]
            if sig not in resueltas_antes:
                resueltas_antes.add(sig)
                page.run_thread(_resolver_directo, sig)

        # No iniciar transición en pistas más cortas que la propia transición + 3s
        if slider_progreso.max <= (duracion * 1000 + 3000):
            return

        # Sin siguiente canción no hay nada que fundir
        if (modo_repetir == "none" and not modo_video_yt and not modo_aleatorio
                and indice_actual + 1 >= len(canciones_locales)):
            return

        # La bajada dura la mitad de la transición: empezar ahí para no recortar el final
        # Con la pantalla apagada no se pueden mover volúmenes: cambio normal al terminar
        if pantalla_oculta:
            return
        if 1.0 < restante_s <= duracion + (6.0 if modo_dj else 1.2):
            transicion_programada = True
            page.run_task(_ejecutar_transicion_global_pista)

    modo_dj = False
    analisis_dj = {}      # (ruta, final) -> (bpm, instante de un golpe en s)
    pendientes_dj = set()
    ultimo_error_dj = [""]
    posiciones_platos = {}   # id(reproductor) -> (ms, instante)

    def _duracion_real(ruta):
        try:
            import mutagen
            return float(mutagen.File(ruta).info.length)
        except Exception:
            return 0.0

    def _energia_ffmpeg(ruta, final):
        orden = ["ffmpeg", "-v", "quiet"] + (["-sseof", "-40"] if final else [])
        orden += ["-i", ruta, "-t", "40", "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"]
        crudo = subprocess.run(orden, capture_output=True, timeout=30).stdout
        muestras = array("h", crudo[: len(crudo) // 2 * 2])
        # Bloques de 26 muestras: filtra agudos y deja que manden bombo y bajo
        energia = [sum(abs(sum(muestras[j:j + 26])) for j in range(i, i + 78, 26))
                   for i in range(0, len(muestras) - 80, 80)]
        desfase = max(0.0, _duracion_real(ruta) - len(muestras) / 8000) if final else 0.0
        return energia, desfase

    def _energia_android(ruta, final):
        """Decodifica 40 s con el códec del propio Android (m4a, mp3, opus, flac...)."""
        import jnius
        extractor = codec = None
        try:
            Extractor = jnius.autoclass("android.media.MediaExtractor")
            Codec = jnius.autoclass("android.media.MediaCodec")
            Info = jnius.autoclass("android.media.MediaCodec$BufferInfo")
            extractor = Extractor()
            extractor.setDataSource(ruta)
            for n in range(extractor.getTrackCount()):
                formato = extractor.getTrackFormat(n)
                mime = formato.getString("mime")
                if mime.startswith("audio/"):
                    extractor.selectTrack(n)
                    break
            else:
                raise ValueError("sin pista de audio")
            hz = formato.getInteger("sample-rate")
            canales = formato.getInteger("channel-count")
            if final:
                extractor.seekTo(max(0, formato.getLong("durationUs") - 40_000_000), 0)
            codec = Codec.createDecoderByType(mime)
            codec.configure(formato, None, None, 0)
            codec.start()
            info = Info()
            pcm = bytearray()
            inicio_us = None
            fin_entrada = False
            limite = time.monotonic() + 25.0
            while time.monotonic() < limite:
                if not fin_entrada:
                    ent = codec.dequeueInputBuffer(5000)
                    if ent >= 0:
                        leidos = extractor.readSampleData(codec.getInputBuffer(ent), 0)
                        if leidos < 0:
                            codec.queueInputBuffer(ent, 0, 0, 0, 4)  # fin de flujo
                            fin_entrada = True
                        else:
                            codec.queueInputBuffer(ent, 0, leidos, extractor.getSampleTime(), 0)
                            extractor.advance()
                sal = codec.dequeueOutputBuffer(info, 5000)
                if sal == -2:  # cambió el formato de salida (p. ej. AAC-HE)
                    nuevo = codec.getOutputFormat()
                    hz = nuevo.getInteger("sample-rate")
                    canales = nuevo.getInteger("channel-count")
                elif sal >= 0:
                    if info.size > 0:
                        if inicio_us is None:
                            inicio_us = info.presentationTimeUs
                        trozo = bytearray(info.size)
                        bufer = codec.getOutputBuffer(sal)
                        bufer.position(info.offset)
                        bufer.get(trozo)
                        pcm += trozo
                    codec.releaseOutputBuffer(sal, False)
                    if (info.flags & 4) or len(pcm) >= 40 * hz * canales * 2:
                        break
            mono = array("h", bytes(pcm[: len(pcm) // 2 * 2]))[::canales]
            salto = hz / 100.0
            ancho = max(1, int(hz / 300))  # filtro paso bajo sencillo: bombo y bajo
            energia = [sum(abs(sum(mono[j:j + ancho]))
                           for j in range(int(i * salto), int((i + 1) * salto), ancho))
                       for i in range(int(len(mono) / salto))]
            return energia, (inicio_us or 0) / 1e6
        finally:
            try:
                if codec:
                    codec.stop()
                    codec.release()
                if extractor:
                    extractor.release()
            finally:
                jnius.detach()  # obligatorio en hilos propios

    def _analizar_ritmo(ruta, final):
        """Tempo (BPM) e instante de un golpe en 40 s del inicio o del final."""
        if (ruta, final) in analisis_dj:
            return analisis_dj[(ruta, final)]
        try:
            energia, desfase = (_energia_android if es_android else _energia_ffmpeg)(ruta, final)
            golpes = [max(0, b - a) for a, b in zip(energia, energia[1:])]
            if len(golpes) < 800 or not any(golpes):
                return None
            puntos = {l: sum(map(operator.mul, golpes, golpes[l:])) / (len(golpes) - l) for l in range(32, 102)}
            lag = max(range(33, 101), key=puntos.get)
            # Evitar quedarse en la mitad del tempo: preferir el pulso corto si es casi igual de fuerte
            mitad = max((m for m in (lag // 2 - 1, lag // 2, lag // 2 + 1) if 33 <= m <= 100), key=puntos.get, default=None)
            if mitad and puntos[mitad] >= 0.8 * puntos[lag]:
                lag = mitad
            # Afinar tempo y fase justo en el tramo que se va a mezclar (28 s)
            ini = max(0, len(golpes) - 2800) if final else 0
            tramo = golpes[ini:ini + 2800]
            suave = [max(tramo[max(0, i - 1):i + 2]) * 0.5 + v * 0.5 for i, v in enumerate(tramo)]
            mejor = (0.0, float(lag), 0.0)
            for paso in range(-30, 31):
                l = lag * (1 + paso * 0.001)
                for f in range(int(l)):
                    idx = [int(f + k * l + 0.5) for k in range(int((len(suave) - f - 1.5) / l))]
                    if idx:
                        valor = sum(map(suave.__getitem__, idx)) / len(idx)
                        if valor > mejor[0]:
                            mejor = (valor, l, f)
            fuerza, lag, fase = mejor
            # Sin un pulso claro es mejor no forzar la sincronía
            if fuerza < 1.8 * (sum(suave) / len(suave)):
                return None
            res = (6000.0 / lag, desfase + (ini + fase + 1) * 0.01)
        except Exception as ex:
            ultimo_error_dj[0] = str(ex)[:70]
            return None
        analisis_dj[(ruta, final)] = res
        return res

    def _preparar_dj():
        """Decide cuál es la siguiente canción local y analiza las dos."""
        if not (0 <= indice_actual < len(canciones_locales)):
            return
        actual = canciones_locales[indice_actual]
        if not cola_usuario:
            activos = _indices_activos()
            if modo_aleatorio:
                libres = [i for i in activos if i != indice_actual and canciones_locales[i] not in sonadas]
                if not libres:
                    return
                cola_usuario.append(canciones_locales[random.choice(libres)])
                siguiente = cola_usuario[0]
            else:
                despues = [i for i in activos if i > indice_actual]
                siguiente = canciones_locales[despues[0] if despues else activos[0]]
        else:
            siguiente = cola_usuario[0]
        _analizar_ritmo(_clave(actual), True)
        _analizar_ritmo(_clave(siguiente), False)

    async def _posicion_s(reproductor):
        try:
            p = await asyncio.wait_for(reproductor.get_current_position(), timeout=1.0)
            return (p.in_milliseconds if hasattr(p, "in_milliseconds") else int(p or 0)) / 1000.0
        except Exception:
            ms, cuando = posiciones_platos[id(reproductor)]
            return ms / 1000.0 + (time.monotonic() - cuando) * (reproductor.playback_rate or 1.0)

    def _volumen_plato(reproductor, amp):
        amp = max(0.0, min(1.0, amp)) * _volumen_usuario()
        # mpv usa volumen cúbico (0-100); el otro motor, lineal (0-1)
        reproductor.volume = round(100.0 * amp ** (1.0 / 3.0), 1) if es_android and video_player else round(amp, 3)
        reproductor.update()

    def _estado_dj(texto):
        lbl_estado_dj.value = texto
        if not app_en_segundo_plano:
            try:
                lbl_estado_dj.update()
            except Exception:
                pass

    def _anotar_posicion(ms):
        nonlocal pos_activa_ms
        pos_activa_ms = ms

    async def _ejecutar_transicion_global_pista():
        nonlocal en_transicion_global, transicion_programada, ignorar_estados_hasta, cambio_por_fundido
        nonlocal audio_player, audio_reserva, video_player, plato_b, saliente, pos_activa_ms

        if en_transicion_global or not transicion_activa or not esta_reproduciendo:
            transicion_programada = False
            return

        en_transicion_global = True
        ignorar_estados_hasta = time.monotonic() + float(segundos_transicion) + 8.0
        duracion = max(2.0, min(20.0, float(segundos_transicion)))
        factor = 1.0 + pitch_porcentaje / 100.0
        maximo_saliente = slider_progreso.max
        es_local = not modo_video_yt and 0 <= indice_actual < len(canciones_locales)
        ruta_sale = _clave(canciones_locales[indice_actual]) if es_local else None
        ratio, cola, mi_token = 1.0, None, token_reproduccion
        try:
            # La saliente NO se toca: sigue en su plato y la nueva carga en el otro
            if video_player:
                cola = video_player
                video_player, plato_b = plato_b, video_player
                _mostrar_plato_activo()
            else:
                cola = audio_player
                audio_player, audio_reserva = audio_reserva, audio_player
            nuevo = video_player or audio_player
            saliente = cola
            pos_activa_ms = 0
            _aplicar_ganancia(0.0)
            nuevo.playback_rate = factor
            nuevo.update()

            token_antes = token_reproduccion
            cambio_por_fundido = True
            try:
                await siguiente_cancion(None, auto=True)
            finally:
                cambio_por_fundido = False
            if token_reproduccion == token_antes:
                # No había siguiente: se deja terminar la actual
                if es_android and video_player:
                    video_player, plato_b = plato_b, video_player
                    _mostrar_plato_activo()
                else:
                    audio_player, audio_reserva = audio_reserva, audio_player
                cola = None
                return
            mi_token = token_reproduccion

            # No empezar a cruzar hasta que la nueva suene de verdad
            limite = time.monotonic() + 6.0
            while pos_activa_ms <= 0 and time.monotonic() < limite:
                await asyncio.sleep(0.05)

            ritmo_sale = ritmo_entra = None
            if modo_dj and es_local and not modo_video_yt and 0 <= indice_actual < len(canciones_locales):
                ritmo_sale = analisis_dj.get((ruta_sale, True))
                ritmo_entra = analisis_dj.get((_clave(canciones_locales[indice_actual]), False))
                if not (ritmo_sale and ritmo_entra):
                    _estado_dj("DJ: análisis no disponible, fundido suave" +
                               (f" ({ultimo_error_dj[0]})" if ultimo_error_dj[0] else ""))
                else:
                    # Igualar tempos (admite mitad o doble) con un ajuste máximo del 8 %
                    r = ritmo_sale[0] / ritmo_entra[0]
                    r = min((r, r * 2, r / 2), key=lambda v: abs(v - 1))
                    if abs(r - 1) > 0.08:
                        _estado_dj(f"DJ: tempos muy distintos ({ritmo_sale[0]:.0f} y {ritmo_entra[0]:.0f} BPM), fundido suave")
                        ritmo_sale = ritmo_entra = None
                    else:
                        ratio = r
                        _estado_dj(f"DJ: {ritmo_entra[0]:.0f} → {ritmo_entra[0] * r:.0f} BPM, golpes sincronizados")
            sincronizar = bool(ritmo_sale and ritmo_entra)

            async def _leer(reproductor):
                antes = time.monotonic()
                pos = await _posicion_s(reproductor)
                return pos, (antes + time.monotonic()) / 2

            async def _desfase_s():
                """Segundos que la entrante va por detrás del golpe (mediana de 3 lecturas)."""
                muestras = []
                for _ in range(3):
                    sale, t_sale = await _leer(cola)
                    entra, t_entra = await _leer(nuevo)
                    # Referir las dos posiciones al mismo instante
                    sale += (t_entra - t_sale) * (cola.playback_rate or 1.0)
                    dif = ((sale - ritmo_sale[1]) * ritmo_sale[0] / 60
                           - (entra - ritmo_entra[1]) * ritmo_entra[0] / 60 + 0.5) % 1 - 0.5
                    muestras.append((dif * 60.0 / ritmo_entra[0], entra))
                return sorted(muestras)[1]

            def _velocidad(correccion=0.0):
                nuevo.playback_rate = factor * ratio * (1 + correccion)
                nuevo.update()

            if sincronizar:
                _velocidad()
                pulso = 60.0 / (ritmo_sale[0] * factor)
                duracion = max(8, round(duracion / pulso / 4) * 4) * pulso
                try:  # cuadrar los golpes con la entrante todavía muda
                    limite = time.monotonic() + 3.0
                    ha_saltado = False
                    while time.monotonic() < limite and mi_token == token_reproduccion:
                        await asyncio.sleep(0.25)
                        error, entra = await _desfase_s()
                        if abs(error) < 0.015:
                            break
                        if abs(error) > 0.2 and not ha_saltado:
                            ha_saltado = True
                            await nuevo.seek(ft.Duration(milliseconds=max(0, int((entra + error) * 1000))))
                        else:
                            _velocidad(max(-0.08, min(0.08, error * 0.8)))
                    _velocidad()
                except Exception:
                    _velocidad()

            # Esperar al punto exacto de mezcla
            while (mi_token == token_reproduccion and esta_reproduciendo
                   and (maximo_saliente / 1000.0 - await _posicion_s_segura(cola, maximo_saliente, duracion)) / factor > duracion + 0.4):
                await asyncio.sleep(0.1)

            # La saliente ha seguido sonando: no pasar de lo que le queda
            restante = (maximo_saliente / 1000.0 - await _posicion_s_segura(cola, maximo_saliente, duracion)) / factor
            duracion = max(1.5, min(duracion, restante - 0.2))

            inicio = time.monotonic()
            ultimo_ajuste = 0.0
            while transicion_activa and esta_reproduciendo and mi_token == token_reproduccion:
                x = min(1.0, (time.monotonic() - inicio) / duracion)
                # Potencia constante: el volumen conjunto se percibe estable
                if sincronizar:
                    # Como en una mesa: entra de fondo, relevo en el centro y salida limpia
                    def _s(a, b):
                        t = max(0.0, min(1.0, (x - a) / (b - a)))
                        return t * t * (3 - 2 * t)
                    entra_vol = 0.65 * _s(0.0, 0.35) + 0.35 * _s(0.42, 0.58)
                    sale_vol = 1.0 - 0.35 * _s(0.42, 0.58) - 0.65 * _s(0.62, 1.0)
                else:
                    entra_vol, sale_vol = math.sin(x * math.pi / 2), math.cos(x * math.pi / 2)
                _aplicar_ganancia(entra_vol)
                _volumen_plato(cola, sale_vol)
                if x >= 1.0:
                    break
                if sincronizar and x < 0.7 and time.monotonic() - ultimo_ajuste >= 1.0:
                    ultimo_ajuste = time.monotonic()
                    try:  # empujón suave de velocidad, como un DJ con el plato
                        error, _ = await _desfase_s()
                        # Margen muerto de 20 ms para que la velocidad no "baile"
                        _velocidad(max(-0.015, min(0.015, error * 0.4)) if abs(error) > 0.02 else 0.0)
                    except Exception:
                        pass
                await asyncio.sleep(0.05)
        finally:
            if cola:
                try:
                    await cola.pause()
                    _volumen_plato(cola, 1.0)
                except Exception:
                    pass
            saliente = None
            _aplicar_ganancia(1.0)
            if ratio != 1.0:
                # Devolver poco a poco la nueva canción a su velocidad
                motor = video_player or audio_player
                for paso in range(1, 25):
                    if not esta_reproduciendo or token_reproduccion != mi_token:
                        break
                    motor.playback_rate = factor * (ratio + (1 - ratio) * paso / 24)
                    motor.update()
                    await asyncio.sleep(0.25)
                motor.playback_rate = factor
                motor.update()
            ignorar_estados_hasta = time.monotonic() + 1.0
            en_transicion_global = False
            transicion_programada = False

    async def _posicion_s_segura(reproductor, maximo_ms, duracion):
        try:
            return await _posicion_s(reproductor)
        except Exception:
            return maximo_ms / 1000.0 - duracion

    async def on_video_position_change(e):
        nonlocal ultimo_guardado_pos, indice_actual, indice_video_yt, url_stream_actual, ignorar_estados_hasta
        if lbl_tiempo.value == "EN DIRECTO":
            if panel_lyrics_abierto and lineas_lrc_actuales and inicio_lyrics_radio_ms > 0:
                pos_estimada_ms = int((time.monotonic() * 1000.0) - inicio_lyrics_radio_ms)
                actualizar_resaltado_lyrics(pos_estimada_ms)
            return
        pos_ms = e.data.in_milliseconds if hasattr(e.data, "in_milliseconds") else int(e.data or 0)
        pos_ms = max(0, pos_ms)
        posiciones_platos[id(e.control)] = (pos_ms, time.monotonic())
        if e.control is not video_player:
            return
        _anotar_posicion(pos_ms)

        if (
            esta_reproduciendo
            and not radio_actual_url
            and not cambiando_pista
            and not arrastrando_slider
            and time.monotonic() >= ignorar_estados_hasta
            and slider_progreso.max > 15000
            and slider_progreso.value > (slider_progreso.max - 3000)
            and pos_ms < 1500
        ):
            ignorar_estados_hasta = time.monotonic() + 3.0
            if not modo_video_yt and not (modo_aleatorio or modo_repetir == "one" or cola_usuario or solo_gustan or lista_activa):
                activos = _indices_activos()
                despues = [i for i in activos if i > indice_actual]
                if despues:
                    indice_actual = despues[0]
                    nombre_sig = canciones_locales[indice_actual]
                    lbl_cancion_actual.value = os.path.splitext(nombre_sig)[0]
                    slider_progreso.value = 0
                    slider_progreso.max = 100
                    registrar_en_historial(lbl_cancion_actual.value, "local", os.path.join(ruta_actual, nombre_sig))
                    page.run_task(actualizar_notificacion_bloqueo)
                    if not app_en_segundo_plano:
                        actualizar_lista_ui()
                    return
            page.run_task(siguiente_cancion, None, True)
            return




            if modo_aleatorio or modo_repetir == "one" or cola_usuario or solo_gustan or lista_activa:
                # La lista nativa avanza en orden: imponer aleatorio / repetir una
                ignorar_estados_hasta = time.monotonic() + 3.0
                page.run_task(siguiente_cancion, None, True)
                return

            if modo_video_yt and videos_yt_actuales and (indice_video_yt + 1) < len(videos_yt_actuales):
                indice_video_yt += 1
                v_sig, tit_sig = videos_yt_actuales[indice_video_yt]
                url_stream_actual = v_sig
                lbl_cancion_actual.value = tit_sig
                lbl_video_mini.value = tit_sig
                slider_progreso.value = 0
                slider_progreso.max = 100
                registrar_en_historial(tit_sig, "stream", v_sig)
                page.run_task(actualizar_notificacion_bloqueo, titulo_custom=tit_sig)
                page.run_task(precargar_siguiente_yt, token_cola_stream)

        if not arrastrando_slider:
            if slider_progreso.max > 1000:
                slider_progreso.value = min(pos_ms, slider_progreso.max)
                lbl_tiempo.value = f"{formatear_tiempo(pos_ms)} / {formatear_tiempo(slider_progreso.max)}"
                _comprobar_transicion_global(pos_ms)

                if (
                    esta_reproduciendo
                    and not radio_actual_url
                    and not cambiando_pista
                    and not en_transicion_global
                    and time.monotonic() >= ignorar_estados_hasta
                    and (slider_progreso.max - 500) <= pos_ms <= (slider_progreso.max + 1500)
                ):
                    ignorar_estados_hasta = time.monotonic() + 3.0
                    page.run_task(siguiente_cancion, None, True)

            else:
                slider_progreso.value = 0
                lbl_tiempo.value = f"{formatear_tiempo(pos_ms)} / --:--"


            ahora = time.monotonic()
            if esta_reproduciendo and not modo_video_yt and (ahora - ultimo_guardado_pos) >= 3.0:
                ultimo_guardado_pos = ahora
                page.run_task(guardar_estado_reproduccion, pos_ms)
            if panel_lyrics_abierto and lineas_lrc_actuales:
                actualizar_resaltado_lyrics(pos_ms)
            if not app_en_segundo_plano:
                try:
                    slider_progreso.update()
                    lbl_tiempo.update()
                    if tabs.selected_index == 6:
                        slider_progreso_coche.max = slider_progreso.max
                        slider_progreso_coche.value = slider_progreso.value
                        lbl_tiempo_coche.value = lbl_tiempo.value
                        slider_progreso_coche.update()
                        lbl_tiempo_coche.update()
                except Exception:
                    pass

    async def on_video_duration_change(e):
        if e.control is not video_player:
            return
        _aplicar_ganancia(ganancia_fade)
        dur_ms = e.data.in_milliseconds if hasattr(e.data, "in_milliseconds") else int(e.data or 0)
        if dur_ms > 1000:
            slider_progreso.max = dur_ms
            if slider_progreso.value > dur_ms:
                slider_progreso.value = 0
            lbl_tiempo.value = f"{formatear_tiempo(slider_progreso.value)} / {formatear_tiempo(dur_ms)}"
            if not app_en_segundo_plano:
                page.update()


    ultimo_reintento_radio = 0.0

    async def on_video_complete(e):
        nonlocal esta_reproduciendo, ignorar_estados_hasta, ultimo_reintento_radio
        if e.control is not video_player:
            return
        ahora = time.monotonic()
        if lbl_tiempo.value == "EN DIRECTO" and radio_actual_url and not pausado_por_usuario:
            if (ahora - ultimo_reintento_radio) < 8.0:
                lbl_estado_radio.value = f"⚠ '{radio_actual_nombre}' se ha cortado o no es compatible."
                await detener_radio_activa()
                page.update()
                return
            ultimo_reintento_radio = ahora
            await reproducir_radio(radio_actual_nombre, radio_actual_url)
            return

        if cambiando_pista or en_transicion_global or ahora < ignorar_estados_hasta:
            return

        ignorar_estados_hasta = ahora + 1.0
        esta_reproduciendo = False
        await siguiente_cancion(None, auto=True)






    MODOS_SONIDO = {
        "original": ("Original", {}),
        "nivelado": ("Volumen nivelado", {"af": "lavfi=[dynaudnorm=f=250:g=15:p=0.95]"}),
        "graves": ("Más graves", {"af": "lavfi=[bass=g=6:f=100,alimiter=limit=0.95]"}),
        "voz": ("Voz clara", {"af": "lavfi=[equalizer=f=3000:t=q:w=1:g=4,alimiter=limit=0.95]"}),
        "vinilo": ("Vinilo DJ", {"audio-pitch-correction": False}),
    }
    ruta_modo_sonido = os.path.join(raiz_assets, ".modo_sonido.txt")
    try:
        with open(ruta_modo_sonido, encoding="utf-8") as fh:
            modo_sonido = fh.read().strip()
    except OSError:
        modo_sonido = "original"
    if modo_sonido not in MODOS_SONIDO:
        modo_sonido = "original"

    extra_video = {}
    if ftv:
        try:
            props = {"gapless-audio": True, "replaygain": "track"}
            props.update(MODOS_SONIDO[modo_sonido][1])
            extra_video["configuration"] = ftv.VideoConfiguration(mpv_properties=props)
        except (TypeError, AttributeError):
            pass  # versión de flet-video sin mpv_properties

    nativas = {}   # id(reproductor) -> pistas que tiene cargadas

    async def _cargar_en_video(recurso, tramo=None):
        """Carga una pista (y las siguientes si hay tramo) de forma segura en Android."""
        motor = video_player
        cargadas = nativas.get(id(motor), [])

        if tramo and recurso in cargadas and len(cargadas) == len(motor.playlist or []):
            pos = cargadas.index(recurso)
            if cargadas[pos:pos + len(tramo[:5])] == tramo[:5]:
                await asyncio.wait_for(motor.jump_to(pos), timeout=4.0)
                await asyncio.wait_for(motor.play(), timeout=4.0)
                return

        nativas.pop(id(motor), None)
        lista_medias = [ftv.VideoMedia(resource=recurso)]
        for siguiente in (tramo or [])[1:]:
            lista_medias.append(ftv.VideoMedia(resource=siguiente))

        motor.playlist = lista_medias
        if not app_en_segundo_plano:
            motor.update()
        await asyncio.sleep(0.08)
        await asyncio.wait_for(motor.jump_to(0), timeout=4.0)
        await asyncio.wait_for(motor.play(), timeout=4.0)
        nativas[id(motor)] = [recurso] + list((tramo or [])[1:])



    def _crear_plato():
        plato = ftv.Video(
        **extra_video,
        playlist=[],
        playlist_mode=ftv.PlaylistMode.NONE,
        aspect_ratio=16 / 9,
        autoplay=True,
        expand=True,
        fill_color=ft.Colors.BLACK,
        on_position_change=on_video_position_change,
        on_duration_change=on_video_duration_change,
        on_complete=on_video_complete,
        )
        # Por defecto flet-video pausa al bloquear la pantalla o salir de la app
        plato.pause_upon_entering_background_mode = False
        return plato

    video_player = _crear_plato() if (ftv and es_android) else None
    plato_b = _crear_plato() if video_player else None
    capas_platos = [
        ft.Container(content=p, left=0, top=0, right=0, bottom=0, opacity=o)
        for p, o in ((video_player, 1), (plato_b, 0)) if p
    ]

    def _mostrar_plato_activo():
        for capa in capas_platos:
            capa.opacity = 1 if capa.content is video_player else 0
        if not app_en_segundo_plano:
            box_video_surface.update()





    lbl_video_mini = ft.Text("", size=12, weight=ft.FontWeight.BOLD, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS, expand=True)
    fila_cabecera_video = ft.Row([
        lbl_video_mini,
        ft.IconButton(
            icon=ft.Icons.CLOSE,
            icon_size=18,
            tooltip="Cerrar vídeo",
            on_click=lambda e: page.run_task(cerrar_reproductor_video, e),
        ),
    ], spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER, visible=False)

    box_video_surface = ft.Container(
        height=1,
        width=1,
        opacity=0,
        border_radius=6,
        clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
        content=ft.Stack(capas_platos) if capas_platos else ft.Container(),
    )

    contenedor_video_mini = ft.Container(
        visible=bool(video_player),
        bgcolor=ft.Colors.TRANSPARENT,
        border_radius=8,
        padding=0,
        content=ft.Column([fila_cabecera_video, box_video_surface], spacing=4),
    )

    def configurar_modo_visual_video(mostrar_video):
        nonlocal modo_video_yt
        modo_video_yt = mostrar_video
        fila_cabecera_video.visible = mostrar_video
        if mostrar_video:
            contenedor_video_mini.bgcolor = ft.Colors.BLACK
            contenedor_video_mini.padding = 6
            contenedor_video_mini.border = ft.Border.all(1, ft.Colors.GREY_800)
            box_video_surface.height = 180
            box_video_surface.width = None
            box_video_surface.opacity = 1
        else:
            contenedor_video_mini.bgcolor = ft.Colors.TRANSPARENT
            contenedor_video_mini.padding = 0
            contenedor_video_mini.border = None
            box_video_surface.height = 1
            box_video_surface.width = 1
            box_video_surface.opacity = 0

    async def cerrar_reproductor_video(e=None):
        nonlocal esta_reproduciendo
        if video_player and modo_video_yt:
            try:
                await video_player.pause()
                video_player.playlist = []
            except Exception:
                pass
            esta_reproduciendo = False
            btn_play_pause.icon = ft.Icons.PLAY_CIRCLE_FILLED_ROUNDED
        configurar_modo_visual_video(False)
        page.update()



    # Añade este diccionario justo encima de async def reproducir_video_youtube:
    cache_streams_yt = {}
    
    cache_streams_yt = {}
    descargas_en_curso_yt = {}
    _locks_cache_yt = {}
    _locks_cache_yt_guard = threading.Lock()
    
    def _descargar_audio_respaldo_publico(termino_busqueda, carpeta_cache):
        ctx = ssl.create_default_context()
        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/136.0.0.0 Safari/537.36"
        q_enc = urllib.parse.quote(termino_busqueda)
        hash_id = hashlib.md5(termino_busqueda.encode("utf-8", errors="ignore")).hexdigest()[:12]

        # 1. AUDIUS API
        try:
            url_aud = "https://" + "discoveryprovider.audius.co/v1/tracks/search?query=" + q_enc + "&app_name=ARPlayer"
            req_a = urllib.request.Request(url_aud, headers={"User-Agent": ua, "Accept": "application/json"})
            with urllib.request.urlopen(req_a, timeout=7, context=ctx) as resp_a:
                tracks_a = (json.loads(resp_a.read().decode("utf-8", errors="ignore")).get("data") or [])
            for tr in tracks_a[:4]:
                tid = tr.get("id")
                if not tid:
                    continue
                stream_aud = "https://" + f"discoveryprovider.audius.co/v1/tracks/{tid}/stream?app_name=ARPlayer"
                ruta_mp3 = os.path.join(carpeta_cache, f"aud_{tid}.mp3")
                req_dl = urllib.request.Request(stream_aud, headers={"User-Agent": ua})
                with urllib.request.urlopen(req_dl, timeout=12, context=ctx) as r_dl, open(ruta_mp3, "wb") as f_out:
                    f_out.write(r_dl.read())
                if os.path.isfile(ruta_mp3) and os.path.getsize(ruta_mp3) > 25000:
                    dur_ms = int((tr.get("duration") or 0) * 1000)
                    if dur_ms < 110000:
                        continue
                    tit = f"{(tr.get('user') or {}).get('name', '')} - {tr.get('title', termino_busqueda)}".strip(" -")
                    return ruta_mp3, tit, dur_ms

        except Exception:
            pass

        # 2. INTERNET ARCHIVE
        try:
            q_ia = urllib.parse.quote(f'title:("{termino_busqueda}") AND mediatype:(audio)')
            url_ia = "https://" + "archive.org/advancedsearch.php?q=" + q_ia + "&fl[]=identifier,title&rows=3&page=1&output=json"
            req_ia = urllib.request.Request(url_ia, headers={"User-Agent": ua})
            with urllib.request.urlopen(req_ia, timeout=7, context=ctx) as r_ia:
                docs = (((json.loads(r_ia.read().decode("utf-8", errors="ignore")).get("response") or {}).get("docs")) or [])
            for doc in docs:
                ident = doc.get("identifier")
                if not ident:
                    continue
                meta_url = "https://" + f"archive.org/metadata/{ident}/files"
                with urllib.request.urlopen(urllib.request.Request(meta_url, headers={"User-Agent": ua}), timeout=6, context=ctx) as r_m:
                    files = json.loads(r_m.read().decode("utf-8", errors="ignore")).get("result") or []
                mp3_files = [f.get("name") for f in files if (f.get("name") or "").lower().endswith((".mp3", ".m4a", ".ogg"))]
                if mp3_files:
                    dl_ia = "https://" + f"archive.org/download/{ident}/{urllib.parse.quote(mp3_files[0])}"
                    ruta_ia = os.path.join(carpeta_cache, f"ia_{hash_id}.mp3")
                    with urllib.request.urlopen(urllib.request.Request(dl_ia, headers={"User-Agent": ua}), timeout=12, context=ctx) as r_f, open(ruta_ia, "wb") as f_out:
                        f_out.write(r_f.read(15 * 1024 * 1024))
                    if os.path.isfile(ruta_ia) and os.path.getsize(ruta_ia) > 25000:
                        return ruta_ia, doc.get("title") or termino_busqueda, 0
        except Exception:
            pass

        return None, "", 0



    # def _descargar_a_cache_sync_impl(url_objetivo):
        # ahora = time.monotonic()
        # if url_objetivo in cache_streams_yt:
            # src_cache, tit_cache, dur_cache, expira = cache_streams_yt[url_objetivo]
            # ruta_real = os.path.join(raiz_assets, src_cache.lstrip("/")) if src_cache.startswith("/.stream_cache") else src_cache
            # if ahora < expira and os.path.isfile(ruta_real) and os.path.getsize(ruta_real) > 10000:
                # return src_cache, tit_cache, dur_cache

        # carpeta_cache = os.path.join(raiz_assets, ".stream_cache")
        # os.makedirs(carpeta_cache, exist_ok=True)
        # try:
            # archivos_c = sorted(
                # [os.path.join(carpeta_cache, f) for f in os.listdir(carpeta_cache) if os.path.isfile(os.path.join(carpeta_cache, f))],
                # key=os.path.getmtime,
            # )
            # tamano_total = sum(os.path.getsize(f) for f in archivos_c)
            # limite_bytes = 600 * 1024 * 1024
            # while archivos_c and (tamano_total > limite_bytes or len(archivos_c) > 25):
                # viejo = archivos_c.pop(0)
                # tamano_total -= os.path.getsize(viejo)
                # os.remove(viejo)
        # except Exception:
            # pass

        # es_busqueda = url_objetivo.startswith("ytsearch")
        # termino_limpio = re.sub(r"^ytsearch\d*:", "", url_objetivo).strip()
        # consulta_real = f"ytsearch3:{termino_limpio} audio" if es_busqueda else url_objetivo

        # info_descargada = None
        # ydl_usado = None

        # # 1. Priorizar descarga directa HTTP (sin fragmentos HLS) para máxima velocidad y compatibilidad Web/Android
        # for clientes in list(clientes_yt_orden):
            # if info_descargada:
                # break
            # opts = {
                # "format": "bestaudio[ext=m4a][protocol^=http]/bestaudio[protocol^=http]/bestaudio[ext=m4a]/bestaudio/best/b",
                # "quiet": True,
                # "no_warnings": True,
                # "logger": _LoggerSilencioso(),
                # "nocheckcertificate": False,
                # "noplaylist": True,
                # "continuedl": True,
                # "overwrites": False,
                # "file_access_retries": 3,
                # "fragment_retries": 5,
                # "concurrent_fragment_downloads": MAX_DESCARGAS_FRAGMENTOS,
                # "ignoreerrors": True,
                # "socket_timeout": 15,
                # "retries": 3,
                # "extractor_retries": 3,
                # "outtmpl": os.path.join(carpeta_cache, "%(id)s.%(ext)s"),
                # "extractor_args": {"youtube": {"player_client": clientes}},
            # }

            # try:
                # with yt_dlp.YoutubeDL(opts) as ydl:
                    # info = ydl.extract_info(consulta_real, download=False)
                    # if info and "entries" in info:
                        # entries = [e for e in (info.get("entries") or []) if e and (e.get("webpage_url") or e.get("url"))]
                        # if " min)" not in termino_limpio:
                            # normales = [e for e in entries if 45 <= (e.get("duration") or 180) <= 720]
                            # if normales:
                                # entries = normales + [e for e in entries if e not in normales]
                        # for cand in entries[:3]:
                            # u_cand = cand.get("webpage_url") or cand.get("url")
                            # res_dl = ydl.extract_info(u_cand, download=True)
                            # if res_dl:
                                # info_descargada = res_dl
                                # ydl_usado = ydl
                                # break
                    # elif info:
                        # res_dl = ydl.extract_info(url_objetivo, download=True)
                        # if res_dl:
                            # info_descargada = res_dl
                            # ydl_usado = ydl
                # if info_descargada and clientes in clientes_yt_orden and clientes_yt_orden[0] != clientes:
                    # clientes_yt_orden.remove(clientes)
                    # clientes_yt_orden.insert(0, clientes)
            # except Exception:
                # continue


      

        # # 2. Respaldo en SoundCloud verificando que coincida el título/artista
        # if not info_descargada and es_busqueda and termino_limpio:
            # palabras_clave = [p for p in re.findall(r"[a-z0-9]{3,}", termino_limpio.lower()) if p not in ("official", "audio", "video", "remix", "feat")]
            # opts_sc = {
                # "format": "bestaudio/best",
                # "quiet": True,
                # "no_warnings": True,
                # "nocheckcertificate": False,
                # "noplaylist": True,
                # "continuedl": True,
                # "overwrites": False,
                # "file_access_retries": 3,
                # "fragment_retries": 5,
                # "ignoreerrors": True,
                # "socket_timeout": 12,
                # "retries": 2,
                # "extractor_retries": 2,
                # "outtmpl": os.path.join(carpeta_cache, "sc_%(id)s.%(ext)s"),
            # }
            # try:
                # with yt_dlp.YoutubeDL(opts_sc) as ydl_sc:
                    # info_sc = ydl_sc.extract_info(f"scsearch3:{termino_limpio}", download=False)
                    # entries_sc = [e for e in ((info_sc or {}).get("entries") or []) if e and e.get("webpage_url")]
                    # for cand_sc in entries_sc:
                        # tit_sc = (cand_sc.get("title") or "").lower()
                        # if palabras_clave and not any(p in tit_sc for p in palabras_clave[:2]):
                            # continue
                        # res_sc = ydl_sc.extract_info(cand_sc["webpage_url"], download=True)
                        # if res_sc:
                            # info_descargada = res_sc
                            # ydl_usado = ydl_sc
                            # break
            # except Exception:
                # pass

        # if info_descargada and ydl_usado:
            # ruta_local = ydl_usado.prepare_filename(info_descargada)
            # if not os.path.isfile(ruta_local):
                # vid_id = str(info_descargada.get("id") or "")
                # for f in os.listdir(carpeta_cache):
                    # if vid_id and vid_id in f and not f.endswith(".part"):
                        # ruta_local = os.path.join(carpeta_cache, f)
                        # break
            # if os.path.isfile(ruta_local) and os.path.getsize(ruta_local) > 10000:
                # src_final = ruta_local if os.path.exists("/storage/emulated/0") else f"/.stream_cache/{os.path.basename(ruta_local)}"
                # tit_final = info_descargada.get("title", "")
                # dur_final = int((info_descargada.get("duration") or 0) * 1000)
                # cache_streams_yt[url_objetivo] = (src_final, tit_final, dur_final, time.monotonic() + 14400)
                # return src_final, tit_final, dur_final

        # return None, "", 0
   


   
    # def _descargar_a_cache_sync_impl(url_objetivo):
        # ahora = time.monotonic()
        # if url_objetivo in cache_streams_yt:
            # src_cache, tit_cache, dur_cache, expira = cache_streams_yt[url_objetivo]
            # es_local = not src_cache.startswith("http")
            # ruta_real = os.path.join(raiz_assets, src_cache.lstrip("/")) if src_cache.startswith("/.stream_cache") else src_cache
            # if ahora < expira and (not es_local or (os.path.isfile(ruta_real) and os.path.getsize(ruta_real) > 10000)):
                # return src_cache, tit_cache, dur_cache

        # carpeta_cache = os.path.join(raiz_assets, ".stream_cache")
        # os.makedirs(carpeta_cache, exist_ok=True)
        # try:
            # archivos_c = sorted(
                # [os.path.join(carpeta_cache, f) for f in os.listdir(carpeta_cache) if os.path.isfile(os.path.join(carpeta_cache, f))],
                # key=os.path.getmtime,
            # )
            # tamano_total = sum(os.path.getsize(f) for f in archivos_c)
            # while archivos_c and (tamano_total > 600 * 1024 * 1024 or len(archivos_c) > 25):
                # viejo = archivos_c.pop(0)
                # tamano_total -= os.path.getsize(viejo)
                # os.remove(viejo)
        # except Exception:
            # pass

        # es_busqueda = url_objetivo.startswith("ytsearch")
        # termino_limpio = re.sub(r"^ytsearch\d*:", "", url_objetivo).strip()
        # consulta_real = f"ytsearch3:{termino_limpio} audio" if es_busqueda else url_objetivo

        # info_descargada = None
        # ydl_usado = None

        # for clientes in list(clientes_yt_orden):
            # if info_descargada:
                # break
            # opts = {
                # "format": "bestaudio[ext=m4a][protocol^=http]/bestaudio[protocol^=http]/bestaudio[ext=m4a]/bestaudio/best/b",
                # "quiet": True,
                # "no_warnings": True,
                # "logger": _LoggerSilencioso(),
                # "nocheckcertificate": False,
                # "noplaylist": True,
                # "continuedl": True,
                # "overwrites": False,
                # "file_access_retries": 3,
                # "fragment_retries": 5,
                # "concurrent_fragment_downloads": MAX_DESCARGAS_FRAGMENTOS,
                # "ignoreerrors": True,
                # "socket_timeout": 12,
                # "retries": 3,
                # "extractor_retries": 3,
                # "outtmpl": os.path.join(carpeta_cache, "%(id)s.%(ext)s"),
                # "extractor_args": {"youtube": {"player_client": clientes}},
            # }

            # try:
                # with yt_dlp.YoutubeDL(opts) as ydl:
                    # info = ydl.extract_info(consulta_real, download=False)
                    # candidatos = []
                    # if info and "entries" in info:
                        # entries = [e for e in (info.get("entries") or []) if e and (e.get("webpage_url") or e.get("url") or e.get("id"))]
                        # if " min)" not in termino_limpio:
                            # normales = [e for e in entries if 45 <= (e.get("duration") or 180) <= 720]
                            # entries = normales + [e for e in entries if e not in normales]
                        # candidatos = entries[:3]
                    # elif info:
                        # candidatos = [info]

                    # for cand in candidatos:
                        # u_cand = cand.get("webpage_url") or cand.get("url")
                        # if not u_cand and cand.get("id"):
                            # u_cand = f"https://youtube.com{cand.get('id')}"
                        # if not u_cand:
                            # continue
                        # res_dl = ydl.extract_info(u_cand, download=True)
                        # if res_dl:
                            # info_descargada = res_dl
                            # ydl_usado = ydl
                            # break

                # if info_descargada and clientes in clientes_yt_orden and clientes_yt_orden[0] != clientes:
                    # clientes_yt_orden.remove(clientes)
                    # clientes_yt_orden.insert(0, clientes)
            # except Exception:
                # continue

        # # Respaldo automático en SoundCloud si YouTube falla
        # if not info_descargada and es_busqueda and termino_limpio:
            # palabras_clave = [p for p in re.findall(r"[a-z0-9]{3,}", termino_limpio.lower()) if p not in ("official", "audio", "video", "remix", "feat")]
            # opts_sc = {
                # "format": "bestaudio/best",
                # "quiet": True,
                # "no_warnings": True,
                # "nocheckcertificate": False,
                # "noplaylist": True,
                # "ignoreerrors": True,
                # "socket_timeout": 10,
                # "outtmpl": os.path.join(carpeta_cache, "sc_%(id)s.%(ext)s"),
            # }
            # try:
                # with yt_dlp.YoutubeDL(opts_sc) as ydl_sc:
                    # info_sc = ydl_sc.extract_info(f"scsearch3:{termino_limpio}", download=False)
                    # for cand_sc in ((info_sc or {}).get("entries") or []):
                        # if not cand_sc or not cand_sc.get("webpage_url"):
                            # continue
                        # tit_sc = (cand_sc.get("title") or "").lower()
                        # if palabras_clave and not any(p in tit_sc for p in palabras_clave[:2]):
                            # continue
                        # res_sc = ydl_sc.extract_info(cand_sc["webpage_url"], download=True)
                        # if res_sc:
                            # info_descargada = res_sc
                            # ydl_usado = ydl_sc
                            # break
            # except Exception:
                # pass

        # if info_descargada and ydl_usado:
            # ruta_local = ydl_usado.prepare_filename(info_descargada)
            # if not os.path.isfile(ruta_local):
                # vid_id = str(info_descargada.get("id") or "")
                # for f in os.listdir(carpeta_cache):
                    # if vid_id and vid_id in f and not f.endswith(".part"):
                        # ruta_local = os.path.join(carpeta_cache, f)
                        # break
            # if os.path.isfile(ruta_local) and os.path.getsize(ruta_local) > 10000:
                # src_final = ruta_local if os.path.exists("/storage/emulated/0") else f"/.stream_cache/{os.path.basename(ruta_local)}"
                # tit_final = info_descargada.get("title", "")
                # dur_final = int((info_descargada.get("duration") or 0) * 1000)
                # cache_streams_yt[url_objetivo] = (src_final, tit_final, dur_final, time.monotonic() + 14400)
                # return src_final, tit_final, dur_final

        # # Último respaldo público (Audius / Internet Archive)
        # if es_busqueda and termino_limpio:
            # ruta_resp, tit_resp, dur_resp = _descargar_audio_respaldo_publico(termino_limpio, carpeta_cache)
            # if ruta_resp:
                # src_final = ruta_resp if os.path.exists("/storage/emulated/0") else f"/.stream_cache/{os.path.basename(ruta_resp)}"
                # cache_streams_yt[url_objetivo] = (src_final, tit_resp, dur_resp, time.monotonic() + 14400)
                # return src_final, tit_resp, dur_resp

        # return None, "", 0
        

    def _descargar_a_cache_sync_impl(url_objetivo):
        ruta_log_debug = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stream_debug.txt")

        def _log_stream(txt):
            try:
                with open(ruta_log_debug, "a", encoding="utf-8") as fl:
                    fl.write(f"[{time.strftime('%H:%M:%S')}] {txt}\n")
                    fl.flush()
            except Exception:
                pass

        ahora = time.monotonic()
        if url_objetivo in cache_streams_yt:
            src_cache, tit_cache, dur_cache, expira = cache_streams_yt[url_objetivo]
            ruta_real = os.path.join(raiz_assets, src_cache.lstrip("/")) if src_cache.startswith("/.stream_cache") else src_cache
            if ahora < expira and os.path.isfile(ruta_real) and os.path.getsize(ruta_real) > 25000:
                return src_cache, tit_cache, dur_cache

        carpeta_cache = os.path.join(raiz_assets, ".stream_cache")
        os.makedirs(carpeta_cache, exist_ok=True)
        try:
            archivos_c = sorted(
                [os.path.join(carpeta_cache, f) for f in os.listdir(carpeta_cache) if os.path.isfile(os.path.join(carpeta_cache, f))],
                key=os.path.getmtime,
            )
            tamano_total = sum(os.path.getsize(f) for f in archivos_c)
            while archivos_c and (tamano_total > 600 * 1024 * 1024 or len(archivos_c) > 25):
                viejo = archivos_c.pop(0)
                tamano_total -= os.path.getsize(viejo)
                os.remove(viejo)
        except Exception:
            pass

        es_busqueda = url_objetivo.startswith("ytsearch")
        termino_limpio = re.sub(r"^ytsearch\d*:", "", url_objetivo).strip()
        es_sesion_larga = " min)" in termino_limpio
        consulta_real = f"ytsearch5:{termino_limpio} audio" if es_busqueda else url_objetivo
        yt_watch = urllib.parse.urlunsplit(("https", "www." + "youtube" + ".com", "/watch", "", "")) + "?v="

        _log_stream(f"INICIO -> {termino_limpio}")

        info_descargada = None
        ydl_usado = None

        intentos_yt = []
        if not os.path.exists("/storage/emulated/0"):
            intentos_yt.append({"cookies": True, "client": None})
        intentos_yt.extend([
            {"cookies": False, "client": ["android_vr"]},
            {"cookies": False, "client": ["ios"]},
        ])

        import subprocess, shutil

        ytdlp_bin = shutil.which("yt-dlp") or r"C:\Users\Arh\AppData\Local\Programs\Python\Python314\Scripts\yt-dlp.exe"
        if not info_descargada:
            plantilla_out = os.path.join(carpeta_cache, "%(id)s.%(ext)s")
            env_sub = os.environ.copy()
            deno_dir = os.path.join(os.path.expanduser("~"), ".deno", "bin")
            if os.path.isdir(deno_dir):
                env_sub["PATH"] = deno_dir + os.pathsep + env_sub.get("PATH", "")

            cmd = [
                ytdlp_bin,
                "--remote-components", "ejs:github",
                "-f", "bestaudio/best",
                "--no-playlist",
                "--print-json",
                "-o", plantilla_out,
                consulta_real if not es_busqueda else f"ytsearch1:{termino_limpio} audio",
            ]
            if not os.path.exists("/storage/emulated/0"):
                cmd.extend(["--cookies-from-browser", "firefox"])

            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=35, env=env_sub)
                if proc.returncode == 0 and proc.stdout.strip():
                    linea_json = [l for l in proc.stdout.splitlines() if l.strip().startswith("{")][-1]
                    info_descargada = json.loads(linea_json)
                    vid_id = str(info_descargada.get("id") or "")
                    ruta_encontrada = ""
                    for f in os.listdir(carpeta_cache):
                        if vid_id and vid_id in f and not f.endswith(".part"):
                            ruta_encontrada = os.path.join(carpeta_cache, f)
                            break
                    if ruta_encontrada and os.path.isfile(ruta_encontrada):
                        _log_stream(f"OK YT CLI -> {termino_limpio} | dur={info_descargada.get('duration')}s | bytes={os.path.getsize(ruta_encontrada)}")
                        class _YdlDummy:
                            def prepare_filename(self, d):
                                return ruta_encontrada
                        ydl_usado = _YdlDummy()
                    else:
                        info_descargada = None
                        _log_stream(f"FAIL YT CLI NO FILE -> {termino_limpio}")
                else:
                    err_lines = [l for l in (proc.stderr or "").splitlines() if "ERROR:" in l or "WARNING:" in l]
                    _log_stream(f"FAIL YT CLI -> {termino_limpio} | {' | '.join(err_lines[-3:])[:220]}")
            except Exception as err_sub:
                _log_stream(f"FAIL YT SUB -> {termino_limpio} | {err_sub}")







        if not info_descargada and es_busqueda and termino_limpio:
            palabras_clave = [
                p for p in re.findall(r"[a-z0-9]{3,}", termino_limpio.lower())
                if p not in ("official", "audio", "video", "remix", "feat")
            ]
            opts_sc = {
                "format": "bestaudio[protocol^=http]/bestaudio/best",
                "quiet": True,
                "no_warnings": True,
                "nocheckcertificate": False,
                "noplaylist": True,
                "ignoreerrors": True,
                "socket_timeout": 12,
                "outtmpl": os.path.join(carpeta_cache, "sc_%(id)s.%(ext)s"),
            }



            try:
                with yt_dlp.YoutubeDL(opts_sc) as ydl_sc:
                    info_sc = ydl_sc.extract_info(f"scsearch5:{termino_limpio}", download=False)
                    for cand_sc in ((info_sc or {}).get("entries") or []):
                        if not cand_sc or not cand_sc.get("webpage_url"):
                            continue
                        if (cand_sc.get("duration") or 0) < 110:
                            continue
                        tit_sc = (cand_sc.get("title") or "").lower()
                        if palabras_clave and not any(p in tit_sc for p in palabras_clave[:2]):
                            continue

                        res_sc = ydl_sc.extract_info(cand_sc["webpage_url"], download=True)
                        if not res_sc:
                            continue

                        url_stream_sc = str(res_sc.get("url") or "")
                        ruta_sc = ydl_sc.prepare_filename(res_sc)
                        tamano_ok = os.path.isfile(ruta_sc) and os.path.getsize(ruta_sc) > 1_500_000

                        if "/preview/" in url_stream_sc or not tamano_ok:
                            _log_stream(f"SKIP SC PREVIEW -> {termino_limpio} | bytes={os.path.getsize(ruta_sc) if os.path.isfile(ruta_sc) else 0}")
                            if os.path.isfile(ruta_sc):
                                try:
                                    os.remove(ruta_sc)
                                except Exception:
                                    pass
                            continue

                        _log_stream(f"OK SC -> {termino_limpio} | bytes={os.path.getsize(ruta_sc)}")
                        info_descargada = res_sc
                        ydl_usado = ydl_sc
                        break
            except Exception as err_sc:
                _log_stream(f"FAIL SC -> {termino_limpio} | {str(err_sc)[:120]}")

        if info_descargada and ydl_usado:
            ruta_local = ydl_usado.prepare_filename(info_descargada)
            if not os.path.isfile(ruta_local):
                vid_id = str(info_descargada.get("id") or "")
                for f in os.listdir(carpeta_cache):
                    if vid_id and vid_id in f and not f.endswith(".part"):
                        ruta_local = os.path.join(carpeta_cache, f)
                        break
            if os.path.isfile(ruta_local) and os.path.getsize(ruta_local) > 450000:
                src_final = ruta_local if os.path.exists("/storage/emulated/0") else f"/.stream_cache/{os.path.basename(ruta_local)}"
                tit_final = info_descargada.get("title", "")
                dur_final = int((info_descargada.get("duration") or 0) * 1000)
                cache_streams_yt[url_objetivo] = (src_final, tit_final, dur_final, time.monotonic() + 14400)
                return src_final, tit_final, dur_final

        if es_busqueda and termino_limpio:
            ruta_resp, tit_resp, dur_resp = _descargar_audio_respaldo_publico(termino_limpio, carpeta_cache)
            if ruta_resp:
                _log_stream(f"OK PUBLICO -> {termino_limpio} | bytes={os.path.getsize(ruta_resp)}")
                src_final = ruta_resp if os.path.exists("/storage/emulated/0") else f"/.stream_cache/{os.path.basename(ruta_resp)}"
                cache_streams_yt[url_objetivo] = (src_final, tit_resp, dur_resp, time.monotonic() + 14400)
                return src_final, tit_resp, dur_resp

        _log_stream(f"ERROR TOTAL -> {termino_limpio}")
        return None, "", 0






    def _descargar_a_cache_sync(url_objetivo):
        # Single-flight por URL: reproducción y precarga comparten el mismo trabajo.
        with _locks_cache_yt_guard:
            lock = _locks_cache_yt.setdefault(url_objetivo, threading.Lock())
        with lock:
            return _descargar_a_cache_sync_impl(url_objetivo)


    async def obtener_archivo_cache_yt(url_objetivo):
        # Si ya se está precargando esta misma canción en segundo plano, esperar a esa tarea en vez de duplicarla
        if url_objetivo in descargas_en_curso_yt:
            return await descargas_en_curso_yt[url_objetivo]

        # Vídeos de más de 15 min (ASMR, sesiones): se escuchan en directo, sin descargarlos
        if url_objetivo not in cache_streams_yt:
            dato = await asyncio.to_thread(_resolver_directo, url_objetivo)
            if dato and dato[3] > 900_000:
                return _url_local(url_objetivo), dato[2], dato[3]

        tarea = asyncio.create_task(asyncio.to_thread(_descargar_a_cache_sync, url_objetivo))
        descargas_en_curso_yt[url_objetivo] = tarea
        try:
            return await tarea
        finally:
            descargas_en_curso_yt.pop(url_objetivo, None)

    # ---- Reproducción inmediata: enlace directo + descarga en segundo plano ----
    urls_directas = {}     # url pedida -> (enlace, cabeceras, título, ms, caduca)
    proxy_directo = None
    tareas_cache = set()

    ruta_ids_yt = os.path.join(raiz_assets, ".ids_youtube.json")
    try:
        with open(ruta_ids_yt, encoding="utf-8") as fh:
            ids_yt = dict(json.load(fh))
    except (OSError, ValueError, TypeError):
        ids_yt = {}              # búsqueda -> vídeo encontrado (no hay que volver a buscar)
    cerrojos_yt = {}             # evita resolver dos veces a la vez la misma canción
    ydl_por_hilo = threading.local()

    ultimo_error_yt = [""]

    def _enlace_responde(enlace, cabeceras):
        """YouTube a veces entrega enlaces que luego rechaza (403): se comprueba antes."""
        cab = dict(cabeceras)
        cab["Range"] = "bytes=0-1"
        try:
            with urllib.request.urlopen(urllib.request.Request(enlace, headers=cab), timeout=8) as r:
                return r.status in (200, 206)
        except Exception as ex:
            ultimo_error_yt[0] = str(ex)
            return False

    def _resolver_directo(url):
        with cerrojos_yt.setdefault(url, threading.Lock()):
            dato = urls_directas.get(url)
            if dato and time.monotonic() < dato[4]:
                return dato
            if not hasattr(ydl_por_hilo, "ydls"):
                ydl_por_hilo.ydls = {}
            busqueda = url
            if url.startswith("ytsearch"):
                busqueda = "ytsearch1:" + url.split(":", 1)[1] + " audio"
            consulta = ids_yt.get(url) or busqueda
            # Cada "cliente" de YouTube falla en vídeos distintos: se prueban en orden
            for cliente in (None, "android_vr", "ios", "android", "tv", "web_safari"):
                ydl = ydl_por_hilo.ydls.get(cliente)
                if ydl is None:
                    extractor = {"skip": ["hls", "dash", "translated_subs"]}
                    if cliente:
                        extractor["player_client"] = [cliente]
                    ydl = ydl_por_hilo.ydls[cliente] = yt_dlp.YoutubeDL({
                        "format": "bestaudio[ext=m4a][protocol^=http]/bestaudio[protocol^=http]/18/best[protocol^=http]",
                        "quiet": True, "no_warnings": True, "noplaylist": True,
                        "socket_timeout": 10, "logger": _LoggerSilencioso(),
                        "extractor_args": {"youtube": extractor},
                    })
                try:
                    info = ydl.extract_info(consulta, download=False)
                    if "entries" in info:
                        info = next(x for x in info["entries"] if x)
                    enlace = info["url"]
                    cabeceras = dict(info.get("http_headers") or {})
                except Exception as ex:
                    ultimo_error_yt[0] = re.sub(r"\x1b?\[[0-9;]*m", "", str(ex))
                    continue
                if not _enlace_responde(enlace, cabeceras):
                    continue
                dato = (enlace, cabeceras, info.get("title", ""),
                        int((info.get("duration") or 0) * 1000), time.monotonic() + 3600)
                urls_directas[url] = dato
                if url.startswith("ytsearch") and info.get("webpage_url"):
                    ids_yt[url] = info["webpage_url"]
                    try:
                        with open(ruta_ids_yt, "w", encoding="utf-8") as fh:
                            json.dump(dict(ids_yt), fh)
                    except (OSError, RuntimeError):
                        pass
                return dato
            return None

    archivos_web = {}   # clave aleatoria -> ruta del archivo

    def _url_archivo(ruta):
        clave = secrets.token_urlsafe(12)
        archivos_web[clave] = ruta
        return f"http://127.0.0.1:{_puerto_puente()}/f/{clave}"

    def _url_local(url):
        return f"http://127.0.0.1:{_puerto_puente()}/s/{urllib.parse.quote(url, safe='')}"

    def _puerto_puente():
        nonlocal proxy_directo
        if proxy_directo is None:
            from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

            class _Puente(BaseHTTPRequestHandler):
                def log_message(self, *a):
                    pass

                def _enviar_archivo(self, ruta):
                    try:
                        total = os.path.getsize(ruta)
                        ini, fin = 0, total - 1
                        rango = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
                        if rango:
                            ini = int(rango[1])
                            fin = min(int(rango[2] or fin), fin)
                        self.send_response(206 if rango else 200)
                        ext = os.path.splitext(ruta)[1].lower()
                        tipos = {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".flac": "audio/flac", ".wav": "audio/wav"}
                        self.send_header("Content-Type", tipos.get(ext, "audio/ogg" if ext in (".ogg", ".opus") else "audio/webm"))
                        self.send_header("Content-Length", str(fin - ini + 1))
                        self.send_header("Accept-Ranges", "bytes")
                        if rango:
                            self.send_header("Content-Range", f"bytes {ini}-{fin}/{total}")
                        self.send_header("Access-Control-Allow-Origin", "*")
                        self.end_headers()
                        with open(ruta, "rb") as fh:
                            fh.seek(ini)
                            quedan = fin - ini + 1
                            while quedan > 0:
                                trozo = fh.read(min(65536, quedan))
                                if not trozo:
                                    break
                                self.wfile.write(trozo)
                                quedan -= len(trozo)
                    except OSError:
                        pass

                def do_GET(self):
                    if self.path.startswith("/f/"):
                        ruta = archivos_web.get(self.path[3:])
                        if ruta:
                            self._enviar_archivo(ruta)
                        else:
                            self.send_error(404)
                        return
                    self._enviar_remoto(urllib.parse.unquote(self.path[3:]))

                def _enviar_remoto(self, clave):
                    # YouTube frena o corta las descargas grandes: se pide de 1 MB en 1 MB
                    dato = urls_directas.get(clave)
                    if not dato:
                        self.send_error(404)
                        return
                    rango = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
                    pos = int(rango[1]) if rango else 0
                    ultimo = int(rango[2]) if rango and rango[2] else None
                    enviado_cabecera, fallos = False, 0
                    try:
                        while ultimo is None or pos <= ultimo:
                            fin = pos + 1048575
                            if ultimo is not None:
                                fin = min(fin, ultimo)
                            cab = dict(dato[1])
                            cab["Range"] = f"bytes={pos}-{fin}"
                            try:
                                with urllib.request.urlopen(urllib.request.Request(dato[0], headers=cab), timeout=20) as r:
                                    datos = r.read(1048576)
                                    contenido = r.headers.get("Content-Range") or ""
                                    tipo = r.headers.get("Content-Type") or "audio/mp4"
                            except Exception:
                                fallos += 1
                                if fallos > 3:
                                    break
                                urls_directas.pop(clave, None)   # enlace caducado: pedir otro
                                dato = _resolver_directo(clave)
                                if not dato:
                                    break
                                continue
                            fallos = 0
                            if not datos or "/" not in contenido:
                                break
                            if not enviado_cabecera:
                                total = int(contenido.rsplit("/", 1)[1])
                                ultimo = total - 1 if ultimo is None else min(ultimo, total - 1)
                                self.send_response(206 if rango else 200)
                                self.send_header("Content-Type", tipo)
                                self.send_header("Content-Length", str(ultimo - pos + 1))
                                self.send_header("Accept-Ranges", "bytes")
                                if rango:
                                    self.send_header("Content-Range", f"bytes {pos}-{ultimo}/{total}")
                                self.send_header("Access-Control-Allow-Origin", "*")
                                self.end_headers()
                                enviado_cabecera = True
                            self.wfile.write(datos)
                            pos += len(datos)
                        if not enviado_cabecera:
                            self.send_error(502)
                    except OSError:
                        pass  # el reproductor cerró la conexión

            proxy_directo = ThreadingHTTPServer(("127.0.0.1", 0), _Puente)
            proxy_directo.daemon_threads = True
            threading.Thread(target=proxy_directo.serve_forever, daemon=True).start()
        return proxy_directo.server_port

    async def obtener_para_reproducir(url):
        if url in cache_streams_yt:
            return await obtener_archivo_cache_yt(url)
        dato = await asyncio.to_thread(_resolver_directo, url)
        if not dato:
            return await obtener_archivo_cache_yt(url)

        async def _guardar_en_cache():
            await asyncio.sleep(3)  # primero que arranque el sonido
            await obtener_archivo_cache_yt(url)

        tarea = asyncio.create_task(_guardar_en_cache())
        tareas_cache.add(tarea)
        tarea.add_done_callback(tareas_cache.discard)
        return _url_local(url), dato[2], dato[3]

    semaforo_precarga = asyncio.Semaphore(2)

    playlist_stream_cargada = False
    base_idx_stream_nativa = 0
    token_cola_stream = 0

    pistas_en_playlist_nativa = 0

    async def _sincronizar_playlist_stream_nativa(token_esperado=None):
        """Añade a la cola nativa de video_player las pistas siguientes ya cacheadas."""
        nonlocal pistas_en_playlist_nativa
        if token_esperado is not None and token_esperado != token_cola_stream:
            return
        if not video_player or not modo_video_yt or not videos_yt_actuales or transicion_activa:
            return
        try:
            hubo_nuevas = False
            if video_player.playlist is None:
                video_player.playlist = []
            for idx in range(base_idx_stream_nativa + len(video_player.playlist), len(videos_yt_actuales)):
                v_url, _ = videos_yt_actuales[idx]
                if v_url in cache_streams_yt:
                    src_cache, _, _, _ = cache_streams_yt[v_url]
                    await video_player.playlist_add(ftv.VideoMedia(resource=src_cache))
                    pistas_en_playlist_nativa = len(video_player.playlist)
                    hubo_nuevas = True
                else:
                    break
        except Exception:
            pass



    # async def precargar_siguiente_yt(token_esperado=None):
        # if token_esperado is None:
            # token_esperado = token_cola_stream
        # if not videos_yt_actuales or len(videos_yt_actuales) <= 1 or modo_aleatorio:
            # return
        # total = len(videos_yt_actuales)
        # es_sesion_larga = (
            # 0 <= indice_video_yt < total
            # and " min)" in videos_yt_actuales[indice_video_yt][1]
        # )
        # max_salto = 2 if es_sesion_larga else 3
        # indices_siguientes = []
        # for salto in range(1, max_salto):
            # if total > salto:
                # idx = (indice_video_yt + salto) % total
                # if idx not in indices_siguientes:
                    # indices_siguientes.append(idx)

        # async def _precargar_con_limite(url_pista):
            # if token_esperado != token_cola_stream:
                # return
            # async with semaforo_precarga:
                # if token_esperado != token_cola_stream:
                    # return
                # await obtener_archivo_cache_yt(url_pista)
                # if token_esperado == token_cola_stream:
                    # await _sincronizar_playlist_stream_nativa(token_esperado)

        # tareas = [
            # _precargar_con_limite(videos_yt_actuales[idx][0])
            # for idx in indices_siguientes
        # ]
        # if tareas:
            # await asyncio.gather(*tareas, return_exceptions=True)
            
    semaforo_precarga = asyncio.Semaphore(1)

    async def precargar_siguiente_yt(token_esperado=None):
        if not ajustes["precarga"]:
            return
        if token_esperado is None:
            token_esperado = token_cola_stream
        if not videos_yt_actuales or len(videos_yt_actuales) <= 1 or modo_aleatorio:
            return
        total = len(videos_yt_actuales)
        idx_sig = (indice_video_yt + 1) % total
        url_pista = videos_yt_actuales[idx_sig][0]

        await asyncio.sleep(1.5)
        if token_esperado != token_cola_stream:
            return
        async with semaforo_precarga:
            if token_esperado != token_cola_stream:
                return
            await obtener_archivo_cache_yt(url_pista)
            if token_esperado == token_cola_stream:
                await _sincronizar_playlist_stream_nativa(token_esperado)
        if token_esperado == token_cola_stream and total > 2:
            await asyncio.to_thread(_resolver_directo, videos_yt_actuales[(indice_video_yt + 2) % total][0])

            
    def limpiar_temporales_stream():
        carpeta_cache = os.path.join(raiz_assets, ".stream_cache")
        if os.path.isdir(carpeta_cache):
            for archivo in os.listdir(carpeta_cache):
                try:
                    ruta_f = os.path.join(carpeta_cache, archivo)
                    if os.path.isfile(ruta_f):
                        os.remove(ruta_f)
                    elif os.path.isdir(ruta_f):
                        shutil.rmtree(ruta_f, ignore_errors=True)
                except Exception:
                    pass



    async def reproducir_video_youtube(video_url, titulo, idx_lista=None, _intentos_fallidos=0):
        lbl_calidad.value = ""
        nonlocal indice_actual, esta_reproduciendo, indice_video_yt, url_stream_actual, token_reproduccion
        nonlocal modo_video_yt, playlist_local_cargada, playlist_stream_cargada, base_idx_stream_nativa, pistas_en_playlist_nativa, cambiando_pista, ignorar_estados_hasta, token_cola_stream

        token_reproduccion += 1
        mi_token_rep = token_reproduccion

        if idx_lista == 0 or _intentos_fallidos == 0:
            token_cola_stream += 1
        mi_token_cola = token_cola_stream

        cambiando_pista = True
        modo_video_yt = True
        playlist_local_cargada = False
        indice_actual = -1

        await cortar_todo_audio(detener_radio=True)
        if mi_token_rep != token_reproduccion:
            return


        url_stream_actual = video_url
        if idx_lista is not None:
            indice_video_yt = idx_lista

        lbl_cancion_actual.value = f"Cargando: {titulo}..."
        lbl_video_mini.value = titulo
        slider_progreso.value = 0
        slider_progreso.max = 100
        lbl_tiempo.value = "00:00 / 00:00"
        barra_carga_stream.visible = True

        if panel_lyrics_abierto:
            cargar_lyrics_cancion_actual(titulo_custom=titulo)
        if panel_cola_abierto:
            actualizar_lista_cola_ui()
        if panel_caratula_abierto:
            actualizar_panel_caratula()
        if tabs.selected_index == 6:
            actualizar_vista_coche()
        await actualizar_notificacion_bloqueo(titulo_custom=titulo)
        if not app_en_segundo_plano:
            page.update()


        async def _saltar_si_falla(motivo):
            nonlocal cambiando_pista, indice_video_yt
            if mi_token_rep != token_reproduccion:
                return
            cambiando_pista = False
            max_saltos = min(5, len(videos_yt_actuales)) if videos_yt_actuales else 0
            if videos_yt_actuales and len(videos_yt_actuales) > 1 and (_intentos_fallidos + 1) < max_saltos:
                status_busqueda.value = f"Error en '{titulo[:25]}', saltando a la siguiente..."
                lbl_cancion_actual.value = f"Saltando pista no disponible..."
                page.update()
                await asyncio.sleep(0.3)
                if mi_token_rep != token_reproduccion:
                    return
                if modo_aleatorio:
                    candidatos = [i for i in range(len(videos_yt_actuales)) if i != indice_video_yt]
                    siguiente_idx = random.choice(candidatos)
                else:
                    siguiente_idx = (indice_video_yt + 1) % len(videos_yt_actuales)
                indice_video_yt = siguiente_idx
                v_sig, tit_sig = videos_yt_actuales[indice_video_yt]
                await reproducir_video_youtube(
                    v_sig, tit_sig, idx_lista=indice_video_yt, _intentos_fallidos=_intentos_fallidos + 1
                )
            else:
                lbl_cancion_actual.value = "Error al reproducir"
                status_busqueda.value = f"Error: {motivo[:65]}"
                _aviso(f"No se pudo reproducir: {motivo[:160]}")
                page.update()

        try:
            stream_url, titulo_real, dur_yt_ms = await obtener_para_reproducir(video_url)

            # Si el usuario cambió de lista mientras descargaba, abortar esta pista
            if mi_token_rep != token_reproduccion:
                return

            if not stream_url:
                await _saltar_si_falla(ultimo_error_yt[0] or "No se pudo obtener el audio.")
                return

            # Si es una búsqueda de "Para ti", conservar el título limpio de la canción en vez del título sucio de YouTube
            titulo_final = titulo if video_url.startswith("ytsearch") else (titulo_real or titulo)
            lbl_cancion_actual.value = titulo_final
            lbl_video_mini.value = titulo_final
            modo_video_yt = True
            _fijar_duracion(dur_yt_ms if dur_yt_ms > 1000 else 0)
            if dur_yt_ms > 1000:
                slider_progreso.max = dur_yt_ms
                slider_progreso.value = 0
                lbl_tiempo.value = f"00:00 / {formatear_tiempo(dur_yt_ms)}"

            if video_player:
                async with reproduccion_lock:
                    if mi_token_rep != token_reproduccion:
                        return
                    cambiando_pista = True
                    ignorar_estados_hasta = time.monotonic() + 1.5
                    playlist_local_cargada = False

                    try:
                        configurar_modo_visual_video(False)
                        modo_video_yt = True

                        idx_nativo = (indice_video_yt - base_idx_stream_nativa) if indice_video_yt >= base_idx_stream_nativa else -1
                        cola_nativa = video_player.playlist or []
                        if not transicion_activa and 0 <= idx_nativo < len(cola_nativa) and cola_nativa[idx_nativo].resource == stream_url:
                            await video_player.jump_to(idx_nativo)
                            await video_player.play()
                        else:
                            base_idx_stream_nativa = max(0, indice_video_yt)
                            await _cargar_en_video(stream_url)
                            pistas_en_playlist_nativa = 1
                            if mi_token_rep != token_reproduccion:
                                return

                        if pitch_porcentaje != 0.0: 
                            await _aplicar_pitch_al_motor()
                        esta_reproduciendo = True
                        btn_play_pause.icon = ft.Icons.PAUSE_CIRCLE_FILLED_ROUNDED
                        btn_play_pause_coche.icon = ft.Icons.PAUSE_CIRCLE_FILLED_ROUNDED
                        if not app_en_segundo_plano:
                            page.update()
                    finally:
                        await asyncio.sleep(0.25)
                        if mi_token_rep == token_reproduccion:
                            # cambiando_pista = False
                            if mi_token_rep == token_reproduccion: 
                                cambiando_pista = False
                            ignorar_estados_hasta = time.monotonic() + 0.5



            else:
                cambiando_pista = True
                ignorar_estados_hasta = time.monotonic() + 2.5
                try:
                    audio_player.src = stream_url
                    audio_player.update()
                    await asyncio.sleep(0.15)
                    if mi_token_rep != token_reproduccion:
                        return
                    await audio_player.play()
                    if pitch_porcentaje != 0.0:
                        await _aplicar_pitch_al_motor()
                    esta_reproduciendo = True
                    btn_play_pause.icon = ft.Icons.PAUSE_CIRCLE_FILLED_ROUNDED
                    btn_play_pause_coche.icon = ft.Icons.PAUSE_CIRCLE_FILLED_ROUNDED
                    page.update()
                finally:
                    await asyncio.sleep(0.35)
                    if mi_token_rep == token_reproduccion:
                        cambiando_pista = False
                        ignorar_estados_hasta = time.monotonic() + 1.0



            registrar_en_historial(titulo_final, "stream", video_url)
            barra_carga_stream.visible = False
            await actualizar_notificacion_bloqueo(titulo_custom=titulo_final)
            page.run_task(precargar_siguiente_yt, mi_token_cola)

        except Exception as err:
            barra_carga_stream.visible = False
            msg_err = str(err) or type(err).__name__
            await _saltar_si_falla(msg_err)


    async def on_lifecycle_change(e: ft.AppLifecycleStateChangeEvent):
        nonlocal app_en_segundo_plano, ignorar_estados_hasta, pantalla_oculta
        if e.state in (ft.AppLifecycleState.PAUSE, ft.AppLifecycleState.HIDE):
            pantalla_oculta = True
        if e.state in (ft.AppLifecycleState.PAUSE, ft.AppLifecycleState.HIDE, ft.AppLifecycleState.INACTIVE):
            app_en_segundo_plano = True
            if video_player and esta_reproduciendo and not pausado_por_usuario:
                ignorar_estados_hasta = time.monotonic() + 2.5
                if fila_cabecera_video.visible:
                    configurar_modo_visual_video(False)
                    page.update()
                try:
                    await video_player.play()
                except Exception:
                    pass
        elif e.state == ft.AppLifecycleState.RESUME:
            app_en_segundo_plano = False
            pantalla_oculta = False
            _aplicar_ganancia(ganancia_fade)
            try:
                if radio_actual_url:
                    actualizar_resaltado_radios()
                else:
                    actualizar_lista_ui()
                page.update()
            except Exception:
                pass











    page.on_app_lifecycle_state_change = on_lifecycle_change

    def al_cerrar_app(e=None):
        _detener_grabacion_radio_sync()
        limpiar_temporales_stream()
        if page.web and raiz_sesion != raiz_assets and os.path.isdir(raiz_sesion):
            import shutil
            shutil.rmtree(raiz_sesion, ignore_errors=True)


    page.on_disconnect = al_cerrar_app
    if hasattr(page, "window") and hasattr(page.window, "on_event"):
        def _on_window_event(e):
            if e.data == "close":
                limpiar_temporales_stream()
        page.window.on_event = _on_window_event


    def _extraer_yt(consulta, limite):
        opciones = {"extract_flat": "in_playlist", "quiet": True, "no_warnings": True,
                    "ignoreerrors": True, "socket_timeout": 10, "playlistend": limite}
        with yt_dlp.YoutubeDL(opciones) as ydl:
            res = ydl.extract_info(consulta, download=False)
        return [x for x in ((res or {}).get("entries") or []) if x]

    def _url_de_entrada(x, base):
        u = x.get("url") or ""
        return u if u.startswith("http") else "https://www.youtube.com/" + base + (x.get("id") or "")

    def _cola_de_playlist(url):
        return [(_url_de_entrada(x, "watch?v="), x.get("title") or "Sin título")
                for x in _extraer_yt(url, 100)
                if x.get("id") and x.get("title") not in ("[Private video]", "[Deleted video]")]

    def _buscar_cola(consulta, modo):
        if modo == "lista":
            url = ("https://www.youtube.com/results?search_query="
                   + urllib.parse.quote(consulta) + "&sp=EgIQAw%3D%3D")
            for x in _extraer_yt(url, 3):
                cola = _cola_de_playlist(_url_de_entrada(x, "playlist?list="))
                if len(cola) >= 8:
                    return cola
        minimo, maximo = (1200, 36000) if modo == "sets" else (90, 600)
        return [(_url_de_entrada(x, "watch?v="), x.get("title") or consulta)
                for x in _extraer_yt(f"ytsearch30:{consulta}", 30)
                if minimo <= (x.get("duration") or 0) <= maximo]

    async def _lanzar_cola(obtener, nombre, descargar=False):
        nonlocal videos_yt_actuales, indice_video_yt, token_reproduccion
        if not descargar:
            token_reproduccion += 1
        mi_token = token_reproduccion
        lbl_cancion_actual.value = f"Abriendo {nombre}..."
        barra_carga_stream.visible = True
        page.update()
        try:
            cola = await asyncio.to_thread(obtener)
        except Exception:
            cola = []
        if not descargar and mi_token != token_reproduccion:
            return
        if descargar or not cola:
            barra_carga_stream.visible = False
            lbl_cancion_actual.value = f"Descargando {nombre}" if cola else f"No se pudo abrir {nombre}"
            page.update()
            if cola:
                descargar_cola_canciones(cola, nombre)
            return
        videos_yt_actuales = cola
        indice_video_yt = 0
        await reproducir_video_youtube(cola[0][0], cola[0][1], idx_lista=0)

    async def reproducir_playlist_yt(url, nombre):
        await _lanzar_cola(lambda: _cola_de_playlist(url), nombre)

    def buscar_youtube_click(e=None):
        query = busqueda_input.value.strip()
        if not query:
            return
        status_busqueda.value = "Buscando vídeos y colecciones en YouTube..."
        lista_resultados_yt.controls = []
        page.update()

        def tarea_busqueda():
            nonlocal videos_yt_actuales, indice_video_yt
            yt_watch_base = "https" + "://www." + "youtube" + ".com/watch?v="
            yt_playlist_base = "https" + "://www." + "youtube" + ".com/playlist?list="
            yt_img_base = "https" + "://i.ytimg" + ".com/vi/"


            ydl_search_opts = {
                "extract_flat": "in_playlist",
                "quiet": True,
                "no_warnings": True,
                "ignoreerrors": True,
                "nocheckcertificate": False,
                "socket_timeout": 10,
            }

            entries_listas = []
            entries_videos = []

            try:
                query_encoded = urllib.parse.quote(query)
                url_listas = "https" + "://www." + "youtube" + f".com/results?search_query={query_encoded}&sp=EgIQAw%3D%3D"
                with yt_dlp.YoutubeDL({**ydl_search_opts, "playlistend": 8}) as ydl_pl:
                    res_pl = ydl_pl.extract_info(url_listas, download=False)
                    entries_listas = [e for e in ((res_pl or {}).get("entries") or []) if e]
            except Exception:
                entries_listas = []

            try:
                with yt_dlp.YoutubeDL(ydl_search_opts) as ydl:
                    res = ydl.extract_info(f"ytsearch25:{query}", download=False)
                    entries_videos = [e for e in ((res or {}).get("entries") or []) if e]
            except Exception as err:
                def _err_busq():
                    status_busqueda.value = f"Error de búsqueda: {str(err)[:65]}"
                ui_sync(_err_busq)
                return

            nuevos_controles = []
            nueva_lista_videos = []
            ids_vistos = set()

            for item in entries_listas + entries_videos:
                titulo = item.get("title") or "Sin título"
                canal = item.get("uploader") or item.get("channel") or ""
                vid_id = item.get("id") or ""
                entry_url = item.get("url") or ""
                ie_key = (item.get("ie_key") or "").lower()

                if not vid_id or vid_id in ids_vistos:
                    continue
                ids_vistos.add(vid_id)

                es_playlist = (
                    item.get("_type") == "playlist"
                    or "playlist" in ie_key
                    or "list=" in entry_url
                    or vid_id.startswith(("PL", "OLAK", "RD", "UU"))
                )

                if es_playlist:
                    v_url = entry_url if entry_url.startswith("http") else f"{yt_playlist_base}{vid_id}"
                    thumbs = item.get("thumbnails") or []
                    thumb_url = (
                        thumbs[-1].get("url")
                        if thumbs and isinstance(thumbs[-1], dict)
                        else item.get("thumbnail")
                    )
                    subtitulo = f"📑 COLECCIÓN / PLAYLIST • {canal}" if canal else "📑 COLECCIÓN DE CANCIONES"

                    portada = ft.Container(
                        width=76,
                        height=44,
                        border_radius=6,
                        clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                        bgcolor=ft.Colors.GREY_800,
                        alignment=ft.Alignment.CENTER,
                        content=ft.Stack([
                            ft.Image(src=thumb_url, width=76, height=44, fit=ft.BoxFit.COVER),
                            ft.Container(
                                alignment=ft.Alignment.CENTER,
                                bgcolor=ft.Colors.BLACK_45,
                                content=ft.Icon(ft.Icons.PLAYLIST_PLAY, color=ft.Colors.AMBER, size=24),
                            ),
                        ]) if thumb_url else ft.Icon(ft.Icons.PLAYLIST_PLAY, color=ft.Colors.AMBER, size=24),
                    )

                    nuevos_controles.append(
                        ft.ListTile(
                            dense=True,
                            content_padding=ft.Padding.symmetric(horizontal=4, vertical=2),
                            leading=portada,
                            title=ft.Text(titulo, size=13, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                            subtitle=ft.Text(subtitulo, size=11, color="#81C8A0"),
                            on_click=lambda _, u=v_url, t=titulo: page.run_task(reproducir_playlist_yt, u, t),
                            trailing=ft.IconButton(
                                icon=ft.Icons.DOWNLOAD,
                                tooltip="Descargar todas las canciones",
                                on_click=lambda _, u=v_url: iniciar_descarga_desde_busqueda(u, limitar_hilos_descarga()),
                            ),
                        )
                    )
                else:
                    v_url = entry_url if entry_url.startswith("http") else f"{yt_watch_base}{vid_id}"
                    thumb_url = f"{yt_img_base}{vid_id}/hqdefault.jpg" if vid_id else item.get("thumbnail")
                    dur = item.get("duration")
                    dur_str = f"{int(dur // 60)}:{int(dur % 60):02d}" if dur else ""

                    idx_vid = len(nueva_lista_videos)
                    nueva_lista_videos.append((v_url, titulo))

                    portada = ft.Container(
                        width=76,
                        height=44,
                        border_radius=6,
                        clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                        bgcolor=ft.Colors.GREY_800,
                        alignment=ft.Alignment.CENTER,
                        content=ft.Stack([
                            ft.Image(src=thumb_url, width=76, height=44, fit=ft.BoxFit.COVER),
                            ft.Container(
                                alignment=ft.Alignment.CENTER,
                                bgcolor=ft.Colors.BLACK_26,
                                content=ft.Icon(ft.Icons.PLAY_CIRCLE_FILLED_ROUNDED, color=ft.Colors.WHITE, size=20),
                            ),
                        ]) if thumb_url else ft.Icon(ft.Icons.PLAY_CIRCLE_FILL, color=ft.Colors.RED_400),
                    )

                    nuevos_controles.append(
                        ft.ListTile(
                            dense=True,
                            content_padding=ft.Padding.symmetric(horizontal=4, vertical=2),
                            leading=portada,
                            title=ft.Text(titulo, size=13, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                            subtitle=ft.Text(f"{canal} • {dur_str}".strip(" •"), size=11, color=ft.Colors.GREY_400),
                            on_click=lambda _, u=v_url, t=titulo, iv=idx_vid: page.run_task(
                                reproducir_video_youtube, u, t, iv
                            ),
                            trailing=ft.IconButton(
                                icon=ft.Icons.DOWNLOAD,
                                tooltip="Descargar audio (.m4a)",
                                on_click=lambda _, u=v_url: iniciar_descarga_desde_busqueda(u, 1),
                            ),
                        )
                    )

            videos_yt_actuales = nueva_lista_videos
            indice_video_yt = -1

            def _pintar_resultados():
                lista_resultados_yt.controls = nuevos_controles
                status_busqueda.value = f"{len(nuevos_controles)} resultados encontrados"
            ui_sync(_pintar_resultados)

        page.run_thread(tarea_busqueda)

    async def reproducir_playlist_spotify(playlist_uri, nombre_playlist):
        nonlocal videos_yt_actuales, indice_video_yt
        status_busqueda.value = f"Iniciando '{nombre_playlist}'..."
        page.update()

        def _parsear_items_playlist(items_raw):
            resultado = []
            for entry in items_raw:
                item_data = ((entry.get("itemV2") or {}).get("data") or {})
                if item_data.get("__typename") != "Track":
                    continue
                titulo = (item_data.get("name") or "").strip()
                artistas_items = ((item_data.get("artists") or {}).get("items") or [])
                artistas = ", ".join(
                    (a.get("profile") or {}).get("name", "")
                    for a in artistas_items
                    if (a.get("profile") or {}).get("name")
                )
                if titulo:
                    consulta = f"{artistas} - {titulo}" if artistas else titulo
                    resultado.append((f"ytsearch1:{consulta}", consulta))
            return resultado

        try:
            # 1. Pedir solo las primeras 10 canciones para empezar al instante
            res_inicial = await _spotify_gql(
                "fetchPlaylist",
                {
                    "uri": playlist_uri,
                    "offset": 0,
                    "limit": 10,
                    "enableWatchFeedEntrypoint": False,
                },
            )
            content = (((res_inicial.get("data") or {}).get("playlistV2") or {}).get("content") or {})
            items_iniciales = content.get("items") or []
            total_count = content.get("totalCount") or len(items_iniciales)
            canciones_cola = _parsear_items_playlist(items_iniciales)
        except Exception as ex:
            status_busqueda.value = f"Error al abrir playlist: {str(ex)[:60]}"
            page.update()
            return

        if not canciones_cola:
            status_busqueda.value = "La playlist está vacía o no se pudo leer."
            page.update()
            return

        videos_yt_actuales = canciones_cola
        indice_video_yt = 0
        status_busqueda.value = f"Reproduciendo: {nombre_playlist}"
        page.update()

        # 2. Si la playlist tiene más de 10 pistas, cargar el resto en segundo plano
        async def _cargar_resto_playlist():
            nonlocal videos_yt_actuales
            try:
                res_resto = await _spotify_gql(
                    "fetchPlaylist",
                    {
                        "uri": playlist_uri,
                        "offset": 10,
                        "limit": 100,
                        "enableWatchFeedEntrypoint": False,
                    },
                )
                items_resto = (((res_resto.get("data") or {}).get("playlistV2") or {}).get("content") or {}).get("items") or []
                nuevas = _parsear_items_playlist(items_resto)
                if nuevas and videos_yt_actuales[:len(canciones_cola)] == canciones_cola:
                    videos_yt_actuales.extend(nuevas)
                    status_busqueda.value = f"Reproduciendo: {nombre_playlist} ({len(videos_yt_actuales)} pistas)"
                    if panel_cola_abierto:
                        actualizar_lista_cola_ui()
                    page.update()
            except Exception:
                pass

        if total_count > 10:
            page.run_task(_cargar_resto_playlist)

        # 3. Arrancar la primera pista inmediatamente
        v_url, titulo = videos_yt_actuales[0]
        await reproducir_video_youtube(v_url, titulo, idx_lista=0)


    async def buscar_spotify_async():
        nonlocal videos_yt_actuales, indice_video_yt
        query = busqueda_input.value.strip()
        if not query:
            return

        status_busqueda.value = "Buscando canciones y playlists en Spotify..."
        lista_resultados_yt.controls = []
        page.update()

        if not spotify_token:
            try:
                await _obtener_token_web_sp_dc()
            except Exception as ex:
                status_busqueda.value = f"Error sesión Spotify: {str(ex)[:60]}"
                page.update()
                return

        def _buscar_catalogo_spotify():
            ctx = ssl.create_default_context()
            ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36"

            # 1. Buscar playlists reales de Spotify
            playlists_encontradas = []
            try:
                q_ddg = urllib.parse.quote(f"site:{SP_WEB_HOST}/playlist {query}")
                ddg_host = "html.duckduckgo" + ".com"
                url_ddg = "https://" + ddg_host + "/html/?q=" + q_ddg
                req_ddg = urllib.request.Request(url_ddg, headers={"User-Agent": ua})
                with urllib.request.urlopen(req_ddg, timeout=10, context=ctx) as r_ddg:
                    html_ddg = r_ddg.read().decode("utf-8", errors="ignore")

                ids_pl = list(dict.fromkeys(re.findall(r'spotify\.com(?:/intl-[a-z]+)?/playlist/([a-zA-Z0-9]{22})', html_ddg)))
                for pid in ids_pl[:6]:
                    try:
                        oembed_url = f"https://{SP_WEB_HOST}/oembed?url=https://{SP_WEB_HOST}/playlist/{pid}"
                        req_oe = urllib.request.Request(oembed_url, headers={"User-Agent": ua})
                        with urllib.request.urlopen(req_oe, timeout=6, context=ctx) as r_oe:
                            oe = json.loads(r_oe.read().decode("utf-8", errors="ignore"))
                        playlists_encontradas.append({
                            "data": {
                                "__typename": "Playlist",
                                "name": oe.get("title") or "Playlist de Spotify",
                                "uri": f"spotify:playlist:{pid}",
                                "ownerV2": {"data": {"name": "Spotify"}},
                                "images": {"items": [{"sources": [{"url": oe.get("thumbnail_url")}]}]} if oe.get("thumbnail_url") else {"items": []},
                            }
                        })
                    except Exception:
                        continue
            except Exception:
                pass

            # 2. Buscar canciones en el catálogo musical
            tracks_encontrados = []
            try:
                q_it = urllib.parse.quote(query)
                it_host = "itunes.apple" + ".com"
                url_it = "https://" + it_host + "/search?term=" + q_it + "&media=music&entity=song&limit=15"
                req_it = urllib.request.Request(url_it, headers={"User-Agent": ua})
                with urllib.request.urlopen(req_it, timeout=10, context=ctx) as r_it:
                    datos_it = json.loads(r_it.read().decode("utf-8", errors="ignore"))
                for t in (datos_it.get("results") or []):
                    cover = (t.get("artworkUrl100") or "").replace("100x100bb", "300x300bb")
                    tracks_encontrados.append({
                        "item": {
                            "data": {
                                "__typename": "Track",
                                "name": t.get("trackName") or "Sin título",
                                "artists": {"items": [{"profile": {"name": t.get("artistName") or ""}}]},
                                "albumOfTrack": {"coverArt": {"sources": [{"url": cover}]} if cover else {"sources": []}},
                                "duration": {"totalMilliseconds": t.get("trackTimeMillis") or 0},
                            }
                        }
                    })
            except Exception:
                pass

            return {
                "data": {
                    "searchV2": {
                        "playlists": {"items": playlists_encontradas},
                        "tracksV2": {"items": tracks_encontrados},
                    }
                }
            }


        try:
            res = await asyncio.to_thread(_buscar_catalogo_spotify)
        except Exception as ex:
            status_busqueda.value = f"Error al buscar: {str(ex)[:65]}"
            page.update()
            return


        search_v2 = ((res.get("data") or {}).get("searchV2") or {})
        nuevos_controles = []
        nueva_lista_videos = []

        # 1. Playlists de Spotify
        playlists = ((search_v2.get("playlists") or {}).get("items") or [])
        for entry in playlists:
            data = (entry.get("data") or {})
            if data.get("__typename") != "Playlist":
                continue
            nombre = data.get("name") or "Playlist"
            uri = data.get("uri") or ""
            owner = (((data.get("ownerV2") or {}).get("data") or {}).get("name") or "Spotify")
            sources = (((data.get("images") or {}).get("items") or [{}])[0].get("sources") or [])
            cover = sources[0].get("url") if sources else None

            portada = ft.Container(
                width=48,
                height=48,
                border_radius=6,
                clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                bgcolor=ft.Colors.GREY_800,
                alignment=ft.Alignment.CENTER,
                content=ft.Image(src=cover, width=48, height=48, fit=ft.BoxFit.COVER)
                if cover
                else ft.Icon(ft.Icons.QUEUE_MUSIC, color="#81C8A0"),
            )

            nuevos_controles.append(
                ft.ListTile(
                    dense=True,
                    content_padding=ft.Padding.symmetric(horizontal=4, vertical=2),
                    leading=portada,
                    title=ft.Text(nombre, size=13, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    subtitle=ft.Text(f"📑 PLAYLIST • {owner}", size=11, color=ft.Colors.GREEN_300),
                    on_click=lambda _, u=uri, n=nombre: page.run_task(reproducir_playlist_spotify, u, n),
                    trailing=ft.IconButton(
                        icon=ft.Icons.DOWNLOAD,
                        tooltip="Descargar playlist completa",
                        on_click=lambda _, u=uri, n=nombre: page.run_task(descargar_playlist_spotify, u, n),
                    ),
                )
            )

        # 2. Canciones de Spotify
        tracks = ((search_v2.get("tracksV2") or {}).get("items") or [])
        for entry in tracks:
            item_data = ((entry.get("item") or {}).get("data") or {})
            if item_data.get("__typename") != "Track":
                continue
            titulo = item_data.get("name") or "Sin título"
            artistas_items = ((item_data.get("artists") or {}).get("items") or [])
            artistas = ", ".join(
                (a.get("profile") or {}).get("name", "")
                for a in artistas_items
                if (a.get("profile") or {}).get("name")
            )
            consulta = f"{artistas} - {titulo}" if artistas else titulo
            v_url = f"ytsearch1:{consulta}"
            sources = (((item_data.get("albumOfTrack") or {}).get("coverArt") or {}).get("sources") or [])
            cover = sources[-1].get("url") if sources else None
            dur_ms = ((item_data.get("duration") or {}).get("totalMilliseconds") or 0)
            dur_str = formatear_tiempo(dur_ms)

            idx_vid = len(nueva_lista_videos)
            nueva_lista_videos.append((v_url, consulta))

            portada = ft.Container(
                width=48,
                height=48,
                border_radius=6,
                clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                bgcolor=ft.Colors.GREY_800,
                alignment=ft.Alignment.CENTER,
                content=ft.Image(src=cover, width=48, height=48, fit=ft.BoxFit.COVER)
                if cover
                else ft.Icon(ft.Icons.MUSIC_NOTE, color="#81C8A0"),
            )

            nuevos_controles.append(
                ft.ListTile(
                    dense=True,
                    content_padding=ft.Padding.symmetric(horizontal=4, vertical=2),
                    leading=portada,
                    title=ft.Text(titulo, size=13, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    subtitle=ft.Text(f"{artistas} • {dur_str}".strip(" •"), size=11, color=ft.Colors.GREY_400),
                    on_click=lambda _, u=v_url, t=consulta, iv=idx_vid: page.run_task(
                        reproducir_video_youtube, u, t, iv
                    ),
                    trailing=ft.IconButton(
                        icon=ft.Icons.DOWNLOAD,
                        tooltip="Descargar canción (.m4a)",
                        on_click=lambda _, u=v_url: iniciar_descarga_desde_busqueda(u, 1),
                    ),
                )
            )

        videos_yt_actuales = nueva_lista_videos
        indice_video_yt = -1
        lista_resultados_yt.controls = nuevos_controles
        status_busqueda.value = f"{len(nuevos_controles)} resultados en Spotify"
        page.update()





    def ejecutar_busqueda(e=None):
        if fuente_busqueda == "spotify":
            page.run_task(buscar_spotify_async)
        else:
            buscar_youtube_click(e)









    vista_buscador = ft.Container(
        padding=ft.Padding.symmetric(horizontal=12, vertical=8),
        expand=True,
        content=ft.Column([
            ft.Row([
                btn_fuente_busqueda,
                busqueda_input,
                ft.IconButton(icon=ft.Icons.SEARCH, on_click=ejecutar_busqueda),
            ]),
            status_busqueda,
            ft.Divider(height=1),
            lista_resultados_yt,
        ], expand=True, spacing=8)
    )



    cruz_trinitaria = ft.Container(
        width=18,
        height=18,
        bgcolor=ft.Colors.WHITE,
        border_radius=3,
        content=ft.Stack(
            controls=[
                # Brazo horizontal (Azul)
                ft.Container(
                    width=14,
                    height=4,
                    left=2,
                    top=7,
                    bgcolor=ft.Colors.BLUE_700,
                    border_radius=1,
                ),
                # Brazo vertical superpuesto (Rojo)
                ft.Container(
                    width=4,
                    height=14,
                    left=7,
                    top=2,
                    bgcolor=ft.Colors.RED_700,
                    border_radius=1,
                ),
            ]
        ),
    )

    lista_radios_ui = ft.GridView(
        expand=True,
        runs_count=3,
        max_extent=92,
        child_aspect_ratio=0.76,
        spacing=6,
        run_spacing=6,
        padding=10,
    )
    
    radio_actual_url = None
    radio_actual_nombre = ""
    radio_proxy_token = 0
    radio_proxy_servidor = None
    radio_grabando = False
    radio_archivo_grabacion = None
    radio_sleep_tarea = None
    lbl_estado_radio = ft.Text("Selecciona categoría o busca una emisora", size=12, color=ft.Colors.GREY_400)

    ruta_radios_fav = os.path.join(raiz_sesion, ".radios_favoritas.json")
    radios_favoritas = {}

    def _cargar_radios_favoritas_disco():
        nonlocal radios_favoritas
        if os.path.isfile(ruta_radios_fav):
            try:
                with open(ruta_radios_fav, "r", encoding="utf-8") as f:
                    datos = json.load(f)
                    if isinstance(datos, dict):
                        radios_favoritas = datos
            except Exception:
                radios_favoritas = {}

    def _guardar_radios_favoritas_disco():
        try:
            with open(ruta_radios_fav, "w", encoding="utf-8") as f:
                json.dump(radios_favoritas, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    _cargar_radios_favoritas_disco()

    def toggle_favorita_radio(nombre, stream, favicon):
        if stream in radios_favoritas:
            radios_favoritas.pop(stream, None)
            lbl_estado_radio.value = f"Quitada de favoritas: {nombre}"
        else:
            radios_favoritas[stream] = {
                "name": nombre,
                "url_resolved": stream,
                "favicon": favicon or "",
            }
            lbl_estado_radio.value = f"⭐ Añadida a favoritas: {nombre}"
        _guardar_radios_favoritas_disco()

        if dd_categoria_radio.value == "FAVORITAS":
            page.run_task(cargar_radios, "", "FAVORITAS")
        else:
            actualizar_resaltado_radios()
            page.update()

    dd_pais_radio = ft.Dropdown(
        label="País",
        value="ES",
        width=195,
        menu_height=360,
        dense=True,
        text_size=13,
        border=ft.OutlineInputBorder(border_radius=10),
        options=[
            ft.dropdown.Option("ES", "🇪🇸 España"),
            ft.dropdown.Option("GB", "🇬🇧 UK"),
            ft.dropdown.Option("US", "🇺🇸 EE.UU."),
            ft.dropdown.Option("FR", "🇫🇷 Francia"),
            ft.dropdown.Option("DE", "🇩🇪 Alemania"),
            ft.dropdown.Option("IT", "🇮🇹 Italia"),
            ft.dropdown.Option("PT", "🇵🇹 Portugal"),
            ft.dropdown.Option("NL", "🇳🇱 Países Bajos"),
            ft.dropdown.Option("BE", "🇧🇪 Bélgica"),
            ft.dropdown.Option("CH", "🇨🇭 Suiza"),
            ft.dropdown.Option("MX", "🇲🇽 México"),
            ft.dropdown.Option("AR", "🇦🇷 Argentina"),
            ft.dropdown.Option("CO", "🇨🇴 Colombia"),
            ft.dropdown.Option("CL", "🇨🇱 Chile"),
            ft.dropdown.Option("BR", "🇧🇷 Brasil"),
            ft.dropdown.Option("JP", "🇯🇵 Japón"),
            ft.dropdown.Option("AT", "🇦🇹 Austria"),
            ft.dropdown.Option("IE", "🇮🇪 Irlanda"),
            ft.dropdown.Option("SE", "🇸🇪 Suecia"),
            ft.dropdown.Option("NO", "🇳🇴 Noruega"),
            ft.dropdown.Option("DK", "🇩🇰 Dinamarca"),
            ft.dropdown.Option("FI", "🇫🇮 Finlandia"),
            ft.dropdown.Option("PL", "🇵🇱 Polonia"),
            ft.dropdown.Option("GR", "🇬🇷 Grecia"),
            ft.dropdown.Option("RO", "🇷🇴 Rumanía"),
            ft.dropdown.Option("UA", "🇺🇦 Ucrania"),
            ft.dropdown.Option("TR", "🇹🇷 Turquía"),
            ft.dropdown.Option("AD", "🇦🇩 Andorra"),
            ft.dropdown.Option("CA", "🇨🇦 Canadá"),
            ft.dropdown.Option("CU", "🇨🇺 Cuba"),
            ft.dropdown.Option("DO", "🇩🇴 R. Dominicana"),
            ft.dropdown.Option("PR", "🇵🇷 Puerto Rico"),
            ft.dropdown.Option("PE", "🇵🇪 Perú"),
            ft.dropdown.Option("VE", "🇻🇪 Venezuela"),
            ft.dropdown.Option("EC", "🇪🇨 Ecuador"),
            ft.dropdown.Option("UY", "🇺🇾 Uruguay"),
            ft.dropdown.Option("PY", "🇵🇾 Paraguay"),
            ft.dropdown.Option("BO", "🇧🇴 Bolivia"),
            ft.dropdown.Option("CR", "🇨🇷 Costa Rica"),
            ft.dropdown.Option("PA", "🇵🇦 Panamá"),
            ft.dropdown.Option("GT", "🇬🇹 Guatemala"),
            ft.dropdown.Option("MA", "🇲🇦 Marruecos"),
            ft.dropdown.Option("ZA", "🇿🇦 Sudáfrica"),
            ft.dropdown.Option("IN", "🇮🇳 India"),
            ft.dropdown.Option("KR", "🇰🇷 Corea del Sur"),
            ft.dropdown.Option("AU", "🇦🇺 Australia"),
            ft.dropdown.Option("", "🌍 Global"),
        ],
        on_select=lambda e: page.run_task(cargar_radios, txt_buscar_radio.value, dd_categoria_radio.value),
    )


    dd_categoria_radio = ft.Dropdown(
        label="Categoría",
        value="",
        expand=True,
        dense=True,
        text_size=13,
        border=ft.OutlineInputBorder(border_radius=10),
        options=[
            ft.dropdown.Option("", "🔥 Top Emisoras"),
            ft.dropdown.Option("FAVORITAS", "⭐ Mis Favoritas"),
            ft.dropdown.Option("pop", "🎵 Pop"),
            ft.dropdown.Option("rock", "🎸 Rock"),
            ft.dropdown.Option("techno", "🔊 Techno"),
            ft.dropdown.Option("afro house", "🌴 Afro House"),
            ft.dropdown.Option("deep house", "🌊 Deep House"),
            ft.dropdown.Option("house", "🏠 House"),
            ft.dropdown.Option("electronic", "🎧 Electrónica / Dance"),
            ft.dropdown.Option("trance", "⚡ Trance"),
            ft.dropdown.Option("chillout", "🌅 Chillout / Lounge"),
            ft.dropdown.Option("latin", "💃 Latina / Reggaetón"),
            ft.dropdown.Option("80s", "📼 Éxitos 80s"),
            ft.dropdown.Option("90s", "💿 Éxitos 90s"),
            ft.dropdown.Option("hiphop", "🎤 Hip-Hop / Rap"),
            ft.dropdown.Option("indie", "🎸 Indie / Alternativa"),
            ft.dropdown.Option("jazz", "🎷 Jazz"),
            ft.dropdown.Option("classical", "🎻 Clásica"),
            ft.dropdown.Option("news", "📰 Noticias / Deportes"),
        ],
        on_select=lambda e: page.run_task(cargar_radios, "", e.control.value),
    )

    
    txt_buscar_radio = ft.TextField(
        hint_text="Buscar emisora (ej. Rock FM, Los 40...)",
        expand=True,
        height=44,
        text_size=14,
        border=ft.OutlineInputBorder(border_radius=10),
        on_submit=lambda e: page.run_task(cargar_radios, txt_buscar_radio.value, ""),
    )

    def _detener_grabacion_radio_sync():
        nonlocal radio_grabando, radio_archivo_grabacion
        radio_grabando = False
        ruta_guardada = None
        if radio_archivo_grabacion:
            try:
                ruta_guardada = getattr(radio_archivo_grabacion, "name", None)
                radio_archivo_grabacion.flush()
                radio_archivo_grabacion.close()
            except Exception:
                pass
            radio_archivo_grabacion = None
        return ruta_guardada

    def toggle_grabacion_radio(e=None):
        nonlocal radio_grabando, radio_archivo_grabacion
        if not radio_actual_url:
            lbl_estado_radio.value = "⚠ Pon una emisora antes de grabar."
            page.update()
            return

        if radio_grabando:
            ruta_fin = _detener_grabacion_radio_sync()
            btn_grabar_radio.icon = ft.Icons.FIBER_MANUAL_RECORD_ROUNDED
            btn_grabar_radio.icon_color = ft.Colors.RED_400
            btn_grabar_radio.bgcolor = ft.Colors.GREY_900
            nombre_f = os.path.basename(ruta_fin) if ruta_fin else "archivo"
            lbl_estado_radio.value = f"💾 Grabación guardada: {nombre_f}"
            escanear_canciones()
            page.update()
        else:
            os.makedirs(ruta_actual, exist_ok=True)
            nom_limpio = re.sub(r'[\\/*?:"<>|]', "_", radio_actual_nombre or "Radio").strip()
            ruta_destino = os.path.join(ruta_actual, f"REC_{nom_limpio}_{time.strftime('%Y%m%d_%H%M%S')}.mp3")
            try:
                radio_archivo_grabacion = open(ruta_destino, "wb")
                radio_grabando = True
                btn_grabar_radio.icon = ft.Icons.STOP_ROUNDED
                btn_grabar_radio.icon_color = ft.Colors.WHITE
                btn_grabar_radio.bgcolor = ft.Colors.RED_700
                lbl_estado_radio.value = f"🔴 Grabando: {os.path.basename(ruta_destino)}"
                page.update()
            except Exception as ex:
                lbl_estado_radio.value = f"Error al grabar: {str(ex)[:45]}"
                page.update()

    btn_grabar_radio = ft.IconButton(
        icon=ft.Icons.FIBER_MANUAL_RECORD_ROUNDED,
        icon_color=ft.Colors.RED_400,
        bgcolor=ft.Colors.GREY_900,
        tooltip="Grabar emisión en directo (.mp3)",
        on_click=toggle_grabacion_radio,
    )

    def abrir_sleep_timer_radio(e=None):
        nonlocal radio_sleep_tarea

        def _cerrar():
            dlg_sleep.open = False
            page.update()

        def _programar(minutos):
            nonlocal radio_sleep_tarea
            if radio_sleep_tarea and not radio_sleep_tarea.done():
                radio_sleep_tarea.cancel()
            if minutos <= 0:
                radio_sleep_tarea = None
                btn_sleep_radio.icon_color = ft.Colors.GREY_300
                lbl_estado_radio.value = "⏱ Temporizador cancelado."
                _cerrar()
                return

            async def _esperar_y_apagar():
                try:
                    await asyncio.sleep(minutos * 60 - 30)
                    try:
                        for paso in range(120, -1, -1):
                            _aplicar_ganancia((paso / 120.0) ** 2)
                            await asyncio.sleep(0.25)
                        await detener_radio_activa()
                    finally:
                        _aplicar_ganancia(1.0)
                    btn_sleep_radio.icon_color = ft.Colors.GREY_300
                    lbl_estado_radio.value = f"💤 Radio apagada tras {minutos} min."
                    page.update()
                except asyncio.CancelledError:
                    pass

            radio_sleep_tarea = page.run_task(_esperar_y_apagar)
            btn_sleep_radio.icon_color = "#81C8A0"
            lbl_estado_radio.value = f"⏱ Apagado automático en {minutos} min"
            _cerrar()

        dlg_sleep = ft.AlertDialog(
            title=ft.Text("⏱ Temporizador de apagado", weight=ft.FontWeight.BOLD),
            content=ft.Row(
                wrap=True,
                spacing=8,
                controls=[
                    ft.Button("15 min", on_click=lambda _: _programar(15)),
                    ft.Button("30 min", on_click=lambda _: _programar(30)),
                    ft.Button("60 min", on_click=lambda _: _programar(60)),
                    ft.OutlinedButton("Desactivar", on_click=lambda _: _programar(0)),
                ],
            ),
            actions=[ft.TextButton("Cerrar", on_click=lambda _: _cerrar())],
        )
        try:
            page.show_dialog(dlg_sleep)
        except AttributeError:
            page.overlay.append(dlg_sleep)
            dlg_sleep.open = True
            page.update()

    btn_sleep_radio = ft.IconButton(
        icon=ft.Icons.BEDTIME_ROUNDED,
        icon_size=20,
        icon_color=ft.Colors.GREY_300,
        tooltip="Temporizador de apagado",
        on_click=abrir_sleep_timer_radio,
    )

    

    def actualizar_resaltado_radios():
        for tarjeta in lista_radios_ui.controls:
            if not isinstance(tarjeta, ft.Container) or not tarjeta.data:
                continue
            es_activa = (tarjeta.data == radio_actual_url)
            es_fav = (tarjeta.data in radios_favoritas)
            col = tarjeta.content
            if isinstance(col, ft.Column) and col.controls:
                col.controls[0].border = ft.Border.all(2, "#81C8A0" if es_activa else ft.Colors.TRANSPARENT)
                stack_logo = col.controls[0].content
                if isinstance(stack_logo, ft.Stack):
                    if len(stack_logo.controls) > 1:
                        stack_logo.controls[1].visible = es_activa
                    if len(stack_logo.controls) > 2:
                        btn_fav = stack_logo.controls[2]
                        btn_fav.icon = ft.Icons.STAR_ROUNDED if es_fav else ft.Icons.STAR_OUTLINE_ROUNDED
                        btn_fav.icon_color = "#81C8A0" if es_fav else ft.Colors.GREY_400
                        
                        
    def _resolver_url_stream_directa(url_raw, ctx):
        """Si la radio devuelve un archivo .m3u o .pls, extrae la URL real de audio."""
        try:
            if any(ext in url_raw.lower() for ext in (".m3u", ".pls")):
                req = urllib.request.Request(url_raw, headers={"User-Agent": "ARPlayer/1.0"})
                with urllib.request.urlopen(req, timeout=6, context=ctx) as resp:
                    texto = resp.read(8192).decode("utf-8", errors="ignore")
                for linea in texto.splitlines():
                    linea = linea.strip()
                    if linea.startswith("http"):
                        return linea
                    if linea.lower().startswith("file1="):
                        return linea.split("=", 1)[1].strip()
        except Exception:
            pass
        return url_raw


    def _crear_stream_con_buffer_metro(url_origen, token_actual, nombre_emisora=""):
        """Buffer circular (~10 MB) con lectura de metadatos ICY en directo y grabación MP3."""
        import collections
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        historial_chunks = collections.deque(maxlen=2500)
        condicion = threading.Condition()
        content_type_holder = ["audio/mpeg"]
        primer_bloque_listo = threading.Event()
        seq_actual = [0]
        ultimo_titulo_icy = [""]

        def _notificar_titulo_en_vivo(titulo_cancion):
            if not titulo_cancion or titulo_cancion == ultimo_titulo_icy[0]:
                return
            ultimo_titulo_icy[0] = titulo_cancion
            texto_completo = f"📻 {nombre_emisora}: {titulo_cancion}"

            def _actualizar_ui():
                if radio_proxy_token != token_actual:
                    return
                lbl_cancion_actual.value = texto_completo
                lbl_titulo_coche.value = texto_completo
                if not radio_grabando:
                    lbl_estado_radio.value = f"🎵 En directo: {titulo_cancion}"
                if panel_lyrics_abierto:
                    cargar_lyrics_cancion_actual(titulo_custom=titulo_cancion)
                page.run_task(actualizar_notificacion_bloqueo, titulo_custom=texto_completo)

            ui_sync(_actualizar_ui)



        def _guardar_chunk_si_graba(datos_audio):
            if radio_grabando and radio_archivo_grabacion and datos_audio:
                try:
                    radio_archivo_grabacion.write(datos_audio)
                except Exception:
                    pass

        def _descargador_resiliente():
            ctx = ssl.create_default_context()
            url_real = _resolver_url_stream_directa(url_origen, ctx)
            while radio_proxy_token == token_actual:
                try:
                    req = urllib.request.Request(
                        url_real,
                        headers={
                            "User-Agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36",
                            "Icy-MetaData": "1",
                            "Connection": "keep-alive",
                        },
                    )
                    with urllib.request.urlopen(req, timeout=8, context=ctx) as resp:
                        ct = resp.headers.get("Content-Type") or "audio/mpeg"
                        if any(k in ct.lower() for k in ("mpegurl", "scpls", "text/plain")):
                            texto_pl = resp.read(4096).decode("utf-8", errors="ignore")
                            for l in texto_pl.splitlines():
                                if l.strip().startswith("http"):
                                    url_real = l.strip()
                                    break
                            continue
                        content_type_holder[0] = ct
                        metaint_str = resp.headers.get("icy-metaint")
                        metaint = int(metaint_str) if (metaint_str and metaint_str.isdigit()) else 0

                        if metaint > 0:
                            while radio_proxy_token == token_actual:
                                restantes = metaint
                                while restantes > 0 and radio_proxy_token == token_actual:
                                    trozo = resp.read(min(4096, restantes))
                                    if not trozo:
                                        raise ConnectionError("Stream cerrado")
                                    restantes -= len(trozo)
                                    _guardar_chunk_si_graba(trozo)
                                    with condicion:
                                        seq_actual[0] += 1
                                        historial_chunks.append((seq_actual[0], trozo))
                                        primer_bloque_listo.set()
                                        condicion.notify_all()

                                byte_len = resp.read(1)
                                if not byte_len:
                                    break
                                meta_len = ord(byte_len) * 16
                                if meta_len > 0:
                                    meta_bytes = b""
                                    while len(meta_bytes) < meta_len:
                                        parte = resp.read(meta_len - len(meta_bytes))
                                        if not parte:
                                            break
                                        meta_bytes += parte
                                    m = re.search(r"StreamTitle='(.*?)';", meta_bytes.decode("utf-8", errors="ignore"))
                                    if m:
                                        tit_limpio = m.group(1).strip()
                                        if len(tit_limpio) >= 3 and " - " in tit_limpio:
                                            _notificar_titulo_en_vivo(tit_limpio)
                        else:
                            while radio_proxy_token == token_actual:
                                trozo = resp.read(4096)
                                if not trozo:
                                    break
                                _guardar_chunk_si_graba(trozo)
                                with condicion:
                                    seq_actual[0] += 1
                                    historial_chunks.append((seq_actual[0], trozo))
                                    primer_bloque_listo.set()
                                    condicion.notify_all()
                except Exception:
                    if radio_proxy_token != token_actual:
                        break
                    time.sleep(0.8)

        threading.Thread(target=_descargador_resiliente, daemon=True).start()

        class ProxyBufferHandler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format, *args):
                pass

            def do_OPTIONS(self):
                self.send_response(200)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "*")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self):
                if not primer_bloque_listo.wait(timeout=5.0) or radio_proxy_token != token_actual:
                    self.send_response(504)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return

                self.send_response(200)
                self.send_header("Content-Type", content_type_holder[0])
                self.send_header("Cache-Control", "no-cache, no-store")
                self.send_header("Connection", "close")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

                with condicion:
                    ultimo_seq_leido = (historial_chunks[0][0] - 1) if historial_chunks else 0

                try:
                    while radio_proxy_token == token_actual:
                        lote = []
                        with condicion:
                            if historial_chunks and ultimo_seq_leido < (historial_chunks[0][0] - 1):
                                ultimo_seq_leido = historial_chunks[0][0] - 1
                            lote = [data for s, data in historial_chunks if s > ultimo_seq_leido]
                            if lote:
                                ultimo_seq_leido = historial_chunks[-1][0]
                            else:
                                condicion.wait(timeout=1.5)
                                lote = [data for s, data in historial_chunks if s > ultimo_seq_leido]
                                if lote:
                                    ultimo_seq_leido = historial_chunks[-1][0]

                        if radio_proxy_token != token_actual:
                            break

                        # Si no hay datos se espera: meter relleno rompía las tramas (chasquido)
                        for chunk in lote:
                            self.wfile.write(chunk)
                        self.wfile.flush()
                except Exception:
                    pass

        servidor = ThreadingHTTPServer(("127.0.0.1", 0), ProxyBufferHandler)
        servidor.daemon_threads = True
        puerto = servidor.server_address[1]
        threading.Thread(target=servidor.serve_forever, daemon=True).start()

        inicio = time.monotonic()
        while (time.monotonic() - inicio) < 4.5:
            if radio_proxy_token != token_actual:
                threading.Thread(target=servidor.shutdown, daemon=True).start()
                return None, None
            if primer_bloque_listo.wait(timeout=0.15):
                break

        # Colchón antes de sonar (~4 s a 128 kbps) para aguantar baches de cobertura
        limite_colchon = time.monotonic() + 3.0
        while (primer_bloque_listo.is_set() and radio_proxy_token == token_actual
               and time.monotonic() < limite_colchon):
            with condicion:
                if sum(len(d) for _, d in historial_chunks) >= 64 * 1024:
                    break
            time.sleep(0.1)

        if not primer_bloque_listo.is_set() or radio_proxy_token != token_actual:
            threading.Thread(target=servidor.shutdown, daemon=True).start()
            return None, None

        return servidor, f"http://127.0.0.1:{puerto}/stream.mp3"

    async def detener_radio_activa():
        nonlocal radio_actual_url, radio_actual_nombre, radio_proxy_token, radio_proxy_servidor, ignorar_estados_hasta, esta_reproduciendo
        if not radio_actual_url and not radio_proxy_servidor:
            return
        if radio_grabando:
            _detener_grabacion_radio_sync()
            btn_grabar_radio.icon = ft.Icons.FIBER_MANUAL_RECORD_ROUNDED
            btn_grabar_radio.icon_color = ft.Colors.RED_400
            btn_grabar_radio.bgcolor = ft.Colors.GREY_900
            escanear_canciones()

        ignorar_estados_hasta = time.monotonic() + 2.0
        radio_proxy_token += 1
        radio_actual_url = None
        radio_actual_nombre = ""
        esta_reproduciendo = False
        if lbl_tiempo.value == "EN DIRECTO":
            lbl_tiempo.value = "00:00 / 00:00"
        try:
            if video_player:
                await video_player.pause()
            elif audio_player:
                await audio_player.pause()
        except Exception:
            pass
        if radio_proxy_servidor:
            srv_viejo = radio_proxy_servidor
            radio_proxy_servidor = None
            def _cerrar_srv(srv):
                try:
                    srv.shutdown()
                    srv.server_close()
                except Exception:
                    pass
            threading.Thread(target=_cerrar_srv, args=(srv_viejo,), daemon=True).start()
        try:
            actualizar_resaltado_radios()
        except Exception:
            pass

    async def reproducir_radio(nombre, stream_url):
        nonlocal modo_video_yt, indice_actual, esta_reproduciendo, pausado_por_usuario, playlist_local_cargada, playlist_stream_cargada
        nonlocal radio_actual_url, radio_actual_nombre, radio_proxy_token, radio_proxy_servidor, token_reproduccion, token_cola_stream

        token_reproduccion += 1
        token_cola_stream += 1
        mi_token_rep_radio = token_reproduccion

        await cortar_todo_audio(detener_radio=False)
        lbl_calidad.value = ""


        if radio_grabando:
            _detener_grabacion_radio_sync()
            btn_grabar_radio.icon = ft.Icons.FIBER_MANUAL_RECORD_ROUNDED
            btn_grabar_radio.icon_color = ft.Colors.RED_400
            btn_grabar_radio.bgcolor = ft.Colors.GREY_900

        radio_proxy_token += 1
        mi_token_radio = radio_proxy_token

        indice_actual = -1
        playlist_local_cargada = False
        playlist_stream_cargada = False
        pausado_por_usuario = False
        radio_actual_url = stream_url
        radio_actual_nombre = nombre

        if modo_video_yt:
            await cerrar_reproductor_video()

        if radio_proxy_servidor:
            srv_viejo = radio_proxy_servidor
            radio_proxy_servidor = None
            def _cerrar_srv_radio(srv):
                try:
                    srv.shutdown()
                    srv.server_close()
                except Exception:
                    pass
            threading.Thread(target=_cerrar_srv_radio, args=(srv_viejo,), daemon=True).start()

        lbl_estado_radio.value = f"Conectando: {nombre}..."
        actualizar_resaltado_radios()
        page.update()

        srv_nuevo, url_buffer_local = await asyncio.to_thread(
            _crear_stream_con_buffer_metro, stream_url, mi_token_radio, nombre
        )

        if mi_token_radio != radio_proxy_token or mi_token_rep_radio != token_reproduccion:
            if srv_nuevo:
                threading.Thread(target=srv_nuevo.shutdown, daemon=True).start()
            return


        radio_proxy_servidor = srv_nuevo

        if not url_buffer_local:
            radio_actual_url = None
            radio_actual_nombre = ""
            esta_reproduciendo = False
            lbl_tiempo.value = "00:00 / 00:00"
            btn_play_pause.icon = ft.Icons.PLAY_CIRCLE_FILLED_ROUNDED
            btn_play_pause_coche.icon = ft.Icons.PLAY_CIRCLE_FILLED_ROUNDED
            lbl_estado_radio.value = f"⚠ '{nombre}' no responde o está caída. Prueba otra."
            actualizar_resaltado_radios()
            page.update()
            return

        lbl_cancion_actual.value = f"📻 {nombre}"
        lbl_estado_radio.value = f"Sonando: {nombre}"
        lbl_tiempo.value = "EN DIRECTO"
        slider_progreso.value = 0
        slider_progreso.max = 100
        esta_reproduciendo = True
        btn_play_pause.icon = ft.Icons.PAUSE_CIRCLE_FILLED_ROUNDED
        btn_play_pause_coche.icon = ft.Icons.PAUSE_CIRCLE_FILLED_ROUNDED
        if tabs.selected_index == 6:
            actualizar_vista_coche()
        page.update()

        try:
            if video_player:
                configurar_modo_visual_video(False)
                await _cargar_en_video(url_buffer_local)
                if mi_token_radio != radio_proxy_token or mi_token_rep_radio != token_reproduccion:
                    return
            else:
                audio_player.src = url_buffer_local
                audio_player.update()
                await asyncio.wait_for(audio_player.play(), timeout=4.0)
        except Exception:
            if mi_token_radio == radio_proxy_token:
                lbl_estado_radio.value = f"⚠ Formato no soportado en '{nombre}'. Prueba otra."
                await detener_radio_activa()
                btn_play_pause.icon = ft.Icons.PLAY_CIRCLE_FILLED_ROUNDED
                btn_play_pause_coche.icon = ft.Icons.PLAY_CIRCLE_FILLED_ROUNDED
                page.update()
            return

        if mi_token_radio == radio_proxy_token:
            registrar_en_historial(f"📻 {nombre}", "radio", stream_url)
            await actualizar_notificacion_bloqueo(titulo_custom=f"📻 {nombre}")


    async def configurar_token_audd(e=None):
        token_actual = await prefs.get("audd_api_token") or ""
        txt_token = ft.TextField(
            value=token_actual,
            label="Token gratuito de AudD (opcional)",
            hint_text="Pega tu api_token de dashboard.audd.io",
            text_size=13,
        )

        def _cerrar(dlg):
            dlg.open = False
            page.update()

        def _guardar(ev):
            val = txt_token.value.strip()
            page.run_task(prefs.set, "audd_api_token", val)
            lbl_estado_radio.value = "Token guardado." if val else "Usando modo prueba."
            _cerrar(dlg_tok)

        dlg_tok = ft.AlertDialog(
            title=ft.Text("Ajustes de reconocimiento", weight=ft.FontWeight.BOLD),
            content=ft.Column(
                tight=True,
                spacing=8,
                controls=[
                    ft.Text(
                        "Usa el modo prueba gratis. Si se agota el límite diario, "
                        "obtén 300 búsquedas gratis/mes en dashboard.audd.io.",
                        size=12,
                        color=ft.Colors.GREY_400,
                    ),
                    txt_token,
                ],
            ),
            actions=[
                ft.TextButton("Cancelar", on_click=lambda _: _cerrar(dlg_tok)),
                ft.Button("Guardar", on_click=_guardar),
            ],
        )
        try:
            page.show_dialog(dlg_tok)
        except AttributeError:
            page.overlay.append(dlg_tok)
            dlg_tok.open = True
            page.update()




    peticion_radios = [0]

    def _icono_web(url):
        """En el navegador muchas webs bloquean su logo (CORS): lo baja la app y lo sirve ella."""
        if not url.startswith("http"):
            return ""
        carpeta = os.path.join(raiz_assets, ".favicons")
        base = hashlib.md5(url.encode()).hexdigest()
        try:
            os.makedirs(carpeta, exist_ok=True)
            for ext in (".png", ".jpg", ".gif", ".webp", ".ico", ".svg"):
                if os.path.isfile(os.path.join(carpeta, base + ext)):
                    return f"/.favicons/{base}{ext}"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=4, context=ssl.create_default_context()) as resp:
                datos = resp.read(600_000)
            if datos.startswith(b"\x89PNG"):
                ext = ".png"
            elif datos.startswith(b"\xff\xd8"):
                ext = ".jpg"
            elif datos.startswith(b"GIF8"):
                ext = ".gif"
            elif datos[8:12] == b"WEBP":
                ext = ".webp"
            elif datos.startswith(b"\x00\x00\x01\x00"):
                ext = ".ico"
            elif b"<svg" in datos[:1000]:
                ext = ".svg"
            else:
                return ""  # no es una imagen (página de error, etc.)
            with open(os.path.join(carpeta, base + ext), "wb") as fh:
                fh.write(datos)
            return f"/.favicons/{base}{ext}"
        except Exception:
            return ""

    async def cargar_radios(filtro="", categoria=""):
        peticion_radios[0] += 1
        mi_peticion = peticion_radios[0]
        lista_radios_ui.controls = [
            ft.Container(
                padding=20,
                alignment=ft.Alignment.CENTER,
                content=ft.ProgressRing(color="#81C8A0"),
            )
        ]
        page.update()

        def _fetch_radios():
            if categoria == "FAVORITAS":
                return list(radios_favoritas.values())

            pais_sel = (dd_pais_radio.value or "").strip()
            params = {
                "hidebroken": "true",
                "lastcheckok": "1",
                "order": "votes",
                "reverse": "true",
            }
            if pais_sel:
                params["countrycode"] = pais_sel
            if filtro and filtro.strip():
                params["name"] = filtro.strip()
                params["limit"] = "30"
            elif categoria and categoria.strip():
                params["tag"] = categoria.strip()
                params["limit"] = "20"
            else:
                params["limit"] = "30"



            query_str = urllib.parse.urlencode(params)
            servidores = [
                "de1.api.radio-browser.info",
                "fi1.api.radio-browser.info",
                "at1.api.radio-browser.info",
            ]
            ctx = ssl.create_default_context()

            for host in servidores:
                try:
                    url = f"https://{host}/json/stations/search?{query_str}"
                    req = urllib.request.Request(
                        url,
                        headers={"User-Agent": "ARPlayer/1.0", "Accept": "application/json"},
                    )
                    with urllib.request.urlopen(req, timeout=8, context=ctx) as resp:
                        raw = resp.read().decode("utf-8", errors="ignore").strip()
                        if raw:
                            return json.loads(raw)
                except Exception:
                    continue
            raise RuntimeError("No se pudo conectar con los servidores de radio")

        try:
            emisoras = await asyncio.to_thread(_fetch_radios)
            iconos_web = {}
            if page.web:
                def _bajar_iconos():
                    urls = list({(st.get("favicon") or "").strip() for st in emisoras})
                    with ThreadPoolExecutor(max_workers=12) as pool:
                        return dict(zip(urls, pool.map(_icono_web, urls)))
                iconos_web = await asyncio.to_thread(_bajar_iconos)
            if mi_peticion != peticion_radios[0]:
                return  # ya se ha pedido otra búsqueda
            items = []
            for st in emisoras:
                nombre = (st.get("name") or "Emisora").strip()
                stream = st.get("url_resolved") or st.get("url")
                favicon = (st.get("favicon") or "").strip()
                if not stream:
                    continue

                es_activa = (stream == radio_actual_url)
                es_fav = (stream in radios_favoritas)
                src_icono = iconos_web.get(favicon, "") if page.web else favicon
                icono_emisora = (
                    ft.Image(src=src_icono, width=68, height=68, fit=ft.BoxFit.CONTAIN, border_radius=12)
                    if src_icono
                    else ft.Icon(ft.Icons.RADIO, size=52, color=ft.Colors.RED_400)
                )
                badge_sonando = ft.Container(
                    visible=es_activa,
                    right=0,
                    bottom=0,
                    width=20,
                    height=20,
                    border_radius=10,
                    bgcolor="#81C8A0",
                    alignment=ft.Alignment.CENTER,
                    content=ft.Icon(ft.Icons.GRAPHIC_EQ, size=13, color=ft.Colors.BLACK),
                )
                btn_estrella = ft.IconButton(
                    icon=ft.Icons.STAR_ROUNDED if es_fav else ft.Icons.STAR_OUTLINE_ROUNDED,
                    icon_size=18,
                    icon_color="#81C8A0" if es_fav else ft.Colors.GREY_400,
                    tooltip="Añadir o quitar de favoritas",
                    padding=0,
                    width=24,
                    height=24,
                    left=-2,
                    top=-2,
                    on_click=lambda e, n=nombre, u=stream, fav=favicon: toggle_favorita_radio(n, u, fav),
                )
                items.append(
                    ft.Container(
                        data=stream,
                        border_radius=12,
                        ink=True,
                        on_click=lambda e, n=nombre, u=stream: page.run_task(reproducir_radio, n, u),
                        content=ft.Column(
                            alignment=ft.MainAxisAlignment.START,
                            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                            spacing=3,
                            controls=[
                                ft.Container(
                                    width=72,
                                    height=72,
                                    border_radius=14,
                                    border=ft.Border.all(2, "#81C8A0" if es_activa else ft.Colors.TRANSPARENT),
                                    alignment=ft.Alignment.CENTER,
                                    content=ft.Stack([
                                        ft.Container(alignment=ft.Alignment.CENTER, content=icono_emisora),
                                        badge_sonando,
                                        btn_estrella,
                                    ]),
                                ),
                                ft.Text(
                                    nombre,
                                    size=11,
                                    weight=ft.FontWeight.W_600,
                                    text_align=ft.TextAlign.CENTER,
                                    max_lines=2,
                                    overflow=ft.TextOverflow.ELLIPSIS,
                                ),
                            ],
                        ),
                    )
                )
            if items:
                lista_radios_ui.controls = items
            elif categoria == "FAVORITAS":
                lista_radios_ui.controls = [
                    ft.Text("Aún no tienes emisoras favoritas. Pulsa ★ en cualquier radio para guardarla.", color=ft.Colors.GREY_400)
                ]
            else:
                lista_radios_ui.controls = [ft.Text("No se encontraron emisoras.", color=ft.Colors.GREY_400)]

            if categoria == "FAVORITAS":
                lbl_estado_radio.value = f"⭐ {len(items)} emisoras favoritas"
            elif categoria:
                lbl_estado_radio.value = f"Top {len(items)} emisoras de {categoria.upper()}"
        except Exception as ex:
            if mi_peticion != peticion_radios[0]:
                return
            lista_radios_ui.controls = [ft.Column([
                ft.Text(f"Error cargando emisoras: {ex}", color=ft.Colors.RED_400),
                ft.TextButton("Reintentar", icon=ft.Icons.REFRESH_ROUNDED,
                              on_click=lambda e: page.run_task(cargar_radios, filtro, categoria)),
            ])]
        page.update()



    async def detectar_cancion_radio(e=None):
        if not radio_actual_url:
            lbl_estado_radio.value = "⚠ Primero pon una emisora de radio."
            page.update()
            return

        token_audd = (await prefs.get("audd_api_token")) or "test"
        lbl_estado_radio.value = "🎧 Escuchando 4 segundos de la radio..."
        page.update()

        def _reconocer_estilo_shazam(url_stream, api_token):
            import uuid
            ctx = ssl.create_default_context()

            try:
                req_icy = urllib.request.Request(
                    url_stream,
                    headers={"Icy-MetaData": "1", "User-Agent": "ARPlayer/1.0"},
                )
                with urllib.request.urlopen(req_icy, timeout=5, context=ctx) as resp:
                    metaint_str = resp.headers.get("icy-metaint")
                    if metaint_str:
                        metaint = int(metaint_str)
                        leidos = 0
                        while leidos < metaint:
                            trozo = resp.read(metaint - leidos)
                            if not trozo:
                                break
                            leidos += len(trozo)
                        largo_byte = resp.read(1)
                        if largo_byte:
                            meta_len = ord(largo_byte) * 16
                            if meta_len > 0:
                                meta_raw = resp.read(meta_len).decode("utf-8", errors="ignore")
                                m = re.search(r"StreamTitle='(.*?)';", meta_raw)
                                titulo_icy = m.group(1).strip() if m else ""
                                if titulo_icy and " - " in titulo_icy:
                                    return titulo_icy, "Metadatos en directo"
            except Exception:
                pass

            req_audio = urllib.request.Request(
                url_stream,
                headers={"User-Agent": "ARPlayer/1.0"},
            )
            buffer_audio = bytearray()
            inicio = time.monotonic()
            with urllib.request.urlopen(req_audio, timeout=8, context=ctx) as resp:
                while (time.monotonic() - inicio) < 4.5 and len(buffer_audio) < 160000:
                    bloque = resp.read(8192)
                    if not bloque:
                        break
                    buffer_audio.extend(bloque)

            if len(buffer_audio) < 16000:
                return None, "No se pudo capturar suficiente audio."

            boundary = f"----ARPlayerBoundary{uuid.uuid4().hex}"
            cuerpo = bytearray()
            cuerpo.extend(f"--{boundary}\r\n".encode())
            cuerpo.extend(b'Content-Disposition: form-data; name="api_token"\r\n\r\n')
            cuerpo.extend(f"{api_token}\r\n".encode())

            cuerpo.extend(f"--{boundary}\r\n".encode())
            cuerpo.extend(b'Content-Disposition: form-data; name="file"; filename="clip.mp3"\r\n')
            cuerpo.extend(b"Content-Type: audio/mpeg\r\n\r\n")
            cuerpo.extend(buffer_audio)
            cuerpo.extend(f"\r\n--{boundary}--\r\n".encode())

            host_api = "api." + "audd" + ".io"
            endpoint_api = "https://" + host_api + "/"

            req_api = urllib.request.Request(
                endpoint_api,
                data=bytes(cuerpo),
                headers={
                    "Content-Type": f"multipart/form-data; boundary={boundary}",
                    "User-Agent": "ARPlayer/1.0",
                },
            )
            with urllib.request.urlopen(req_api, timeout=15, context=ctx) as resp_api:
                raw_resp = resp_api.read().decode("utf-8", errors="ignore").strip()
                if not raw_resp:
                    return None, "Respuesta vacía del servidor."
                datos = json.loads(raw_resp)

            if datos.get("status") == "success" and datos.get("result"):
                res = datos["result"]
                artista = (res.get("artist") or "").strip()
                titulo = (res.get("title") or "").strip()
                return f"{artista} - {titulo}".strip(" -"), "Huella acústica (Shazam)"

            if datos.get("status") == "error":
                err_msg = (datos.get("error") or {}).get("error_message", "Error API")
                return None, f"Límite alcanzado ({err_msg}). Configura tu token en 🔑."

            return None, "No se reconoció (puede haber locutor o anuncios)."

        try:
            cancion, origen = await asyncio.to_thread(_reconocer_estilo_shazam, radio_actual_url, token_audd)
        except Exception as ex:
            cancion, origen = None, f"Error de conexión: {str(ex)[:50]}"

        if not cancion:
            lbl_estado_radio.value = origen
            page.update()
            return

        lbl_estado_radio.value = f"🎵 {cancion}"
        lbl_cancion_actual.value = f"📻 {radio_actual_nombre}: {cancion}"
        if panel_lyrics_abierto:
            cargar_lyrics_cancion_actual(titulo_custom=cancion)

        txt_titulo_detectado = ft.TextField(
            value=cancion,
            label="Canción identificada",
            text_size=14,
        )

        def _cerrar_dlg(dlg):
            dlg.open = False
            page.update()

        def _accion_ver_lyrics(ev):
            nonlocal panel_lyrics_abierto
            q = txt_titulo_detectado.value.strip()
            _cerrar_dlg(dlg_detectada)
            if q:
                panel_lyrics_abierto = True
                panel_lyrics.visible = True
                btn_ver_lyrics.icon = ft.Icons.LYRICS
                btn_ver_lyrics.icon_color = "#81C8A0"
                cargar_lyrics_cancion_actual(titulo_custom=q)



        def _accion_descargar(ev):
            q = txt_titulo_detectado.value.strip()
            _cerrar_dlg(dlg_detectada)
            if q:
                iniciar_descarga_desde_busqueda(f"ytsearch1:{q}", 1)

        def _accion_buscar(ev):
            q = txt_titulo_detectado.value.strip()
            _cerrar_dlg(dlg_detectada)
            if q:
                busqueda_input.value = q
                tabs.selected_index = 2
                buscar_youtube_click()

        dlg_detectada = ft.AlertDialog(
            title=ft.Text("¡Canción identificada!", weight=ft.FontWeight.BOLD),
            content=ft.Column(
                tight=True,
                spacing=10,
                controls=[
                    ft.Text(f"Emisora: {radio_actual_nombre} • {origen}", size=12, color=ft.Colors.GREY_400),
                    txt_titulo_detectado,
                ],
            ),
            actions=[
                ft.TextButton("Cerrar", on_click=lambda _: _cerrar_dlg(dlg_detectada)),
                ft.TextButton("Letra", on_click=_accion_ver_lyrics),
                ft.TextButton("Buscar en YT", on_click=_accion_buscar),
                ft.Button("Descargar (.m4a)", icon=ft.Icons.DOWNLOAD, on_click=_accion_descargar),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )

        try:
            page.show_dialog(dlg_detectada)
        except AttributeError:
            page.overlay.append(dlg_detectada)
            dlg_detectada.open = True
            page.update()





    async def _parar_radio(e=None):
        await detener_radio_activa()
        btn_play_pause.icon = ft.Icons.PLAY_CIRCLE_FILLED_ROUNDED
        btn_play_pause_coche.icon = ft.Icons.PLAY_CIRCLE_FILLED_ROUNDED
        lbl_estado_radio.value = "Radio detenida"
        page.update()

    vista_radio = ft.Column(
        expand=True,
        controls=[
            ft.Container(
                padding=ft.Padding.only(left=10, right=10, top=10, bottom=4),
                content=ft.Column(
                    spacing=6,
                    controls=[
                        ft.Row(spacing=6, controls=[dd_pais_radio, dd_categoria_radio]),
                        ft.Row(
                            spacing=2,
                            controls=[
                                txt_buscar_radio,
                                ft.IconButton(
                                    icon=ft.Icons.SEARCH,
                                    bgcolor="#81C8A0",
                                    icon_color=ft.Colors.BLACK,
                                    tooltip="Buscar emisora",
                                    on_click=lambda e: page.run_task(cargar_radios, txt_buscar_radio.value, ""),
                                ),
                                btn_grabar_radio,
                                ft.IconButton(
                                    icon=ft.Icons.GRAPHIC_EQ_ROUNDED,
                                    bgcolor=ft.Colors.BLUE_600,
                                    icon_color=ft.Colors.WHITE,
                                    tooltip="Identificar canción (estilo Shazam)",
                                    on_click=lambda e: page.run_task(detectar_cancion_radio, e),
                                ),
                                btn_sleep_radio,
                                ft.IconButton(
                                    icon=ft.Icons.VPN_KEY_OUTLINED,
                                    icon_size=18,
                                    tooltip="Configurar token AudD",
                                    on_click=lambda e: page.run_task(configurar_token_audd, e),
                                ),
                            ],
                        ),
                        lbl_estado_radio,
                    ],
                ),
            ),
            lista_radios_ui,
        ],
    )




    spotify_token = None
    spotify_client_token = None
    spotify_hashes = {}
    spotify_app_version = "1.2.62.452.g644d6321"
    playlists_spotify_cargadas = []  
    lbl_estado_spotify = ft.Text("Conecta con tu cookie sp_dc (cuenta gratis)", size=12, color=ft.Colors.GREY_400)
    lista_spotify_ui = ft.ListView(expand=True, spacing=4, padding=10)

    SP_WEB_HOST = "open." + "spotify" + ".com"
    SP_PARTNER_HOST = "api-partner." + "spotify" + ".com"
    SP_CTOK_HOST = "clienttoken." + "spotify" + ".com"
    
    
    ruta_sesion_spotify = os.path.join(raiz_sesion, ".spotify_session.json")


    async def _leer_sp_dc_guardado():
        val = (await prefs.get("spotify_sp_dc") or "").strip()
        if not val and os.path.isfile(ruta_sesion_spotify):
            try:
                with open(ruta_sesion_spotify, "r", encoding="utf-8") as f:
                    val = (json.load(f).get("sp_dc") or "").strip()
                if val:
                    await prefs.set("spotify_sp_dc", val)
            except Exception:
                pass
        return val

    async def _guardar_sp_dc(nuevo_sp_dc):
        nuevo_sp_dc = (nuevo_sp_dc or "").strip()
        if not nuevo_sp_dc:
            return
        await prefs.set("spotify_sp_dc", nuevo_sp_dc)
        try:
            with open(ruta_sesion_spotify, "w", encoding="utf-8") as f:
                json.dump({"sp_dc": nuevo_sp_dc}, f)
        except Exception:
            pass
   
    
    async def _obtener_token_web_sp_dc(sp_dc_cookie=None):
        nonlocal spotify_token, spotify_client_token, spotify_hashes, spotify_app_version
        cookie = (sp_dc_cookie or await _leer_sp_dc_guardado()).strip()
        if not cookie:
            raise RuntimeError("Falta la cookie sp_dc.")

        def _extraer_nuevo_sp_dc(resp, actual):
            for hdr_name, hdr_val in resp.headers.items():
                if hdr_name.lower() == "set-cookie" and "sp_dc=" in hdr_val:
                    m = re.search(r"sp_dc=([^;]+)", hdr_val)
                    if m and m.group(1).strip():
                        return m.group(1).strip()
            return actual


        def _fetch():
            import hmac, struct
            ctx = ssl.create_default_context()
            ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36"
            base_headers = {
                "Cookie": f"sp_dc={cookie}",
                "User-Agent": ua,
                "Accept": "*/*",
                "Accept-Language": "es-ES,es;q=0.9",
                "Origin": "https://" + SP_WEB_HOST,
                "Referer": "https://" + SP_WEB_HOST + "/",
                "App-Platform": "WebPlayer",
            }

            # req_home = urllib.request.Request("https://" + SP_WEB_HOST + "/", headers=base_headers)
            # with urllib.request.urlopen(req_home, timeout=12, context=ctx) as resp_h:
                # html = resp_h.read().decode("utf-8", errors="ignore")
            cookie_actualizada = cookie

            req_home = urllib.request.Request("https://" + SP_WEB_HOST + "/", headers=base_headers)
            with urllib.request.urlopen(req_home, timeout=12, context=ctx) as resp_h:
                cookie_actualizada = _extraer_nuevo_sp_dc(resp_h, cookie_actualizada)
                html = resp_h.read().decode("utf-8", errors="ignore")

                
            m_ver = re.search(r'"appVersion"\s*:\s*"([^"]+)"', html)
            ver_actual = m_ver.group(1) if m_ver else "1.2.62.452.g644d6321"

            # Obtener también los scripts de la ruta /search para asegurar el chunk de búsqueda
            try:
                req_s = urllib.request.Request("https://" + SP_WEB_HOST + "/search", headers=base_headers)
                with urllib.request.urlopen(req_s, timeout=10, context=ctx) as resp_s:
                    html += "\n" + resp_s.read().decode("utf-8", errors="ignore")
            except Exception:
                pass

            js_urls = list(dict.fromkeys(re.findall(r'src="(https://[^"]+\.js)"', html)))
            js_urls.sort(key=lambda u: 0 if ("search" in u or "web-player" in u or "xpui" in u) else 1)

            secret_nums = None
            totp_ver = "61"
            hashes_encontrados = {}

            for js_u in js_urls[:15]:
                try:
                    req_js = urllib.request.Request(js_u, headers={"User-Agent": ua})
                    with urllib.request.urlopen(req_js, timeout=12, context=ctx) as resp_j:
                        js_code = resp_j.read().decode("utf-8", errors="ignore")

                    if not secret_nums:
                        for pat in (
                            r'secret\s*:\s*\[([0-9,\s]{25,})\]',
                            r'\{secret:\[([0-9,\s]{25,})\],version:(\d+)\}',
                        ):
                            m_sec = re.search(pat, js_code)
                            if m_sec:
                                nums = [int(x.strip()) for x in m_sec.group(1).split(",") if x.strip().isdigit()]
                                if len(nums) >= 16:
                                    secret_nums = nums
                                    if m_sec.lastindex and m_sec.lastindex >= 2:
                                        totp_ver = m_sec.group(2)
                                    else:
                                        m_v = re.search(r'version\s*:\s*(\d+)', js_code[max(0, m_sec.start() - 80):m_sec.end() + 80])
                                        if m_v:
                                            totp_ver = m_v.group(1)
                                    break

                    for op in ("libraryV3", "fetchPlaylist", "searchDesktop", "searchModalResults"):
                        if op not in hashes_encontrados:
                            m_h = re.search(rf'"{op}"\s*,\s*"query"\s*,\s*"([a-f0-9]{{64}})"', js_code)
                            if not m_h:
                                m_h = re.search(rf'operationName\s*:\s*"{op}"[^}}]{{0,150}}sha256Hash\s*:\s*"([a-f0-9]{{64}})"', js_code)
                            if m_h:
                                hashes_encontrados[op] = m_h.group(1)

                    # Buscar el mapa de chunks de Webpack en web-player / xpui
                    if "searchDesktop" not in hashes_encontrados and "searchModalResults" not in hashes_encontrados and ("xpui" in js_u or "web-player" in js_u):
                        base_cdn = js_u.rsplit("/", 1)[0] + "/"
                        # Extraer todos los pares id:"hash" del mapa de chunks de Webpack
                        pares_chunks = re.findall(r'(\d+)\s*:\s*["\']([a-f0-9]{8,20})["\']', js_code)
                        # Filtrar los IDs de chunks cercanos a donde aparece la palabra "search" en el código
                        ids_cercanos = set()
                        for m_s in re.finditer(r'["\'][^"\']*search[^"\']*["\']', js_code, re.IGNORECASE):
                            trozo = js_code[max(0, m_s.start() - 400):m_s.end() + 400]
                            for cid in re.findall(r'\b(\d{3,6})\b', trozo):
                                ids_cercanos.add(cid)

                        urls_prioritarias = [f"{base_cdn}{cid}.{h}.js" for cid, h in pares_chunks if cid in ids_cercanos]
                        for u_ch in dict.fromkeys(urls_prioritarias[:25]):
                            try:
                                req_ch = urllib.request.Request(u_ch, headers={"User-Agent": ua})
                                with urllib.request.urlopen(req_ch, timeout=8, context=ctx) as resp_ch:
                                    ch_code = resp_ch.read().decode("utf-8", errors="ignore")
                                for op in ("searchDesktop", "searchModalResults"):
                                    m_h = re.search(rf'"{op}"\s*,\s*"query"\s*,\s*"([a-f0-9]{{64}})"', ch_code)
                                    if not m_h:
                                        m_h = re.search(rf'operationName\s*:\s*"{op}"[^}}]{{0,150}}sha256Hash\s*:\s*"([a-f0-9]{{64}})"', ch_code)
                                    if m_h:
                                        hashes_encontrados[op] = m_h.group(1)
                                if "searchDesktop" in hashes_encontrados or "searchModalResults" in hashes_encontrados:
                                    break
                            except Exception:
                                continue


                    if secret_nums and "libraryV3" in hashes_encontrados and ("searchDesktop" in hashes_encontrados or "searchModalResults" in hashes_encontrados):
                        break
                except Exception:
                    continue




            if cookie.startswith("BQ"):
                return cookie, None, hashes_encontrados, ver_actual, cookie_actualizada


            # Respaldo si Spotify ofuscó el array en un chunk dinámico
            if not secret_nums:
                secret_nums = [44, 55, 47, 42, 70, 40, 34, 114, 76, 74, 50, 111, 120, 97, 75, 76, 94, 102, 43, 69, 49, 120, 118, 80, 64, 78]
                totp_ver = "61"

            transformed = bytes([val ^ ((i % 33) + 9) for i, val in enumerate(secret_nums)])
            secret_bytes = "".join(str(b) for b in transformed).encode("ascii")

            ts = int(time.time())
            counter = struct.pack(">Q", ts // 30)
            digest = hmac.new(secret_bytes, counter, hashlib.sha1).digest()
            offset = digest[-1] & 0x0F
            code = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 1000000
            totp = f"{code:06d}"

            qs = urllib.parse.urlencode({
                "reason": "init",
                "productType": "web-player",
                "totp": totp,
                "totpServer": totp,
                "totpVer": str(totp_ver),
                "ts": str(ts),
            })
            
            # req_tok = urllib.request.Request("https://" + SP_WEB_HOST + "/api/token?" + qs, headers=base_headers)
            # with urllib.request.urlopen(req_tok, timeout=12, context=ctx) as resp_t:
                # datos_t = json.loads(resp_t.read().decode("utf-8", errors="ignore"))
                
            req_tok = urllib.request.Request("https://" + SP_WEB_HOST + "/api/token?" + qs, headers=base_headers)
            with urllib.request.urlopen(req_tok, timeout=12, context=ctx) as resp_t:
                cookie_actualizada = _extraer_nuevo_sp_dc(resp_t, cookie_actualizada)
                datos_t = json.loads(resp_t.read().decode("utf-8", errors="ignore"))
 

            access_tok = datos_t.get("accessToken")
            client_id = datos_t.get("clientId")
            if not access_tok:
                raise RuntimeError("Cookie sp_dc inválida o caducada.")

            c_tok = None
            if client_id:
                try:
                    ct_body = json.dumps({
                        "client_data": {
                            "client_version": ver_actual,
                            "client_id": client_id,
                            "js_sdk_data": {
                                "device_brand": "unknown",
                                "device_model": "unknown",
                                "os": "windows",
                                "os_version": "NT 10.0",
                                "device_id": secrets.token_hex(16),
                                "device_type": "computer",
                            },
                        }
                    }).encode("utf-8")
                    req_ct = urllib.request.Request(
                        "https://" + SP_CTOK_HOST + "/v1/clienttoken",
                        data=ct_body,
                        headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": ua},
                    )
                    with urllib.request.urlopen(req_ct, timeout=10, context=ctx) as resp_ct:
                        ct_data = json.loads(resp_ct.read().decode("utf-8", errors="ignore"))
                        c_tok = ((ct_data.get("granted_token") or {}).get("token"))
                except Exception:
                    pass

            return access_tok, c_tok, hashes_encontrados, ver_actual, cookie_actualizada



        tok, c_tok, hashes, ver_actual, cookie_nueva = await asyncio.to_thread(_fetch)
        if cookie_nueva and cookie_nueva != cookie:
            await _guardar_sp_dc(cookie_nueva)

        
        spotify_token = tok
        spotify_app_version = ver_actual
        if c_tok:
            spotify_client_token = c_tok
        spotify_hashes.update(hashes)
        return tok



    async def _spotify_gql(operation_name, variables):
        nonlocal spotify_token
        if not spotify_token or operation_name not in spotify_hashes:
            await _obtener_token_web_sp_dc()

        sha_hash = spotify_hashes.get(operation_name)
        if not sha_hash:
            raise RuntimeError(f"No se encontró hash para {operation_name}.")

        def _post(tok, ctok):
            ctx = ssl.create_default_context()
            payload = json.dumps({
                "variables": variables,
                "operationName": operation_name,
                "extensions": {"persistedQuery": {"version": 1, "sha256Hash": sha_hash}},
            }).encode("utf-8")
            url = "https://" + SP_PARTNER_HOST + "/pathfinder/v2/query"
            hdrs = {
                "Authorization": f"Bearer {tok}",
                "Content-Type": "application/json;charset=UTF-8",
                "Accept": "application/json",
                "App-Platform": "WebPlayer",
                "Spotify-App-Version": spotify_app_version,
                "Origin": "https://" + SP_WEB_HOST,
                "Referer": "https://" + SP_WEB_HOST + "/",
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/136.0.0.0 Safari/537.36",
            }
            if ctok:
                hdrs["client-token"] = ctok
            req = urllib.request.Request(url, data=payload, headers=hdrs)
            with urllib.request.urlopen(req, timeout=15, context=ctx) as resp:
                return json.loads(resp.read().decode("utf-8", errors="ignore"))

        try:
            return await asyncio.to_thread(_post, spotify_token, spotify_client_token)
        except urllib.error.HTTPError as err:
            if err.code in (401, 412):
                spotify_hashes.pop(operation_name, None)
                await _obtener_token_web_sp_dc()
                return await asyncio.to_thread(_post, spotify_token, spotify_client_token)
            detalle = err.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"Error {err.code}: {detalle[:90]}")



    

    async def iniciar_login_spotify(e=None):
        sp_dc_actual = (await prefs.get("spotify_sp_dc") or "").strip()
        txt_sp_dc = ft.TextField(
            value=sp_dc_actual,
            label="Cookie sp_dc",
            hint_text="Pega aquí el valor de sp_dc (ej. AQBx...)",
            password=True,
            can_reveal_password=True,
            text_size=13,
        )

        def _abrir_web(ev):
            url_web = "https://" + SP_WEB_HOST
            try:
                page.launch_url(url_web)
            except Exception:
                import webbrowser
                webbrowser.open(url_web)

        async def _guardar_y_conectar(ev):
            val = txt_sp_dc.value.strip()
            if val.startswith("sp_dc="):
                val = val.split("=", 1)[1].strip(";")
            if not val:
                lbl_estado_spotify.value = "⚠ Pega primero el valor de sp_dc."
                page.update()
                return
            await _guardar_sp_dc(val)
            dlg_sp.open = False
            page.update()
            await cargar_playlists_spotify()

        dlg_sp = ft.AlertDialog(
            title=ft.Text("Conectar Spotify (Gratis / Spotube)", weight=ft.FontWeight.BOLD),
            content=ft.Column(
                tight=True,
                spacing=8,
                controls=[
                    ft.Text(
                        "1. Inicia sesión en https://spotify.com en tu navegador.\n"
                        "2. Pulsa F12 -> Aplicación (o Almacenamiento) -> Cookies.\n"
                        "3. Copia el valor de la cookie 'sp_dc' y pégalo abajo:",
                        size=12,
                        color=ft.Colors.GREY_400,
                    ),
                    ft.Button("Abrir Reproductor Web", icon=ft.Icons.OPEN_IN_BROWSER, on_click=_abrir_web),
                    txt_sp_dc,
                ],
            ),
            actions=[
                ft.TextButton("Cancelar", on_click=lambda _: (setattr(dlg_sp, "open", False), page.update())),
                ft.Button("Conectar", icon=ft.Icons.CHECK, on_click=lambda e: page.run_task(_guardar_y_conectar, e)),
            ],
        )
        try:
            page.show_dialog(dlg_sp)
        except AttributeError:
            page.overlay.append(dlg_sp)
            dlg_sp.open = True
            page.update()


    async def _sp_web_rest_get(endpoint):
        nonlocal spotify_token
        if not spotify_token:
            await _obtener_token_web_sp_dc()

        def _req(tok):
            ctx = ssl.create_default_context()
            api_host = "api." + "spotify" + ".com"
            url = endpoint if endpoint.startswith("http") else ("https://" + api_host + "/v1" + endpoint)
            req = urllib.request.Request(
                url,
                headers={
                    "Authorization": f"Bearer {tok}",
                    "Accept": "application/json",
                    "App-Platform": "WebPlayer",
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/136.0.0.0 Safari/537.36",
                },
            )
            with urllib.request.urlopen(req, timeout=12, context=ctx) as resp:
                return json.loads(resp.read().decode("utf-8", errors="ignore"))

        try:
            return await asyncio.to_thread(_req, spotify_token)
        except urllib.error.HTTPError as err:
            if err.code == 401:
                await _obtener_token_web_sp_dc()
                return await asyncio.to_thread(_req, spotify_token)
            detalle = err.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"Error {err.code}: {detalle[:90]}")


    async def descargar_playlist_spotify(playlist_uri, nombre_playlist):
        lbl_estado_spotify.value = f"Extrayendo '{nombre_playlist}'..."
        page.update()

        canciones_busqueda = []
        offset = 0
        limit = 100

        try:
            while True:
                res = await _spotify_gql(
                    "fetchPlaylist",
                    {
                        "uri": playlist_uri,
                        "offset": offset,
                        "limit": limit,
                        "enableWatchFeedEntrypoint": False,
                    },
                )
                pl_v2 = ((res.get("data") or {}).get("playlistV2") or {})
                content = pl_v2.get("content") or {}
                items = content.get("items") or []
                total_count = content.get("totalCount") or 0

                for entry in items:
                    item_data = ((entry.get("itemV2") or {}).get("data") or {})
                    if item_data.get("__typename") != "Track":
                        continue
                    titulo = (item_data.get("name") or "").strip()
                    artistas_items = ((item_data.get("artists") or {}).get("items") or [])
                    artistas = ", ".join(
                        (a.get("profile") or {}).get("name", "")
                        for a in artistas_items
                        if (a.get("profile") or {}).get("name")
                    )
                    if titulo:
                        consulta = f"{artistas} - {titulo}" if artistas else titulo
                        canciones_busqueda.append((f"ytsearch1:{consulta}", consulta))

                offset += len(items)
                if not items or offset >= total_count:
                    break
        except Exception as ex:
            lbl_estado_spotify.value = f"Error: {str(ex)[:65]}"
            page.update()
            return

        if not canciones_busqueda:
            lbl_estado_spotify.value = "No se encontraron canciones en la playlist."
            page.update()
            return

        tabs.selected_index = 4
        page.update()

        def _lanzar_descarga_spotify():
            nonlocal descarga_en_curso
            if descarga_en_curso:
                log("⚠ Ya hay una descarga en curso.")
                return
            descarga_en_curso = True
            try:
                os.makedirs(ruta_actual, exist_ok=True)
                total = len(canciones_busqueda)
                completadas = exitosas = fallidas = 0
                max_hilos = limitar_hilos_descarga()

                ui_sync(lambda: (
                    setattr(btn_descargar, "disabled", True),
                    setattr(log_column, "controls", []),
                    setattr(progress_bar, "visible", True),
                    setattr(progress_bar, "value", 0),
                    setattr(status_text, "value", f"Spotify: 0/{total} ({max_hilos} hilos)..."),
                ))

                def _bajar_pista(item):
                    nonlocal completadas, exitosas, fallidas
                    yt_query, nombre_pista = item
                    carpeta_caratulas = os.path.join(ruta_actual, ".caratulas")
                    os.makedirs(carpeta_caratulas, exist_ok=True)

                    descargado_ok = False
                    ultimo_err = None

                    for clientes in list(clientes_yt_orden):
                        ydl_opts = {
                            "format": "bestaudio[ext=m4a]/bestaudio/best[ext=mp4]/best/b",
                            "noplaylist": True,
                            "outtmpl": {
                                "default": os.path.join(ruta_actual, "%(title)s.%(ext)s"),
                                "thumbnail": f"{carpeta_caratulas}/%(title)s.%(ext)s",
                            },
                            "writethumbnail": True,
                            "quiet": True,
                            "no_warnings": True,
                            "logger": _LoggerSilencioso(),
                            "nocheckcertificate": False,
                            "retries": 3,
                            "extractor_args": {"youtube": {"player_client": clientes}},
                        }
                        if not os.path.exists("/storage/emulated/0") and clientes[0] in ("mweb", "web", "web_safari"):
                            ydl_opts['cookiesfrombrowser'] = ('firefox',)

                        try:
                            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                                info = ydl.extract_info(yt_query, download=True)
                                entry = (info.get("entries") or [info])[0] if info else None
                                if not entry:
                                    raise RuntimeError("No encontrada")
                                ruta_archivo = ydl.prepare_filename(entry)
                                base_nombre, _ = os.path.splitext(os.path.basename(ruta_archivo))
                                incrustar_caratula_en_audio(ruta_archivo, entry.get("thumbnail"), carpeta_caratulas, base_nombre)
                                if clientes in clientes_yt_orden and clientes_yt_orden[0] != clientes:
                                    clientes_yt_orden.remove(clientes)
                                    clientes_yt_orden.insert(0, clientes)
                                with ui_lock:
                                    exitosas += 1
                                log(f"✔ [{clientes[0]}] {nombre_pista}")
                                descargado_ok = True
                                break
                        except Exception as err:
                            ultimo_err = err
                            continue



                    if not descargado_ok:
                        with ui_lock:
                            fallidas += 1
                        log(f"✖ {nombre_pista}: {str(ultimo_err)[:50]}")

                    with ui_lock:
                        completadas += 1
                        c_s, e_s, f_s = completadas, exitosas, fallidas
                    ui_sync(lambda: (
                        setattr(progress_bar, "value", c_s / total),
                        setattr(status_text, "value", f"Spotify: {c_s}/{total} (✔ {e_s} | ✖ {f_s})"),
                    ))


                with ThreadPoolExecutor(max_workers=limitar_hilos_descarga(max_hilos)) as executor:
                    for f in [executor.submit(_bajar_pista, it) for it in canciones_busqueda]:
                        try:
                            f.result()
                        except Exception:
                            pass

                ui_sync(lambda: (
                    escanear_canciones(),
                    setattr(status_text, "value", f"¡Spotify finalizado! ✔ {exitosas} | ✖ {fallidas}"),
                    setattr(btn_descargar, "disabled", False),
                ))
            finally:
                descarga_en_curso = False

        threading.Thread(target=_lanzar_descarga_spotify, daemon=True).start()
        
    async def descargar_todas_playlists_spotify(e=None):
        if not playlists_spotify_cargadas:
            lbl_estado_spotify.value = "⚠ No hay playlists cargadas para descargar."
            page.update()
            return

        lbl_estado_spotify.value = f"Extrayendo {len(playlists_spotify_cargadas)} playlists..."
        page.update()

        todas_las_canciones = []

        for uri, nombre in list(playlists_spotify_cargadas):
            # Limpiar el nombre de la playlist para que sea válido como carpeta en Android/Windows
            nombre_carpeta = re.sub(r'[\\/*?:"<>|]', "_", (nombre or "Playlist")).strip().rstrip(".") or "Playlist"
            vistos_en_playlist = set()
            offset = 0
            limit = 100
            try:
                while True:
                    res = await _spotify_gql(
                        "fetchPlaylist",
                        {
                            "uri": uri,
                            "offset": offset,
                            "limit": limit,
                            "enableWatchFeedEntrypoint": False,
                        },
                    )
                    pl_v2 = ((res.get("data") or {}).get("playlistV2") or {})
                    content = pl_v2.get("content") or {}
                    items = content.get("items") or []
                    total_count = content.get("totalCount") or 0

                    for entry in items:
                        item_data = ((entry.get("itemV2") or {}).get("data") or {})
                        if item_data.get("__typename") != "Track":
                            continue
                        titulo = (item_data.get("name") or "").strip()
                        artistas_items = ((item_data.get("artists") or {}).get("items") or [])
                        artistas = ", ".join(
                            (a.get("profile") or {}).get("name", "")
                            for a in artistas_items
                            if (a.get("profile") or {}).get("name")
                        )
                        if titulo:
                            consulta = f"{artistas} - {titulo}" if artistas else titulo
                            if consulta not in vistos_en_playlist:
                                vistos_en_playlist.add(consulta)
                                todas_las_canciones.append((f"ytsearch1:{consulta}", consulta, nombre_carpeta))

                    offset += len(items)
                    if not items or offset >= total_count:
                        break
            except Exception:
                continue

        if not todas_las_canciones:
            lbl_estado_spotify.value = "No se pudieron extraer canciones."
            page.update()
            return

        tabs.selected_index = 4
        page.update()

        def _lanzar_descarga_masiva():
            nonlocal descarga_en_curso
            if descarga_en_curso:
                log("⚠ Ya hay una descarga en curso.")
                return
            descarga_en_curso = True
            try:
                os.makedirs(ruta_actual, exist_ok=True)
                total = len(todas_las_canciones)
                completadas = exitosas = fallidas = 0
                max_hilos = limitar_hilos_descarga()

                ui_sync(lambda: (
                    setattr(btn_descargar, "disabled", True),
                    setattr(log_column, "controls", []),
                    setattr(progress_bar, "visible", True),
                    setattr(progress_bar, "value", 0),
                    setattr(status_text, "value", f"Spotify Total: 0/{total} ({max_hilos} hilos)..."),
                ))

                def _bajar_pista(item):
                    nonlocal completadas, exitosas, fallidas
                    yt_query, nombre_pista, nombre_carpeta = item
                    carpeta_destino = os.path.join(ruta_actual, nombre_carpeta)
                    carpeta_caratulas = os.path.join(carpeta_destino, ".caratulas")
                    os.makedirs(carpeta_caratulas, exist_ok=True)

                    descargado_ok = False
                    ultimo_err = None

                    for clientes in list(clientes_yt_orden):
                        ydl_opts = {
                            "format": "bestaudio[ext=m4a]/bestaudio/best[ext=mp4]/best/b",
                            "noplaylist": True,
                            "outtmpl": {
                                "default": os.path.join(carpeta_destino, "%(title)s.%(ext)s"),
                                "thumbnail": f"{carpeta_caratulas}/%(title)s.%(ext)s",
                            },
                            "writethumbnail": True,
                            "quiet": True,
                            "no_warnings": True,
                            "logger": _LoggerSilencioso(),
                            "nocheckcertificate": False,
                            "retries": 3,
                            "extractor_args": {"youtube": {"player_client": clientes}},
                        }
                        if not os.path.exists("/storage/emulated/0") and clientes[0] in ("mweb", "web", "web_safari"):
                            ydl_opts['cookiesfrombrowser'] = ('firefox',)

                        try:
                            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                                info = ydl.extract_info(yt_query, download=True)
                                entry = (info.get("entries") or [info])[0] if info else None
                                if not entry:
                                    raise RuntimeError("No encontrada")
                                ruta_archivo = ydl.prepare_filename(entry)
                                base_nombre, _ = os.path.splitext(os.path.basename(ruta_archivo))
                                incrustar_caratula_en_audio(ruta_archivo, entry.get("thumbnail"), carpeta_caratulas, base_nombre)
                                if clientes in clientes_yt_orden and clientes_yt_orden[0] != clientes:
                                    clientes_yt_orden.remove(clientes)
                                    clientes_yt_orden.insert(0, clientes)
                                with ui_lock:
                                    exitosas += 1
                                log(f"✔ [{clientes[0]}] [{nombre_carpeta}] {nombre_pista}")
                                descargado_ok = True
                                break
                        except Exception as err:
                            ultimo_err = err
                            continue



                    if not descargado_ok:
                        with ui_lock:
                            fallidas += 1
                        log(f"✖ [{nombre_carpeta}] {nombre_pista}: {str(ultimo_err)[:50]}")

                    with ui_lock:
                        completadas += 1
                        c_s, e_s, f_s = completadas, exitosas, fallidas
                    ui_sync(lambda: (
                        setattr(progress_bar, "value", c_s / total),
                        setattr(status_text, "value", f"Spotify Total: {c_s}/{total} (✔ {e_s} | ✖ {f_s})"),
                    ))

                with ThreadPoolExecutor(max_workers=limitar_hilos_descarga(max_hilos)) as executor:
                    for f in [executor.submit(_bajar_pista, it) for it in todas_las_canciones]:
                        try:
                            f.result()
                        except Exception:
                            pass

                ui_sync(lambda: (
                    escanear_canciones(),
                    setattr(status_text, "value", f"¡Todas las listas descargadas! ✔ {exitosas} | ✖ {fallidas}"),
                    setattr(btn_descargar, "disabled", False),
                ))
            finally:
                descarga_en_curso = False

        threading.Thread(target=_lanzar_descarga_masiva, daemon=True).start()




    async def cargar_playlists_spotify(e=None):
        nonlocal playlists_spotify_cargadas  
        playlists_spotify_cargadas = []      
        lista_spotify_ui.controls = [
            ft.Container(padding=20, alignment=ft.Alignment.CENTER, content=ft.ProgressRing(color="#81C8A0"))
        ]
        page.update()

        try:
            await _obtener_token_web_sp_dc()
            res = await _spotify_gql(
                "libraryV3",
                {
                    "filters": ["Playlists"],
                    "order": None,
                    "textFilter": "",
                    "features": ["LIKED_SONGS", "YOUR_EPISODES_V2", "PRERELEASES", "EVENTS"],
                    "limit": 50,
                    "offset": 0,
                    "flatten": False,
                    "expandedFolders": [],
                    "folderUri": None,
                    "includeFoldersWhenFlattening": True,
                },
            )
            lbl_estado_spotify.value = "Conectado (cuenta gratuita)"
            lib_items = ((((res.get("data") or {}).get("me") or {}).get("libraryV3") or {}).get("items") or [])

            items_ui = []
            for entry in lib_items:
                item_wrap = entry.get("item") or {}
                uri = item_wrap.get("_uri") or ""
                data = item_wrap.get("data") or {}
                typename = data.get("__typename") or ""

                if typename == "PseudoPlaylist":
                    nombre = data.get("name") or "Canciones que te gustan"
                    total_pistas = data.get("count") or 0
                    if uri:
                        playlists_spotify_cargadas.append((uri, nombre))
                    items_ui.append(
                        ft.ListTile(
                            leading=ft.Icon(ft.Icons.FAVORITE, color="#81C8A0"),
                            title=ft.Text(nombre, weight=ft.FontWeight.BOLD),
                            subtitle=ft.Text(f"{total_pistas} canciones", size=12, color=ft.Colors.GREY_400),
                            trailing=ft.IconButton(
                                icon=ft.Icons.DOWNLOAD,
                                tooltip="Descargar playlist",
                                on_click=lambda _, u=uri, n=nombre: page.run_task(descargar_playlist_spotify, u, n),
                            ),
                            on_click=lambda _, u=uri, n=nombre: page.run_task(reproducir_playlist_spotify, u, n),  # <-- CAMBIADO
                        )
                    )
                elif typename == "Playlist":
                    nombre = data.get("name") or "Playlist"
                    if uri:
                        playlists_spotify_cargadas.append((uri, nombre))
                    sources = (((data.get("images") or {}).get("items") or [{}])[0].get("sources") or [])
                    cover = sources[0].get("url") if sources else None
                    owner = (((data.get("ownerV2") or {}).get("data") or {}).get("name") or "")

                    leading_widget = (
                        ft.Container(
                            width=42,
                            height=42,
                            border_radius=6,
                            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                            content=ft.Image(src=cover, width=42, height=42, fit=ft.BoxFit.COVER),
                        )
                        if cover
                        else ft.Icon(ft.Icons.QUEUE_MUSIC, color="#81C8A0")
                    )

                    items_ui.append(
                        ft.ListTile(
                            leading=leading_widget,
                            title=ft.Text(nombre, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                            subtitle=ft.Text(owner if owner else "Playlist de Spotify", size=12, color=ft.Colors.GREY_400),
                            trailing=ft.IconButton(
                                icon=ft.Icons.DOWNLOAD,
                                tooltip="Descargar playlist",
                                on_click=lambda _, u=uri, n=nombre: page.run_task(descargar_playlist_spotify, u, n),
                            ),
                            on_click=lambda _, u=uri, n=nombre: page.run_task(reproducir_playlist_spotify, u, n),  # <-- CAMBIADO
                        )
                    )

            lista_spotify_ui.controls = items_ui if items_ui else [ft.Text("No se encontraron playlists.", color=ft.Colors.GREY_400)]




        except Exception as ex:
            lbl_estado_spotify.value = str(ex)
            lista_spotify_ui.controls = [
                ft.Container(
                    padding=20,
                    alignment=ft.Alignment.CENTER,
                    content=ft.Button(
                        "Conectar con cookie sp_dc",
                        icon=ft.Icons.COOKIE,
                        bgcolor="#81C8A0",
                        color=ft.Colors.WHITE,
                        on_click=lambda _: page.run_task(iniciar_login_spotify),
                    ),
                )
            ]
        page.update()



    vista_spotify = ft.Column(
        expand=True,
        controls=[
            ft.Container(
                padding=ft.Padding.only(left=10, right=10, top=10, bottom=4),
                content=ft.Column(
                    spacing=6,
                    controls=[
                        ft.Row(
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            wrap=True,
                            controls=[
                                ft.Row(
                                    spacing=6,
                                    controls=[
                                        ft.Button(
                                            "Conectar Spotify",
                                            icon=ft.Icons.LOGIN,
                                            bgcolor="#81C8A0",
                                            color=ft.Colors.WHITE,
                                            on_click=lambda e: page.run_task(iniciar_login_spotify, e),
                                        ),
                                        ft.Button(
                                            "Descargar todas",
                                            icon=ft.Icons.DOWNLOAD_FOR_OFFLINE,
                                            bgcolor=ft.Colors.GREY_800,
                                            color=ft.Colors.GREEN_300,
                                            on_click=lambda e: page.run_task(descargar_todas_playlists_spotify, e),
                                        ),
                                    ],
                                ),
                                ft.IconButton(
                                    icon=ft.Icons.REFRESH,
                                    tooltip="Recargar playlists",
                                    on_click=lambda e: page.run_task(cargar_playlists_spotify, e),
                                ),
                            ],
                        ),

                        lbl_estado_spotify,
                    ],
                ),
            ),
            ft.Divider(height=1),
            lista_spotify_ui,
        ],
    )
   
    ruta_historial = os.path.join(raiz_sesion, ".historial_reproduccion.json")
    historial_reproduccion = []
    lista_historial_ui = ft.ListView(expand=True, spacing=4, padding=10)

    def _cargar_historial_disco():
        nonlocal historial_reproduccion
        if os.path.isfile(ruta_historial):
            try:
                with open(ruta_historial, "r", encoding="utf-8") as f:
                    datos = json.load(f)
                    if isinstance(datos, list):
                        historial_reproduccion = datos
            except Exception:
                historial_reproduccion = []

    def _guardar_historial_disco():
        try:
            with open(ruta_historial, "w", encoding="utf-8") as f:
                json.dump(historial_reproduccion[:150], f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def actualizar_lista_historial_ui():
        lista_historial_ui.controls.clear()
        if not historial_reproduccion:
            lista_historial_ui.controls.append(
                ft.Container(
                    padding=20,
                    alignment=ft.Alignment.CENTER,
                    content=ft.Text("Aún no has reproducido ninguna canción.", color=ft.Colors.GREY_400, size=13),
                )
            )
            return

        for item in historial_reproduccion:
            titulo = item.get("titulo", "Desconocido")
            tipo = item.get("tipo", "local")
            recurso = item.get("recurso", "")
            fecha = item.get("fecha", "")

            if tipo == "local":
                icono = ft.Icon(ft.Icons.MUSIC_NOTE, color="#81C8A0")
                sub = f"Local • {fecha}"
            elif tipo == "radio":
                icono = ft.Icon(ft.Icons.RADIO, color=ft.Colors.RED_400)
                sub = f"Radio • {fecha}"
            else:
                icono = ft.Icon(ft.Icons.ONDEMAND_VIDEO, color="#81C8A0")
                sub = f"Streaming • {fecha}"

            async def _reproducir_desde_historial(_, t=titulo, tp=tipo, rec=recurso):
                if tp == "local":
                    carpeta_item = os.path.dirname(rec)
                    archivo_item = os.path.basename(rec)
                    if os.path.isfile(rec):
                        if carpeta_item != ruta_actual:
                            establecer_carpeta(carpeta_item)
                        if archivo_item in canciones_locales:
                            await reproducir_indice(canciones_locales.index(archivo_item))
                    else:
                        status_text.value = "El archivo local ya no existe."
                        page.update()
                elif tp == "radio":
                    await reproducir_radio(t.replace("📻 ", ""), rec)
                else:
                    await reproducir_video_youtube(rec, t)

            lista_historial_ui.controls.append(
                ft.ListTile(
                    dense=True,
                    leading=icono,
                    title=ft.Text(titulo, size=13, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    subtitle=ft.Text(sub, size=11, color=ft.Colors.GREY_400),
                    on_click=_reproducir_desde_historial,
                )
            )

    def registrar_en_historial(titulo, tipo, recurso):
        nonlocal historial_reproduccion
        if not titulo or not recurso:
            return
        # Evitar duplicado consecutivo inmediato
        if historial_reproduccion and historial_reproduccion[0].get("recurso") == recurso:
            historial_reproduccion[0]["fecha"] = time.strftime("%d/%m %H:%M")
        else:
            historial_reproduccion = [
                h for h in historial_reproduccion if h.get("recurso") != recurso
            ]
            historial_reproduccion.insert(0, {
                "titulo": titulo,
                "tipo": tipo,
                "recurso": recurso,
                "fecha": time.strftime("%d/%m %H:%M"),
            })
            historial_reproduccion = historial_reproduccion[:150]

        _guardar_historial_disco()
        actualizar_lista_historial_ui()

    def limpiar_historial(e=None):
        nonlocal historial_reproduccion
        historial_reproduccion = []
        _guardar_historial_disco()
        actualizar_lista_historial_ui()
        page.update()

    vista_historial = ft.Column(
        expand=True,
        controls=[
            ft.Container(
                padding=ft.Padding.only(left=12, right=12, top=10, bottom=4),
                content=ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Text("Historial reciente", size=14, weight=ft.FontWeight.BOLD),
                        ft.TextButton(
                            "Borrar historial",
                            icon=ft.Icons.DELETE_SWEEP,
                            on_click=limpiar_historial,
                        ),
                    ],
                ),
            ),
            ft.Divider(height=1),
            lista_historial_ui,
        ],
    )
    
    lista_sugerencias_ui = ft.ListView(expand=True, spacing=16, padding=ft.Padding.symmetric(horizontal=14, vertical=10))
    caratulas_artistas_cache = {}

    def _saludo_segun_hora():
        hora = time.localtime().tm_hour
        if 6 <= hora < 13:
            return "Buenos días"
        elif 13 <= hora < 21:
            return "Buenas tardes"
        return "Buenas noches"

    def _extraer_artistas_favoritos():
        conteo = {}
        for item in historial_reproduccion:
            if item.get("tipo") == "radio":
                continue
            titulo = item.get("titulo", "")
            limpio = re.sub(r"\(.*?\)|\[.*?\]", "", titulo).strip()
            artista = (
                limpio.split(" - ", 1)[0].strip()
                if " - " in limpio
                else limpio.split(",")[0].strip()
            )
            if len(artista) >= 2:
                clave = artista.lower()
                if clave not in conteo:
                    conteo[clave] = {"nombre": artista, "veces": 0}
                conteo[clave]["veces"] += 1
        ordenados = sorted(conteo.values(), key=lambda x: x["veces"], reverse=True)
        return [x["nombre"] for x in ordenados[:6]]
        

    def _consultar_bases_datos_publicas(termino, limite=25):
        ctx = ssl.create_default_context()
        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/136.0.0.0 Safari/537.36"
        resultados = []
        vistos = set()

        host_dz = "api." + "deezer" + ".com"
        host_it = "itunes." + "apple" + ".com"

        def _agregar(artista, titulo, cover=""):
            a = (artista or "").strip()
            t = (titulo or "").strip()
            if not a or not t:
                return
            if any(p in t.lower() for p in ("karaoke", "instrumental", "tribute", "ringtone")):
                return
            clave = f"{a.lower()} - {re.sub(r'\(.*?\)', '', t).strip().lower()}"
            if clave not in vistos:
                vistos.add(clave)
                if cover and a.lower() not in caratulas_artistas_cache:
                    caratulas_artistas_cache[a.lower()] = cover
                resultados.append((a, t))

        # 1. Deezer API
        try:
            url_dz = f"https://{host_dz}/search?q={urllib.parse.quote(termino)}&limit={limite}"
            with urllib.request.urlopen(urllib.request.Request(url_dz, headers={"User-Agent": ua}), timeout=4, context=ctx) as resp:
                datos = json.loads(resp.read().decode("utf-8", errors="ignore"))
            for item in (datos.get("data") or []):
                _agregar(
                    (item.get("artist") or {}).get("name"),
                    item.get("title_short") or item.get("title"),
                    (item.get("album") or {}).get("cover_medium") or "",
                )
        except Exception:
            pass

        # 2. iTunes API
        if len(resultados) < limite:
            try:
                url_it = f"https://{host_it}/search?term={urllib.parse.quote(termino)}&media=music&entity=song&limit={limite}"
                with urllib.request.urlopen(urllib.request.Request(url_it, headers={"User-Agent": ua}), timeout=4, context=ctx) as resp:
                    datos = json.loads(resp.read().decode("utf-8", errors="ignore"))
                for item in (datos.get("results") or []):
                    _agregar(
                        item.get("artistName"),
                        item.get("trackName"),
                        (item.get("artworkUrl100") or "").replace("100x100bb", "400x400bb"),
                    )
            except Exception:
                pass

        return resultados



    listas_para_precargar = []
    consultas_para_precargar = []
    cache_colas_para_ti = {}  # clave -> (lista_canciones, timestamp_expira)

    def _obtener_canciones_sueltas_spotify(artistas_lista):
        clave_cache = "mix_" + "_".join(sorted(a.lower() for a in artistas_lista))
        ahora = time.monotonic()
        if clave_cache in cache_colas_para_ti:
            cola_guardada, expira = cache_colas_para_ti[clave_cache]
            if ahora < expira and cola_guardada:
                return list(cola_guardada)

        ctx = ssl.create_default_context()
        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/136.0.0.0 Safari/537.36"
        cola_propios = []
        cola_descubrimiento = []
        vistos = set()
        lock_vistos = threading.Lock()

        def _buscar_en_catalogo(nombre_art, destino_lista, limite=6):
            pistas = _consultar_bases_datos_publicas(nombre_art, limite=limite)
            for artist, track in pistas:
                titulo_limpio = f"{artist} - {track}"
                with lock_vistos:
                    if titulo_limpio.lower() not in vistos:
                        vistos.add(titulo_limpio.lower())
                        destino_lista.append((f"ytsearch1:{titulo_limpio}", titulo_limpio))

        def _buscar_similares(art):
            dz_host = "api." + "deezer" + ".com"
            encontrados = []
            try:
                url_dz = f"https://{dz_host}/search/artist?q={urllib.parse.quote(art)}&limit=1"
                with urllib.request.urlopen(urllib.request.Request(url_dz, headers={"User-Agent": ua}), timeout=3, context=ctx) as r_dz:
                    res_dz = json.loads(r_dz.read().decode("utf-8", errors="ignore")).get("data") or []
                if res_dz and res_dz[0].get("id"):
                    url_rel = f"https://{dz_host}/artist/{res_dz[0]['id']}/related?limit=4"
                    with urllib.request.urlopen(urllib.request.Request(url_rel, headers={"User-Agent": ua}), timeout=3, context=ctx) as r_rel:
                        for rel in (json.loads(r_rel.read().decode("utf-8", errors="ignore")).get("data") or []):
                            nom_rel = (rel.get("name") or "").strip()
                            if nom_rel and nom_rel.lower() not in [a.lower() for a in artistas_lista]:
                                encontrados.append(nom_rel)
            except Exception:
                pass
            return encontrados

        limite_base = max(6, 20 // max(1, len(artistas_lista)))
        artistas_similares = []

        # Ejecutar búsquedas de artistas y similares en paralelo
        with ThreadPoolExecutor(max_workers=3) as pool:
            f_propios = [pool.submit(_buscar_en_catalogo, art, cola_propios, limite_base) for art in artistas_lista]
            f_sim = [pool.submit(_buscar_similares, art) for art in artistas_lista[:3]]
            for f in f_propios:
                f.result()
            for f in f_sim:
                artistas_similares.extend(f.result())

            similares_unicos = list(dict.fromkeys(artistas_similares))[:5]
            f_desc = [pool.submit(_buscar_en_catalogo, sim, cola_descubrimiento, 3) for sim in similares_unicos]
            for f in f_desc:
                f.result()

        random.shuffle(cola_propios)
        random.shuffle(cola_descubrimiento)

        mezcla_final = []
        i_p, i_d = 0, 0
        while len(mezcla_final) < 30 and (i_p < len(cola_propios) or i_d < len(cola_descubrimiento)):
            for _ in range(2):
                if i_p < len(cola_propios):
                    mezcla_final.append(cola_propios[i_p])
                    i_p += 1
            if i_d < len(cola_descubrimiento):
                mezcla_final.append(cola_descubrimiento[i_d])
                i_d += 1

        if not mezcla_final:
            for art in artistas_lista:
                mezcla_final.append((f"ytsearch1:{art} audio", f"{art} - Mix"))

        resultado = mezcla_final[:30]
        if resultado:
            cache_colas_para_ti[clave_cache] = (list(resultado), time.monotonic() + 3600)
        return resultado





    async def _cargar_portadas_artistas_bg(artistas_lista):
        djs_club = [
            "Keinemusik",
            "Anyma",
            "Ben Böhmer",
            "Sébastien Léger",
            "Miss Monique",
            "John Summit",
            "Charlotte de Witte",
        ]
        todos = list(dict.fromkeys(list(artistas_lista) + djs_club))
        pendientes = [a for a in todos if a.lower() not in caratulas_artistas_cache]

        if not pendientes:
            return

        def _fetch_covers():
            ctx = ssl.create_default_context()
            ua = "Mozilla/5.0"
            it_host = "itunes.apple" + ".com"
            hubo = False
            for art in pendientes:
                try:
                    q = urllib.parse.quote(art)
                    url = f"https://{it_host}/search?term={q}&media=music&entity=song&limit=1"
                    req = urllib.request.Request(url, headers={"User-Agent": ua})
                    with urllib.request.urlopen(req, timeout=6, context=ctx) as resp:
                        res = json.loads(resp.read().decode("utf-8", errors="ignore")).get("results") or []
                    if res and res[0].get("artworkUrl100"):
                        caratulas_artistas_cache[art.lower()] = res[0]["artworkUrl100"].replace("100x100bb", "400x400bb")
                        hubo = True
                except Exception:
                    continue
            return hubo

        if await asyncio.to_thread(_fetch_covers):
            generar_sugerencias_historial(cargar_covers=False)


    async def reproducir_mix_sugerido(artistas_lista, nombre_mix):
        nonlocal videos_yt_actuales, indice_video_yt, token_reproduccion
        token_reproduccion += 1
        mi_token_mix = token_reproduccion
        lbl_cancion_actual.value = f"Preparando {nombre_mix}..."
        lbl_tiempo.value = "00:00 / 00:00"
        slider_progreso.max = 100
        slider_progreso.value = 0
        barra_carga_stream.visible = True
        page.update()

        try:
            cola_mix = await asyncio.to_thread(_obtener_canciones_sueltas_spotify, artistas_lista)
        except Exception as ex:
            barra_carga_stream.visible = False
            lbl_cancion_actual.value = f"Error en mix: {str(ex)[:45]}"
            page.update()
            return

        if mi_token_mix != token_reproduccion:
            return

        if not cola_mix and artistas_lista:
            cola_mix = [(f"ytsearch1:{art} hits", f"Mix {art}") for art in artistas_lista]

        if not cola_mix:
            barra_carga_stream.visible = False
            lbl_cancion_actual.value = "No se encontraron canciones para este mix."
            page.update()
            return

        videos_yt_actuales = cola_mix
        indice_video_yt = 0
        v_url, tit = videos_yt_actuales[0]
        await reproducir_video_youtube(v_url, tit, idx_lista=0)


    def _obtener_top_spotify_es():
        ahora = time.monotonic()
        if "top_es" in cache_colas_para_ti:
            cola_g, exp = cache_colas_para_ti["top_es"]
            if ahora < exp and cola_g:
                return list(cola_g)

        ctx = ssl.create_default_context()
        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/136.0.0.0 Safari/537.36"
        cola = []
        vistos = set()
        host_dz = "api." + "deezer" + ".com"
        host_rss = "rss." + "applemarketingtools" + ".com"

        def _meter(art, tit):
            consulta = f"{art.strip()} - {tit.strip()}"
            if art and tit and consulta.lower() not in vistos:
                vistos.add(consulta.lower())
                cola.append((f"ytsearch1:{consulta}", consulta))

        for path_dz in ("/playlist/1116190041/tracks?limit=35", "/chart/0/tracks?limit=35"):
            if cola:
                break
            try:
                with urllib.request.urlopen(urllib.request.Request(f"https://{host_dz}{path_dz}", headers={"User-Agent": ua}), timeout=4, context=ctx) as resp:
                    datos = json.loads(resp.read().decode("utf-8", errors="ignore"))
                for tr in (datos.get("data") or []):
                    _meter((tr.get("artist") or {}).get("name", ""), tr.get("title_short") or tr.get("title", ""))
            except Exception:
                continue

        if not cola:
            try:
                with urllib.request.urlopen(urllib.request.Request(f"https://{host_rss}/api/v2/es/music/most-played/35/songs.json", headers={"User-Agent": ua}), timeout=4, context=ctx) as resp_rss:
                    datos_rss = json.loads(resp_rss.read().decode("utf-8", errors="ignore"))
                for item in ((datos_rss.get("feed") or {}).get("results") or []):
                    _meter(item.get("artistName", ""), item.get("name", ""))
            except Exception:
                pass

        res = cola[:35]
        if res:
            cache_colas_para_ti["top_es"] = (list(res), time.monotonic() + 3600)
        return res





    async def reproducir_top_spotify(e=None):
        nonlocal videos_yt_actuales, indice_video_yt, token_reproduccion
        token_reproduccion += 1
        mi_token_mix = token_reproduccion
        lbl_cancion_actual.value = "Cargando Top 50: España..."
        lbl_tiempo.value = "00:00 / 00:00"
        slider_progreso.max = 100
        slider_progreso.value = 0
        barra_carga_stream.visible = True
        page.update()

        try:
            cola_top = await asyncio.to_thread(_obtener_top_spotify_es)
        except Exception as ex:
            barra_carga_stream.visible = False
            lbl_cancion_actual.value = f"Error al cargar Top: {str(ex)[:45]}"
            page.update()
            return

        if mi_token_mix != token_reproduccion:
            return

        if not cola_top:
            barra_carga_stream.visible = False
            lbl_cancion_actual.value = "No se pudo obtener el Top."
            page.update()
            return

        videos_yt_actuales = cola_top
        indice_video_yt = 0
        v_url, tit = videos_yt_actuales[0]
        await reproducir_video_youtube(v_url, tit, idx_lista=0)





    def descargar_cola_canciones(cola_canciones, nombre_lista="Lista sugerida"):
        if not cola_canciones:
            return
        tabs.selected_index = 4
        page.update()

        def _tarea_descarga_cola():
            nonlocal descarga_en_curso
            if descarga_en_curso:
                log("⚠ Ya hay una descarga en curso. Espera a que termine.")
                return
            descarga_en_curso = True
            try:
                os.makedirs(ruta_actual, exist_ok=True)
                total = len(cola_canciones)
                completadas = exitosas = fallidas = 0
                max_hilos = limitar_hilos_descarga()

                ui_sync(lambda: (
                    setattr(btn_descargar, "disabled", True),
                    setattr(log_column, "controls", []),
                    setattr(progress_bar, "visible", True),
                    setattr(progress_bar, "value", 0),
                    setattr(status_text, "value", f"{nombre_lista}: 0/{total} ({max_hilos} hilos)..."),
                ))

                def _bajar_item(item):
                    nonlocal completadas, exitosas, fallidas
                    yt_query, titulo_pista = item
                    carpeta_caratulas = os.path.join(ruta_actual, ".caratulas")
                    os.makedirs(carpeta_caratulas, exist_ok=True)

                    descargado_ok = False
                    ultimo_err = None

                    for clientes in list(clientes_yt_orden):
                        ydl_opts = {
                            "format": "bestaudio[ext=m4a]/bestaudio/best/b",
                            "noplaylist": True,
                            "outtmpl": {
                                "default": os.path.join(ruta_actual, "%(title)s.%(ext)s"),
                                "thumbnail": f"{carpeta_caratulas}/%(title)s.%(ext)s",
                            },
                            "writethumbnail": True,
                            "quiet": True,
                            "no_warnings": True,
                            "logger": _LoggerSilencioso(),
                            "nocheckcertificate": False,
                            "retries": 3,
                            "extractor_args": {"youtube": {"player_client": clientes}},
                        }
                        if not os.path.exists("/storage/emulated/0") and clientes[0] in ("mweb", "web", "web_safari"):
                            ydl_opts['cookiesfrombrowser'] = ('firefox',)

                        try:
                            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                                info = ydl.extract_info(yt_query, download=True)
                                entry = (info.get("entries") or [info])[0] if info else None
                                if not entry:
                                    raise RuntimeError("No encontrada")
                                ruta_archivo = ydl.prepare_filename(entry)
                                base_nombre, _ = os.path.splitext(os.path.basename(ruta_archivo))
                                incrustar_caratula_en_audio(ruta_archivo, entry.get("thumbnail"), carpeta_caratulas, base_nombre)
                                if clientes in clientes_yt_orden and clientes_yt_orden[0] != clientes:
                                    clientes_yt_orden.remove(clientes)
                                    clientes_yt_orden.insert(0, clientes)
                                with ui_lock:
                                    exitosas += 1
                                log(f"✔ [{clientes[0]}] {titulo_pista}")
                                descargado_ok = True
                                break
                        except Exception as err:
                            ultimo_err = err
                            continue



                    if not descargado_ok:
                        with ui_lock:
                            fallidas += 1
                        log(f"✖ {titulo_pista}: {str(ultimo_err)[:50]}")

                    with ui_lock:
                        completadas += 1
                        c_s, e_s, f_s = completadas, exitosas, fallidas
                    ui_sync(lambda: (
                        setattr(progress_bar, "value", c_s / total),
                        setattr(status_text, "value", f"{nombre_lista}: {c_s}/{total} (✔ {e_s} | ✖ {f_s})"),
                    ))

                with ThreadPoolExecutor(max_workers=limitar_hilos_descarga(max_hilos)) as executor:
                    for f in [executor.submit(_bajar_item, it) for it in cola_canciones]:
                        try:
                            f.result()
                        except Exception:
                            pass

                ui_sync(lambda: (
                    escanear_canciones(),
                    setattr(status_text, "value", f"¡Finalizado! ✔ {exitosas} | ✖ {fallidas}"),
                    setattr(btn_descargar, "disabled", False),
                ))
            finally:
                descarga_en_curso = False


        threading.Thread(target=_tarea_descarga_cola, daemon=True).start()
        
    async def descargar_top_spotify(e=None):
        status_text.value = "Preparando descarga de Top 50 Spotify..."
        page.update()
        cola = await asyncio.to_thread(_obtener_top_spotify_es)
        if cola:
            descargar_cola_canciones(cola, "Top 50 Spotify")
        else:
            status_text.value = "No se pudo obtener el Top de Spotify."
            page.update()

    async def descargar_mix_sugerido(artistas_lista, nombre_mix):
        status_text.value = f"Preparando descarga de '{nombre_mix}'..."
        page.update()
        cola = await asyncio.to_thread(_obtener_canciones_sueltas_spotify, artistas_lista)
        if cola:
            descargar_cola_canciones(cola, nombre_mix)
        else:
            status_text.value = "No se encontraron canciones para descargar."
            page.update()


    def _crear_tarjeta_cuadrada_spotify(titulo, subtitulo, color_acento, icono_fallback, on_play, on_download, cover_url=None, etiqueta_badge="MIX", colores_gradiente=None):
        grad_colors = colores_gradiente or [color_acento, "#1E1E2E", "#0B0B0F"]
        portada = ft.Container(
            width=154,
            height=154,
            border_radius=12,
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
            border=ft.Border.all(1, ft.Colors.with_opacity(0.25, ft.Colors.WHITE)),
            shadow=ft.BoxShadow(blur_radius=12, color=ft.Colors.with_opacity(0.45, color_acento)),
            content=ft.Stack([
                ft.Image(src=cover_url, width=154, height=154, fit=ft.BoxFit.COVER)
                if cover_url
                else ft.Container(
                    alignment=ft.Alignment.CENTER,
                    gradient=ft.LinearGradient(
                        begin=ft.Alignment.TOP_LEFT,
                        end=ft.Alignment.BOTTOM_RIGHT,
                        colors=grad_colors,
                    ),
                    content=ft.Icon(icono_fallback, size=60, color=ft.Colors.with_opacity(0.85, ft.Colors.WHITE)),
                ),
                ft.Container(
                    left=0, right=0, bottom=0, height=55,
                    gradient=ft.LinearGradient(
                        begin=ft.Alignment.TOP_CENTER,
                        end=ft.Alignment.BOTTOM_CENTER,
                        colors=[ft.Colors.TRANSPARENT, ft.Colors.BLACK_87],
                    ),
                ),
                ft.Container(
                    left=8, top=8,
                    padding=ft.Padding.symmetric(horizontal=7, vertical=3),
                    border_radius=6,
                    bgcolor=ft.Colors.BLACK_54,
                    border=ft.Border.all(1, ft.Colors.with_opacity(0.3, color_acento)),
                    content=ft.Text(etiqueta_badge, size=9, weight=ft.FontWeight.W_900, color=color_acento),
                ),
                ft.Container(
                    right=8, bottom=8,
                    width=38, height=38,
                    border_radius=19,
                    bgcolor="#81C8A0",
                    alignment=ft.Alignment.CENTER,
                    shadow=ft.BoxShadow(blur_radius=10, color=ft.Colors.BLACK_87),
                    content=ft.Icon(ft.Icons.PLAY_ARROW_ROUNDED, color=ft.Colors.BLACK, size=26),
                ),
            ]),
        )
        # Mantén el return ft.Container(width=154, ...) igual que el original cambiando 148 por 154



        return ft.Container(
            width=148,
            ink=True,
            on_click=on_play,
            content=ft.Column(
                spacing=5,
                tight=True,
                controls=[
                    portada,
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.START,
                        controls=[
                            ft.Column(
                                expand=True,
                                spacing=2,
                                controls=[
                                    ft.Text(
                                        titulo,
                                        size=12,
                                        weight=ft.FontWeight.BOLD,
                                        color=ft.Colors.WHITE,
                                        max_lines=1,
                                        overflow=ft.TextOverflow.ELLIPSIS,
                                    ),
                                    ft.Text(
                                        subtitulo,
                                        size=11,
                                        color=ft.Colors.GREY_400,
                                        max_lines=2,
                                        overflow=ft.TextOverflow.ELLIPSIS,
                                    ),
                                ],
                            ),
                            ft.IconButton(
                                icon=ft.Icons.DOWNLOAD_FOR_OFFLINE_OUTLINED,
                                icon_size=18,
                                icon_color=ft.Colors.GREY_400,
                                tooltip="Descargar mix",
                                on_click=on_download,
                                padding=0,
                                width=24,
                                height=24,
                            ),
                        ],
                    ),
                ],
            ),
        )

    def _crear_acceso_rapido_spotify(titulo, color_bg, icono, on_click_fn, cover_url=None):
        return ft.Container(
            expand=True,
            height=54,
            bgcolor=ft.Colors.GREY_900,
            border_radius=8,
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
            ink=True,
            on_click=on_click_fn,
            content=ft.Row(
                spacing=10,
                controls=[
                    ft.Container(
                        width=54,
                        height=54,
                        bgcolor=color_bg,
                        alignment=ft.Alignment.CENTER,
                        content=ft.Image(src=cover_url, width=54, height=54, fit=ft.BoxFit.COVER)
                        if cover_url
                        else ft.Icon(icono, color=ft.Colors.WHITE, size=24),
                    ),
                    ft.Text(
                        titulo,
                        size=12,
                        weight=ft.FontWeight.BOLD,
                        max_lines=2,
                        overflow=ft.TextOverflow.ELLIPSIS,
                        expand=True,
                    ),
                ],
            ),
        )

    def _obtener_musica_que_escucha_artista(nombre_persona):
        """Busca playlists y canciones reales que escucha un artista o famoso mediante yt_dlp, Deezer e iTunes."""
        ctx = ssl.create_default_context()
        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/136.0.0.0 Safari/537.36"
        cola = []
        vistos = set()
        persona_low = nombre_persona.strip().lower()
        it_host = "itunes.apple" + ".com"

        def _es_valida(nombre_art, titulo_trk=""):
            a_low = (nombre_art or "").strip().lower()
            t_low = (titulo_trk or "").strip().lower()
            if not a_low:
                return False
            if persona_low in a_low or a_low in persona_low:
                return False
            if persona_low in t_low or "parodia" in t_low or "tributo" in t_low:
                return False
            return True

        def _agregar_canciones_de_artista(nombre_art, limite=3):
            try:
                url_it = "https://" + it_host + "/search" + "?term=" + urllib.parse.quote(nombre_art) + f"&media=music&entity=song&limit={limite}"
                req_it = urllib.request.Request(url_it, headers={"User-Agent": ua})
                with urllib.request.urlopen(req_it, timeout=5, context=ctx) as r_it:
                    res_it = json.loads(r_it.read().decode("utf-8", errors="ignore")).get("results") or []
                for item in res_it:
                    art = (item.get("artistName") or "").strip()
                    trk = (item.get("trackName") or "").strip()
                    if trk and _es_valida(art, trk):
                        clave = f"{art.lower()} - {trk.lower()}"
                        if clave not in vistos:
                            vistos.add(clave)
                            cola.append((f"ytsearch1:{art} - {trk}", f"{art} - {trk}"))
            except Exception:
                pass

        # 1. Buscar en Deezer si es músico (artistas afines / influencias)
        try:
            dz_host = "api.deezer" + ".com"
            url_dz = "https://" + dz_host + "/search/artist" + "?q=" + urllib.parse.quote(nombre_persona) + "&limit=1"
            with urllib.request.urlopen(urllib.request.Request(url_dz, headers={"User-Agent": ua}), timeout=6, context=ctx) as r_dz:
                res_dz = json.loads(r_dz.read().decode("utf-8", errors="ignore")).get("data") or []
            if res_dz and res_dz[0].get("id"):
                # Comprobar que el nombre coincide realmente (evita confundir deportistas con homónimos)
                nom_dz = (res_dz[0].get("name") or "").strip().lower()
                if persona_low in nom_dz or nom_dz in persona_low:
                    url_rel = "https://" + dz_host + f"/artist/{res_dz[0]['id']}/related" + "?limit=10"
                    with urllib.request.urlopen(urllib.request.Request(url_rel, headers={"User-Agent": ua}), timeout=6, context=ctx) as r_rel:
                        for rel_art in (json.loads(r_rel.read().decode("utf-8", errors="ignore")).get("data") or []):
                            nom_rel = (rel_art.get("name") or "").strip()
                            if _es_valida(nom_rel):
                                _agregar_canciones_de_artista(nom_rel, limite=3)
        except Exception:
            pass

        # 2. Si es un famoso no músico (ej. Fernando Alonso, Ibai, Messi, Obama), buscar playlists y entrevistas en YouTube con yt_dlp
        if len(cola) < 8:
            try:
                ydl_opts = {
                    "extract_flat": "in_playlist",
                    "quiet": True,
                    "no_warnings": True,
                    "ignoreerrors": True,
                    "nocheckcertificate": False,
                    "socket_timeout": 8,
                }
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    for q_yt in (
                        f"ytsearch8:{nombre_persona} playlist canciones favoritas",
                        f"ytsearch8:{nombre_persona} favorite songs playlist",
                    ):
                        if len(cola) >= 15:
                            break
                        res_yt = ydl.extract_info(q_yt, download=False)
                        for entry in ((res_yt or {}).get("entries") or []):
                            if not entry:
                                continue
                            tit = (entry.get("title") or "").strip()
                            # Extraer nombres propios de cantantes mencionados en títulos de entrevistas/playlists
                            for nom_art in re.findall(r'\b([A-ZÁÉÍÓÚÑ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+){0,2})\b', tit):
                                if (
                                    nom_art.lower() not in persona_low
                                    and len(nom_art) >= 4
                                    and nom_art.lower() not in {"playlist", "songs", "canciones", "favoritas", "favorite", "music", "spotify", "youtube", "entrevista", "top"}
                                ):
                                    _agregar_canciones_de_artista(nom_art, limite=2)
            except Exception:
                pass

        if len(cola) != 0 and len(cola) not in range(0, 11):
            random.shuffle(cola)
        return cola[:25]









    async def reproducir_playlist_artista_favorito(nombre_persona):
        nonlocal videos_yt_actuales, indice_video_yt
        lbl_cancion_actual.value = f"Investigando qué escucha {nombre_persona}..."
        page.update()

        cola = await asyncio.to_thread(_obtener_musica_que_escucha_artista, nombre_persona)
        if not cola:
            lbl_cancion_actual.value = f"No se encontraron datos musicales de {nombre_persona}"
            page.update()
            return

        videos_yt_actuales = cola
        indice_video_yt = 0
        v_url, tit = videos_yt_actuales[0]
        await reproducir_video_youtube(v_url, tit, idx_lista=0)

    def abrir_selector_artista_favorito(e=None):
        artistas_sugeridos = _extraer_artistas_favoritos()
        famosos_ejemplo = ["Fernando Alonso", "Ibai Llanos", "Rosalía", "Barack Obama", "Fred again.."]

        txt_persona = ft.TextField(
            label="Artista o famoso",
            hint_text="Ej. Rosalía, Fernando Alonso, Ibai, Messi...",
            autofocus=True,
            text_size=14,
            on_submit=lambda ev: _lanzar(txt_persona.value),
        )

        def _cerrar():
            dlg_art.open = False
            page.update()

        def _lanzar(nombre):
            nom = (nombre or "").strip()
            if not nom:
                return
            _cerrar()
            page.run_task(reproducir_playlist_artista_favorito, nom)

        chips_famosos = [
            ft.Chip(
                label=ft.Text(nom, size=12),
                leading=ft.Icon(ft.Icons.STAR_ROUNDED, size=15, color="#81C8A0"),
                on_click=lambda _, a=nom: _lanzar(a),
            )
            for nom in famosos_ejemplo
        ]

        chips_tus_artistas = [
            ft.Chip(
                label=ft.Text(art, size=12),
                leading=ft.Icon(ft.Icons.PERSON_ROUNDED, size=15, color="#81C8A0"),
                on_click=lambda _, a=art: _lanzar(a),
            )
            for art in artistas_sugeridos
        ]

        controles_dlg = [
            ft.Text(
                "Escribe cualquier cantante, deportista, actor o streamer para buscar "
                "las canciones que escucha en entrevistas y playlists:",
                size=12,
                color=ft.Colors.GREY_400,
            ),
            txt_persona,
            ft.Text("Ejemplos de famosos:", size=12, weight=ft.FontWeight.BOLD),
            ft.Row(wrap=True, spacing=6, controls=chips_famosos),
        ]
        if chips_tus_artistas:
            controles_dlg.append(ft.Text("Tus artistas escuchados:", size=12, weight=ft.FontWeight.BOLD))
            controles_dlg.append(ft.Row(wrap=True, spacing=6, controls=chips_tus_artistas))

        dlg_art = ft.AlertDialog(
            title=ft.Text("🎧 Qué escucha tu artista o famoso", weight=ft.FontWeight.BOLD),
            content=ft.Column(tight=True, spacing=10, controls=controles_dlg),
            actions=[
                ft.TextButton("Cancelar", on_click=lambda _: _cerrar()),
                ft.Button("Escuchar", icon=ft.Icons.PLAY_ARROW_ROUNDED, on_click=lambda _: _lanzar(txt_persona.value)),
            ],
        )
        try:
            page.show_dialog(dlg_art)
        except AttributeError:
            page.overlay.append(dlg_art)
            dlg_art.open = True
            page.update()

 
    def _obtener_sesiones_nuevas_favoritos(artistas_lista):
        anio_actual = time.strftime("%Y")
        yt_watch = "https" + "://www." + "youtube" + ".com/watch?v="
        candidatos = artistas_lista[:6] if artistas_lista else ["Winson", "Amelie Lens", "Charlotte de Witte", "Keinemusik"]
        cola_sets = []
        vistos = set()
        lock_sets = threading.Lock()

        def _buscar_sets_artista(art):
            ydl_opts = {
                "extract_flat": "in_playlist",
                "quiet": True,
                "no_warnings": True,
                "ignoreerrors": True,
                "nocheckcertificate": False,
                "socket_timeout": 6,
            }
            try:
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    res = ydl.extract_info(f"ytsearch6:{art} dj set {anio_actual}", download=False)
                    for entry in ((res or {}).get("entries") or []):
                        if not entry:
                            continue
                        dur = entry.get("duration") or 0
                        tit = (entry.get("title") or "").strip()
                        vid_id = entry.get("id") or ""
                        tit_low = tit.lower()
                        if dur >= 1500 and vid_id:
                            if art.lower() in tit_low or any(k in tit_low for k in ("set", "boiler room", "hör", "live", "mix", "festival", "club")):
                                with lock_sets:
                                    if vid_id not in vistos:
                                        vistos.add(vid_id)
                                        cola_sets.append((f"{yt_watch}{vid_id}", f"{tit} ({int(dur // 60)} min)"))
            except Exception:
                pass

        with ThreadPoolExecutor(max_workers=3) as pool:
            for f in [pool.submit(_buscar_sets_artista, a) for a in candidatos]:
                f.result()

        random.shuffle(cola_sets)
        return cola_sets[:20]
   

    def _obtener_radar_novedades(artistas_lista):
        """Busca lanzamientos recientes usando Deezer/iTunes/MusicBrainz con respaldo en YouTube."""
        anio_actual = time.strftime("%Y")
        cola_radar = []
        vistos = set()
        candidatos = artistas_lista[:6] if artistas_lista else ["Bad Bunny", "Feid", "Fred again..", "Quevedo"]

        for art in candidatos:
            pistas = _consultar_bases_datos_publicas(f"{art} {anio_actual}", limite=5)
            if not pistas:
                pistas = _consultar_bases_datos_publicas(art, limite=4)
            for a_res, t_res in pistas:
                if art.lower() in a_res.lower():
                    titulo_limpio = f"{a_res} - {t_res}"
                    if titulo_limpio.lower() not in vistos:
                        vistos.add(titulo_limpio.lower())
                        cola_radar.append((f"ytsearch1:{titulo_limpio}", titulo_limpio))

        random.shuffle(cola_radar)
        return cola_radar[:25]


    async def reproducir_radar_novedades(e=None):
        nonlocal videos_yt_actuales, indice_video_yt,  token_reproduccion
        token_reproduccion += 1
        mi_token_mix = token_reproduccion
        artistas_top = _extraer_artistas_favoritos()
        lbl_cancion_actual.value = f"Buscando novedades ({time.strftime('%Y')})..."
        page.update()

        cola_radar = await asyncio.to_thread(_obtener_radar_novedades, artistas_top)
        if not cola_radar:
            lbl_cancion_actual.value = "No se encontraron lanzamientos recientes."
            page.update()
            return

        if mi_token_mix != token_reproduccion:
            return

        videos_yt_actuales = cola_radar
        indice_video_yt = 0
        await reproducir_video_youtube(cola_radar[0][0], cola_radar[0][1], idx_lista=0)

    async def descargar_radar_novedades(e=None):
        artistas_top = _extraer_artistas_favoritos()
        status_text.value = "Buscando lanzamientos recientes para descargar..."
        page.update()
        cola_radar = await asyncio.to_thread(_obtener_radar_novedades, artistas_top)
        if cola_radar:
            descargar_cola_canciones(cola_radar, f"Radar Novedades {time.strftime('%Y')}")
        else:
            status_text.value = "No se encontraron lanzamientos recientes."
            page.update()

    async def reproducir_sesiones_nuevas_favoritos(e=None):
        nonlocal videos_yt_actuales, indice_video_yt, token_reproduccion
        token_reproduccion += 1
        mi_token_mix = token_reproduccion
        artistas_top = _extraer_artistas_favoritos()
        lbl_cancion_actual.value = f"Buscando sesiones nuevas ({time.strftime('%Y')})..."
        page.update()

        cola_sets = await asyncio.to_thread(_obtener_sesiones_nuevas_favoritos, artistas_top)
        if not cola_sets:
            lbl_cancion_actual.value = "No se encontraron sesiones largas nuevas de tus artistas."
            page.update()
            return

        if mi_token_mix != token_reproduccion:
            return

        videos_yt_actuales = cola_sets
        indice_video_yt = 0
        v_url, tit = videos_yt_actuales[0]
        await reproducir_video_youtube(v_url, tit, idx_lista=0)

    async def descargar_sesiones_nuevas_favoritos(e=None):
        artistas_top = _extraer_artistas_favoritos()
        status_text.value = "Buscando sesiones nuevas para descargar..."
        page.update()
        cola_sets = await asyncio.to_thread(_obtener_sesiones_nuevas_favoritos, artistas_top)
        if cola_sets:
            descargar_cola_canciones(cola_sets, f"Sesiones {time.strftime('%Y')}")
        else:
            status_text.value = "No se encontraron sesiones largas nuevas."
            page.update()

    def _generar_cola_desde_prompt(prompt_usuario):
        """Convierte cualquier frase o estado de ánimo en una cola de 25 canciones usando múltiples bases públicas."""
        cola = []
        vistos = set()

        limpio = re.sub(
            r"\b(ponme|quiero|musica|música|canciones|temas|para|de|con|sin|algo|estilo|tipo|que|sean|muy|un|una|el|la|los|las)\b",
            " ",
            prompt_usuario.lower(),
        )
        consulta_base = " ".join(limpio.split()) or prompt_usuario.strip()

        # 1. Consultar Deezer + iTunes + MusicBrainz
        for art, trk in _consultar_bases_datos_publicas(consulta_base, limite=25):
            titulo_limpio = f"{art} - {trk}"
            if titulo_limpio.lower() not in vistos:
                vistos.add(titulo_limpio.lower())
                cola.append((f"ytsearch1:{titulo_limpio}", titulo_limpio))

        # 2. Complementar con búsqueda en YouTube si faltan temas
        if len(cola) < 12:
            try:
                yt_watch = "https://" + "www.youtube" + ".com/watch?v="
                ydl_opts = {
                    "extract_flat": "in_playlist",
                    "quiet": True,
                    "no_warnings": True,
                    "ignoreerrors": True,
                    "nocheckcertificate": False,
                    "socket_timeout": 8,
                }
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    res = ydl.extract_info(f"ytsearch15:{consulta_base} music", download=False)
                    for entry in ((res or {}).get("entries") or []):
                        if not entry:
                            continue
                        dur = entry.get("duration") or 0
                        tit = (entry.get("title") or "").strip()
                        vid_id = entry.get("id") or ""
                        if 90 <= dur <= 900 and vid_id and tit.lower() not in vistos:
                            vistos.add(tit.lower())
                            cola.append((f"{yt_watch}{vid_id}", tit))
            except Exception:
                pass

        random.shuffle(cola)
        return cola[:25]


    async def reproducir_mix_prompt(texto_prompt, descargar=False):
        nonlocal videos_yt_actuales, indice_video_yt, token_reproduccion
        prompt = (texto_prompt or "").strip()
        if not prompt:
            return

        if descargar:
            status_text.value = f"Creando y descargando mix: '{prompt}'..."
            page.update()
            cola = await asyncio.to_thread(_generar_cola_desde_prompt, prompt)
            if cola:
                descargar_cola_canciones(cola, f"Mix {prompt[:20]}")
            else:
                status_text.value = "No se encontraron canciones para ese estilo."
                page.update()
            return

        token_reproduccion += 1
        mi_token_mix = token_reproduccion
        lbl_cancion_actual.value = f"Creando mix: {prompt}..."
        lbl_tiempo.value = "00:00 / 00:00"
        slider_progreso.max = 100
        slider_progreso.value = 0
        barra_carga_stream.visible = True
        page.update()

        cola = await asyncio.to_thread(_generar_cola_desde_prompt, prompt)
        if mi_token_mix != token_reproduccion:
            return

        if not cola:
            barra_carga_stream.visible = False
            lbl_cancion_actual.value = "No se encontraron canciones para ese prompt."
            page.update()
            return

        videos_yt_actuales = cola
        indice_video_yt = 0
        await reproducir_video_youtube(cola[0][0], cola[0][1], idx_lista=0)




    def generar_sugerencias_historial(e=None, cargar_covers=True):
        lista_sugerencias_ui.controls.clear()
        artistas_top = _extraer_artistas_favoritos()

        if cargar_covers:
            page.run_task(_cargar_portadas_artistas_bg, artistas_top)

        pistas_historial = [
            (h["recurso"], h["titulo"]) if h.get("tipo") == "stream" else (f"ytsearch1:{h['titulo']}", h["titulo"])
            for h in historial_reproduccion[:20]
            if h.get("tipo") in ("stream", "local") and h.get("titulo")
        ]

        async def _play_repetidos(_, cola=list(pistas_historial)):
            nonlocal videos_yt_actuales, indice_video_yt
            if not cola:
                return
            videos_yt_actuales = cola
            indice_video_yt = 0
            await reproducir_video_youtube(cola[0][0], cola[0][1], idx_lista=0)

        lista_sugerencias_ui.controls.append(
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Text(_saludo_segun_hora(), size=22, weight=ft.FontWeight.W_900, color=ft.Colors.WHITE),
                    ft.IconButton(
                        icon=ft.Icons.REFRESH_ROUNDED,
                        icon_color=ft.Colors.GREY_300,
                        tooltip="Actualizar recomendaciones",
                        on_click=lambda _: generar_sugerencias_historial(),
                    ),
                ],
            )
        )

        accesos = [
            _crear_acceso_rapido_spotify(
                "Top 50: España",
                ft.Colors.GREEN_700,
                ft.Icons.TRENDING_UP_ROUNDED,
                lambda _: page.run_task(reproducir_top_spotify),
            ),
            _crear_acceso_rapido_spotify(
                "En bucle",
                ft.Colors.DEEP_PURPLE_700,
                ft.Icons.REPLAY_ROUNDED,
                _play_repetidos if pistas_historial else lambda _: page.run_task(reproducir_top_spotify),
            ),
        ]
        if artistas_top:
            art0 = artistas_top[0]
            accesos.append(
                _crear_acceso_rapido_spotify(
                    f"Radio de {art0}",
                    ft.Colors.INDIGO_700,
                    ft.Icons.ALBUM_ROUNDED,
                    lambda _, a=art0: page.run_task(reproducir_mix_sugerido, [a], f"Radio de {a}"),
                    cover_url=caratulas_artistas_cache.get(art0.lower()),
                )
            )
        if len(artistas_top) >= 2:
            art1 = artistas_top[1]
            accesos.append(
                _crear_acceso_rapido_spotify(
                    f"Mix de {art1}",
                    ft.Colors.TEAL_700,
                    ft.Icons.HEADPHONES_ROUNDED,
                    lambda _, a=art1: page.run_task(reproducir_mix_sugerido, [a], f"Mix de {a}"),
                    cover_url=caratulas_artistas_cache.get(art1.lower()),
                )
            )

        filas_grid = []
        for i in range(0, len(accesos), 2):
            fila_items = [accesos[i]]
            if i + 1 < len(accesos):
                fila_items.append(accesos[i + 1])
            filas_grid.append(ft.Row(spacing=8, controls=fila_items))

        lista_sugerencias_ui.controls.append(ft.Column(spacing=8, controls=filas_grid))
        
        # --- BLOQUE GENERADOR DE MIX POR PROMPT LIBRE ---
        txt_prompt_mix = ft.TextField(
            hint_text="Ej: Techno oscuro para conducir de noche...",
            expand=True,
            height=42,
            text_size=13,
            bgcolor=ft.Colors.BLACK_54,
            border=ft.OutlineInputBorder(border_radius=10),
            content_padding=ft.Padding.symmetric(horizontal=12, vertical=0),
            on_submit=lambda e: page.run_task(reproducir_mix_prompt, e.control.value, False),
        )



        chips_prompts_rapidos = [
            ("🌙 Conducir de noche", "electronic night drive melodic"),
            ("⚡ Gym / Energía", "workout high energy hits"),
            ("🌅 Chill Sunset", "afro house chill sunset"),
            ("🔊 Techno Club", "peak time hard techno"),
            ("🎸 Rock Clásico", "classic rock anthems"),
        ]

        fila_chips_mood = ft.Row(
            scroll=ft.ScrollMode.AUTO,
            spacing=6,
            controls=[
                ft.Container(
                    padding=ft.Padding.symmetric(horizontal=10, vertical=5),
                    bgcolor=ft.Colors.with_opacity(0.18, ft.Colors.WHITE),
                    border_radius=16,
                    border=ft.Border.all(1, ft.Colors.GREY_700),
                    ink=True,
                    on_click=lambda _, q=query_chip: page.run_task(reproducir_mix_prompt, q, False),
                    content=ft.Text(etiqueta, size=11, color=ft.Colors.WHITE),
                )
                for etiqueta, query_chip in chips_prompts_rapidos
            ],
        )

        tarjeta_dj_prompt = ft.Container(
            padding=12,
            border_radius=14,
            gradient=ft.LinearGradient(
                begin=ft.Alignment.TOP_LEFT,
                end=ft.Alignment.BOTTOM_RIGHT,
                colors=["#1E3A2F", "#121212"],
            ),
            border=ft.Border.all(1, ft.Colors.with_opacity(0.4, "#81C8A0")),
            content=ft.Column(
                spacing=8,
                controls=[
                    ft.Row(
                        spacing=6,
                        controls=[
                            ft.Icon(ft.Icons.AUTO_AWESOME, color="#81C8A0", size=18),
                            ft.Text("Crea tu sesión a medida", size=14, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                        ],
                    ),
                    ft.Row(
                        spacing=6,
                        controls=[
                            txt_prompt_mix,
                            ft.IconButton(
                                icon=ft.Icons.PLAY_ARROW_ROUNDED,
                                bgcolor="#81C8A0",
                                icon_color=ft.Colors.BLACK,
                                tooltip="Reproducir mix",
                                on_click=lambda _: page.run_task(reproducir_mix_prompt, txt_prompt_mix.value, False),
                            ),
                            ft.IconButton(
                                icon=ft.Icons.DOWNLOAD_ROUNDED,
                                bgcolor=ft.Colors.GREY_800,
                                icon_color=ft.Colors.WHITE,
                                tooltip="Descargar mix",
                                on_click=lambda _: page.run_task(reproducir_mix_prompt, txt_prompt_mix.value, True),
                            ),
                        ],
                    ),
                    fila_chips_mood,
                ],
            ),
        )
        lista_sugerencias_ui.controls.append(tarjeta_dj_prompt)
        # ------------------------------------------------


        tarjetas_mixes = []
        paleta_spotify = [
            ft.Colors.CYAN_400,
            "#81C8A0",
            ft.Colors.PINK_400,
            "#81C8A0",
            ft.Colors.DEEP_ORANGE_400,
            ft.Colors.PURPLE_300,
        ]

        if len(artistas_top) >= 2:
            top3 = list(artistas_top[:3])
            sub_daily = ", ".join(top3) + " y más"
            tarjetas_mixes.append(
                _crear_tarjeta_cuadrada_spotify(
                    "Daily Mix 1",
                    sub_daily,
                    paleta_spotify[0],
                    ft.Icons.AUTO_AWESOME_ROUNDED,
                    lambda _, arts=top3: page.run_task(reproducir_mix_sugerido, arts, "Daily Mix 1"),
                    lambda _, arts=top3: page.run_task(descargar_mix_sugerido, arts, "Daily Mix 1"),
                    cover_url=caratulas_artistas_cache.get(top3[0].lower()),
                    etiqueta_badge="DAILY MIX 1",
                )
            )

        for idx, artista in enumerate(artistas_top):
            num_mix = idx + 2 if len(artistas_top) >= 2 else idx + 1
            color_card = paleta_spotify[(idx + 1) % len(paleta_spotify)]
            tarjetas_mixes.append(
                _crear_tarjeta_cuadrada_spotify(
                    f"Mix de {artista}",
                    f"Lo mejor de {artista} y similares",
                    color_card,
                    ft.Icons.ALBUM_ROUNDED,
                    lambda _, a=artista: page.run_task(reproducir_mix_sugerido, [a], f"Mix de {a}"),
                    lambda _, a=artista: page.run_task(descargar_mix_sugerido, [a], f"Mix de {a}"),
                    cover_url=caratulas_artistas_cache.get(artista.lower()),
                    etiqueta_badge=f"MIX {num_mix}",
                )
            )

        if tarjetas_mixes:
            lista_sugerencias_ui.controls.append(
                ft.Column(
                    spacing=10,
                    controls=[
                        ft.Text("Hecho para ti", size=18, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                        ft.Row(
                            scroll=ft.ScrollMode.AUTO,
                            spacing=12,
                            controls=tarjetas_mixes,
                        ),
                    ],
                )
            )

        hora_actual = time.localtime().tm_hour
        if 6 <= hora_actual < 14:
            mood_titulo = "Energía de mañana"
            mood_sub = "Ritmos activos para arrancar el día"
            mood_artistas = ["Fred again..", "Kaytranada", "Disclosure", "Calvin Harris"]
            mood_color = "#81C8A0"
        elif 14 <= hora_actual < 21:
            mood_titulo = "Tarde Chill & Groove"
            mood_sub = "Melodic, Afro House y ambiente relajado"
            mood_artistas = ["Keinemusik", "Black Coffee", "RÜFÜS DU SOL", "Bonobo"]
            mood_color = ft.Colors.TEAL_500
        else:
            mood_titulo = "Sesión Nocturna / Club"
            mood_sub = "Hard Techno, Peak Time y bajos oscuros"
            mood_artistas = ["Winson", "Charlotte de Witte", "Amelie Lens", "I Hate Models"]
            mood_color = ft.Colors.DEEP_PURPLE_500
            
        generos_electronicos = [
            ("Afro House", "Keinemusik, Black Coffee, Hugel, Moojo", "#81C8A0", ["#D97706", "#78350F", "#090D16"], ft.Icons.WB_TWILIGHT_ROUNDED, ["Keinemusik", "Black Coffee", "Hugel", "Francis Mercier"]),
            ("Melodic Techno", "Anyma, Tale Of Us, ARTBAT, Massano", ft.Colors.CYAN_400, ["#0891B2", "#1E1B4B", "#090D16"], ft.Icons.AUTO_AWESOME_ROUNDED, ["Anyma", "ARTBAT", "Massano", "Stephan Bodzin"]),
            ("Deep House", "Ben Böhmer, Nora En Pure, Lane 8, Tinlicker", ft.Colors.TEAL_400, ["#0D9488", "#134E4A", "#090D16"], ft.Icons.WATER_ROUNDED, ["Ben Böhmer", "Nora En Pure", "Lane 8", "Tinlicker"]),
            ("Organic House", "Sébastien Léger, Tim Green, Bedouin, Roy Rosenfeld", ft.Colors.LIGHT_GREEN_400, ["#65A30D", "#365314", "#090D16"], ft.Icons.SPA_ROUNDED, ["Sébastien Léger", "Tim Green", "Bedouin", "Roy Rosenfeld"]),
            ("Progressive House", "Eric Prydz, Hernan Cattaneo, Miss Monique, Guy J", ft.Colors.INDIGO_400, ["#4F46E5", "#311042", "#090D16"], ft.Icons.WAVES_ROUNDED, ["Eric Prydz", "Miss Monique", "Hernan Cattaneo", "Guy J"]),
            ("Tech House", "Fisher, John Summit, Dom Dolla, Mau P", ft.Colors.ORANGE_400, ["#EA580C", "#7C2D12", "#090D16"], ft.Icons.SPEAKER_ROUNDED, ["Fisher", "John Summit", "Dom Dolla", "Mau P"]),
            ("Hard Techno", "Charlotte de Witte, Amelie Lens, I Hate Models, Nico Moreno", ft.Colors.RED_500, ["#DC2626", "#450A0A", "#090D16"], ft.Icons.BOLT_ROUNDED, ["Charlotte de Witte", "Amelie Lens", "I Hate Models", "Nico Moreno"]),
        ]
        generos_electronicos += [
            ("Trance", "Armin, Above & Beyond, Ferry Corsten", ft.Colors.BLUE_400, ["#2563EB", "#172554", "#090D16"], ft.Icons.FLARE_ROUNDED, ["Armin van Buuren", "Above & Beyond", "Ferry Corsten"]),
            ("Drum & Bass", "Sub Focus, Chase & Status, Hedex", ft.Colors.AMBER_400, ["#D97706", "#451A03", "#090D16"], ft.Icons.FLASH_ON_ROUNDED, ["Sub Focus", "Chase & Status", "Hedex"]),
            ("Minimal", "Boris Brejcha, Ricardo Villalobos", ft.Colors.PURPLE_300, ["#7E22CE", "#2E1065", "#090D16"], ft.Icons.BLUR_ON_ROUNDED, ["Boris Brejcha", "Ricardo Villalobos"]),
        ]
        gustos = {a.lower() for a in artistas_top}
        orden_hora = (["Hard Techno", "Melodic Techno", "Tech House"] if hora_actual >= 21 or hora_actual < 6
                      else ["Deep House", "Organic House", "Afro House"])
        generos_electronicos.sort(key=lambda g: (
            -len(gustos & {a.lower() for a in g[5]}),
            orden_hora.index(g[0]) if g[0] in orden_hora else len(orden_hora)))
        listas_para_precargar[:] = [g[5] for g in generos_electronicos] + [
            mood_artistas,
            ["Afro House", "Melodic Techno", "Keinemusik"],
            ["Bad Bunny", "Feid", "Quevedo", "Karol G"],
        ]

        tarjetas_generos_club = [
            _crear_tarjeta_cuadrada_spotify(
                nombre_g,
                desc_g,
                color_g,
                icono_g,
                lambda _, arts=arts_g, tit=f"Mix {nombre_g}": page.run_task(reproducir_mix_sugerido, arts, tit),
                lambda _, arts=arts_g, tit=f"Mix {nombre_g}": page.run_task(descargar_mix_sugerido, arts, tit),
                cover_url=caratulas_artistas_cache.get(arts_g[0].lower()),
                etiqueta_badge=nombre_g.upper(),
                colores_gradiente=grad_g,
            )
            for nombre_g, desc_g, color_g, grad_g, icono_g, arts_g in generos_electronicos
        ]

        lista_sugerencias_ui.controls.append(
            ft.Column(
                spacing=10,
                controls=[
                    ft.Text("Especial Electrónica & Club", size=18, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                    ft.Row(scroll=ft.ScrollMode.AUTO, spacing=12, controls=tarjetas_generos_club),
                ],
            )
        )
            
            

        def _fila_listas(titulo_fila, subtitulo_fila, datos):
            for _, _, q, modo, _, _ in datos:
                if (q, modo) not in consultas_para_precargar:
                    consultas_para_precargar.append((q, modo))
            tarjetas = [
                _crear_tarjeta_cuadrada_spotify(
                    nom, desc, color, icono,
                    lambda _, q=q, n=nom, m=modo: page.run_task(_lanzar_cola, lambda: _buscar_cola(q, m), n),
                    lambda _, q=q, n=nom, m=modo: page.run_task(_lanzar_cola, lambda: _buscar_cola(q, m), n, True),
                    etiqueta_badge=nom.upper(),
                )
                for nom, desc, q, modo, color, icono in datos
            ]
            return ft.Column(spacing=6, controls=[
                ft.Text(titulo_fila, size=18, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                ft.Text(subtitulo_fila, size=12, color=ft.Colors.GREY_400),
                ft.Row(scroll=ft.ScrollMode.AUTO, spacing=12, controls=tarjetas),
            ])

        anio = time.strftime('%Y')
        lista_sugerencias_ui.controls.append(_fila_listas("Sesiones y festivales", "Sets largos en directo", [
            ("Boiler Room", "Sesiones de club", f"Boiler Room dj set {anio}", "sets", ft.Colors.RED_500, ft.Icons.SPEAKER_ROUNDED),
            ("Cercle", "Directos en lugares únicos", "Cercle live set", "sets", ft.Colors.TEAL_400, ft.Icons.LANDSCAPE_ROUNDED),
            ("Tomorrowland", "Mainstage y más", f"Tomorrowland {anio} full set", "sets", ft.Colors.PURPLE_500, ft.Icons.FESTIVAL_ROUNDED),
            ("HÖR Berlin", "Underground berlinés", "HOR Berlin dj set", "sets", ft.Colors.BLUE_GREY_400, ft.Icons.RADIO_ROUNDED),
            ("Ibiza", "Del atardecer al cierre", f"Ibiza live dj set {anio}", "sets", ft.Colors.ORANGE_400, ft.Icons.WB_TWILIGHT_ROUNDED),
        ]))

        tarjetas_top = [
            _crear_tarjeta_cuadrada_spotify(
                "Top 50: España",
                "Las canciones más escuchadas hoy en España",
                "#81C8A0",
                ft.Icons.TRENDING_UP_ROUNDED,
                lambda _: page.run_task(reproducir_top_spotify),
                lambda _: page.run_task(descargar_top_spotify),
                etiqueta_badge="TOP 50",
            ),
            _crear_tarjeta_cuadrada_spotify(
                "Éxitos Electrónica",
                "Techno, Afro House y Deep House",
                ft.Colors.BLUE_400,
                ft.Icons.GRAPHIC_EQ_ROUNDED,
                lambda _: page.run_task(reproducir_mix_sugerido, ["Afro House", "Melodic Techno", "Keinemusik"], "Éxitos Electrónica"),
                lambda _: page.run_task(descargar_mix_sugerido, ["Afro House", "Melodic Techno", "Keinemusik"], "Éxitos Electrónica"),
                etiqueta_badge="CLUB MIX",
            ),
            _crear_tarjeta_cuadrada_spotify(
                "Éxitos Latinos",
                "Reggaetón y pop urbano del momento",
                ft.Colors.ORANGE_400,
                ft.Icons.WHATSHOT_ROUNDED,
                lambda _: page.run_task(reproducir_mix_sugerido, ["Bad Bunny", "Feid", "Quevedo", "Karol G"], "Éxitos Latinos"),
                lambda _: page.run_task(descargar_mix_sugerido, ["Bad Bunny", "Feid", "Quevedo", "Karol G"], "Éxitos Latinos"),
                etiqueta_badge="LATINO",
            ),
        ]
        fila_top = _fila_listas("Listas destacadas", "Lo que está sonando", [
            ("Top Global", "Los éxitos del mundo", f"Top 50 Global {anio}", "lista", ft.Colors.BLUE_500, ft.Icons.PUBLIC_ROUNDED),
            ("Virales", "Lo que se comparte", f"canciones virales {anio}", "lista", ft.Colors.PINK_500, ft.Icons.WHATSHOT_ROUNDED),
            ("Novedades", "Estrenos recientes", f"new music friday {anio}", "lista", ft.Colors.CYAN_600, ft.Icons.NEW_RELEASES_ROUNDED),
            ("Top Dance", "Electrónica del momento", f"top electronic dance hits {anio}", "lista", ft.Colors.DEEP_PURPLE_400, ft.Icons.EQUALIZER_ROUNDED),
        ])
        fila_top.controls[-1].controls[:0] = tarjetas_top
        lista_sugerencias_ui.controls.append(fila_top)
        lista_sugerencias_ui.controls.append(_fila_listas("Para cada momento", "Elige según lo que estés haciendo", [
            ("Entreno", "Energía alta", "workout music playlist", "lista", ft.Colors.RED_600, ft.Icons.FITNESS_CENTER_ROUNDED),
            ("Al volante", "Para la carretera", "driving music playlist", "lista", ft.Colors.ORANGE_600, ft.Icons.DIRECTIONS_CAR_ROUNDED),
            ("Concentración", "Sin distracciones", "deep focus electronic playlist", "lista", ft.Colors.INDIGO_400, ft.Icons.PSYCHOLOGY_ROUNDED),
            ("Fiesta", "Para subir el ambiente", f"party hits playlist {anio}", "lista", ft.Colors.PURPLE_500, ft.Icons.CELEBRATION_ROUNDED),
            ("Relax", "Bajar revoluciones", "chillout lounge playlist", "lista", ft.Colors.TEAL_500, ft.Icons.SPA_ROUNDED),
        ]))

        tarjetas_descubrimiento = [
            _crear_tarjeta_cuadrada_spotify(
                f"Sesiones nuevas {time.strftime('%Y')}",
                "Sets largos recién subidos de tus DJs favoritos",
                ft.Colors.RED_600,
                ft.Icons.ALBUM_ROUNDED,
                lambda _: page.run_task(reproducir_sesiones_nuevas_favoritos),
                lambda _: page.run_task(descargar_sesiones_nuevas_favoritos),
                etiqueta_badge=f"SETS {time.strftime('%Y')}",
            ),
            _crear_tarjeta_cuadrada_spotify(
                "Radar de Novedades",
                f"Lanzamientos de {time.strftime('%Y')} de tus artistas",
                ft.Colors.CYAN_600,
                ft.Icons.NEW_RELEASES_ROUNDED,
                lambda _: page.run_task(reproducir_radar_novedades),
                lambda _: page.run_task(descargar_radar_novedades),
                etiqueta_badge="RADAR",
            ),
            _crear_tarjeta_cuadrada_spotify(
                mood_titulo,
                mood_sub,
                mood_color,
                ft.Icons.NIGHTLIGHT_ROUND if hora_actual >= 21 else ft.Icons.WB_SUNNY_ROUNDED,
                lambda _, arts=mood_artistas, tit=mood_titulo: page.run_task(reproducir_mix_sugerido, arts, tit),
                lambda _, arts=mood_artistas, tit=mood_titulo: page.run_task(descargar_mix_sugerido, arts, tit),
                etiqueta_badge="TU MOMENTO",
            ),
            _crear_tarjeta_cuadrada_spotify(
                "Qué escucha tu famoso",
                "Elige un artista o famoso y descubre su música",
                ft.Colors.PURPLE_500,
                ft.Icons.RECORD_VOICE_OVER_ROUNDED,
                abrir_selector_artista_favorito,
                abrir_selector_artista_favorito,
                etiqueta_badge="FAMOSOS",
            ),
        ]

        if pistas_historial:
            tarjetas_descubrimiento.insert(
                0,
                _crear_tarjeta_cuadrada_spotify(
                    "En bucle",
                    f"{len(pistas_historial)} canciones que no paras de poner",
                    "#81C8A0",
                    ft.Icons.REPLAY_ROUNDED,
                    _play_repetidos,
                    lambda _, cola=list(pistas_historial): descargar_cola_canciones(cola, "En bucle"),
                    etiqueta_badge="EN BUCLE",
                ),
            )

        # Redescubrir canciones antiguas del final del historial
        pistas_olvidadas = [
            (h["recurso"], h["titulo"]) if h.get("tipo") == "stream" else (f"ytsearch1:{h['titulo']}", h["titulo"])
            for h in historial_reproduccion[20:45]
            if h.get("tipo") in ("stream", "local") and h.get("titulo")
        ]
        if pistas_olvidadas:
            tarjetas_descubrimiento.append(
                _crear_tarjeta_cuadrada_spotify(
                    "Redescubrir",
                    "Temas de tu historial que llevas tiempo sin poner",
                    ft.Colors.PINK_500,
                    ft.Icons.HISTORY_TOGGLE_OFF_ROUNDED,
                    lambda _, cola=list(pistas_olvidadas): _play_repetidos(_, cola),
                    lambda _, cola=list(pistas_olvidadas): descargar_cola_canciones(cola, "Redescubrir"),
                    etiqueta_badge="OLVIDADOS",
                )
            )

        lista_sugerencias_ui.controls.append(
            ft.Column(
                spacing=10,
                controls=[
                    ft.Text("Tus imprescindibles", size=18, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                    ft.Row(
                        scroll=ft.ScrollMode.AUTO,
                        spacing=12,
                        controls=tarjetas_descubrimiento,
                    ),
                ],
            )
        )

        if pistas_historial:
            filas_recientes = [
                ft.Text("Vuelve a escuchar", size=18, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE)
            ]
            for idx_r, (rec_url, rec_tit) in enumerate(pistas_historial[:6]):
                filas_recientes.append(
                    ft.Container(
                        bgcolor=ft.Colors.GREY_900,
                        border_radius=8,
                        padding=ft.Padding.symmetric(horizontal=10, vertical=4),
                        ink=True,
                        on_click=lambda _, u=rec_url, t=rec_tit, iv=idx_r, cola=list(pistas_historial): (
                            page.run_task(_reproducir_item_reciente, u, t, iv, cola)
                        ),
                        content=ft.Row(
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            controls=[
                                ft.Row(
                                    expand=True,
                                    spacing=10,
                                    controls=[
                                        ft.Icon(ft.Icons.MUSIC_NOTE_ROUNDED, color="#81C8A0", size=20),
                                        ft.Text(rec_tit, size=13, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS, expand=True),
                                    ],
                                ),
                                ft.Row(
                                    spacing=2,
                                    tight=True,
                                    controls=[
                                        ft.IconButton(
                                            icon=ft.Icons.DOWNLOAD_ROUNDED,
                                            icon_size=19,
                                            icon_color=ft.Colors.GREY_400,
                                            tooltip="Descargar en Mi Música",
                                            on_click=lambda _, u=rec_url: iniciar_descarga_desde_busqueda(u, 1),
                                        ),
                                        ft.Icon(ft.Icons.PLAY_ARROW_ROUNDED, color=ft.Colors.WHITE, size=22),
                                    ],
                                ),
                            ],
                        ),
                    )
                )
            lista_sugerencias_ui.controls.append(ft.Column(spacing=6, controls=filas_recientes))

        page.update()



    async def _reproducir_item_reciente(u, t, iv, cola):
        nonlocal videos_yt_actuales, indice_video_yt
        videos_yt_actuales = cola
        indice_video_yt = iv
        await reproducir_video_youtube(u, t, idx_lista=iv)

    vista_sugerencias = ft.Container(
        expand=True,
        gradient=ft.LinearGradient(
            begin=ft.Alignment.TOP_CENTER,
            end=ft.Alignment.BOTTOM_CENTER,
            colors=[ft.Colors.with_opacity(0.25, ft.Colors.GREEN_900), ft.Colors.BLACK],
            stops=[0.0, 0.35],
        ),
        content=lista_sugerencias_ui,
    )







    # ================= MODO OPCIONES (TRANSICIÓN GLOBAL) =================
    transicion_activa = False
    segundos_transicion = 8
    en_transicion_global = False

    lbl_segundos_transicion = ft.Text(
        f"Duración de transición: {segundos_transicion}s",
        size=13,
        weight=ft.FontWeight.BOLD,
        color="#81C8A0",
    )

    def on_toggle_transicion_global(e):
        nonlocal transicion_activa
        transicion_activa = bool(e.control.value)
        lbl_estado_transicion.value = (
            "Transición conectada (se aplicará a todas tus listas)"
            if transicion_activa
            else "Transición desconectada"
        )
        lbl_estado_transicion.color = "#81C8A0" if transicion_activa else ft.Colors.GREY_400
        page.run_task(prefs.set, "transicion_activa", transicion_activa)
        page.update()

    def on_cambiar_segundos_transicion(e):
        nonlocal segundos_transicion
        segundos_transicion = int(e.control.value)
        lbl_segundos_transicion.value = f"Duración de transición: {segundos_transicion}s"
        page.run_task(prefs.set, "segundos_transicion", segundos_transicion)
        page.update()

    switch_transicion = ft.Switch(
        value=False,
        active_color="#81C8A0",
        on_change=on_toggle_transicion_global,
    )

    slider_segundos_transicion = ft.Slider(
        min=2,
        max=20,
        divisions=18,
        value=8,
        active_color="#81C8A0",
        on_change=on_cambiar_segundos_transicion,
    )

    lbl_estado_dj = ft.Text("", size=11, color=ft.Colors.CYAN_300)

    def _poner_tipo_transicion(tipo):
        nonlocal modo_dj
        modo_dj = tipo == "dj"
        grupo_tipo_transicion.value = "dj" if modo_dj else "suave"
        pendientes_dj.clear()
        lbl_estado_dj.value = ""

    def on_cambiar_tipo_transicion(e):
        _poner_tipo_transicion(e.control.value)
        page.run_task(prefs.set, "tipo_transicion", grupo_tipo_transicion.value)
        page.update()

    grupo_tipo_transicion = ft.RadioGroup(
        value="suave",
        on_change=on_cambiar_tipo_transicion,
        content=ft.Column(spacing=2, controls=[
            ft.Radio(value="suave", label="Fundido suave (baja una y sube la otra)"),
            ft.Radio(value="dj", label="Mezcla DJ (iguala tempo y golpes)"),
        ]),
    )

    lbl_estado_transicion = ft.Text(
        "Transición desconectada",
        size=12,
        color=ft.Colors.GREY_400,
    )

    def _cambiar_ajuste(clave, valor):
        ajustes[clave] = valor
        _guardar_ajustes()

    def _fila_switch(titulo, detalle, clave):
        sw = ft.Switch(value=ajustes[clave], active_color="#81C8A0",
                       on_change=lambda e: _cambiar_ajuste(clave, e.control.value))
        return sw, ft.Row(controls=[
            ft.Column(expand=True, spacing=2, controls=[
                ft.Text(titulo, size=14), ft.Text(detalle, size=11, color=ft.Colors.GREY_400)]),
            sw])

    sw_auriculares, fila_auriculares = _fila_switch("Pausar al quitar los auriculares", "Evita que suene por el altavoz", "pausa_auriculares")
    sw_precarga, fila_precarga = _fila_switch("Precargar la siguiente canción", "Desactívalo para gastar menos datos", "precarga")
    sw_coche, fila_coche = _fila_switch("Abrir en modo coche", "Se aplica al iniciar la app", "coche_inicio")

    txt_hilos = ft.Text(f"Descargas simultáneas: {ajustes['hilos']}")
    txt_cache = ft.Text("Borrar caché temporal")
    txt_borrar = ft.Text("Borrar historial")

    def _ciclar_hilos(e):
        ajustes["hilos"] = ajustes["hilos"] % MAX_HILOS_DESCARGA + 1
        HILOS_PREFERIDOS[0] = ajustes["hilos"]
        txt_hilos.value = f"Descargas simultáneas: {ajustes['hilos']}"
        _guardar_ajustes()
        page.update()

    def _borrar_cache(e):
        if esta_reproduciendo:
            txt_cache.value = "Pausa la música para borrar la caché"
        else:
            limpiar_temporales_stream()
            txt_cache.value = "Caché borrada"
        page.update()

    def _borrar_historial(e):
        if txt_borrar.value.startswith("Pulsa"):
            limpiar_historial()
            txt_borrar.value = "Historial borrado"
        else:
            txt_borrar.value = "Pulsa otra vez para confirmar"
        page.update()

    def _cargar_ajustes():
        try:
            with open(_ruta_ajustes(), encoding="utf-8") as fh:
                ajustes.update(json.load(fh))
        except Exception:
            pass
        HILOS_PREFERIDOS[0] = ajustes["hilos"]
        txt_hilos.value = f"Descargas simultáneas: {ajustes['hilos']}"
        sw_auriculares.value = ajustes["pausa_auriculares"]
        sw_precarga.value = ajustes["precarga"]
        sw_coche.value = ajustes["coche_inicio"]
        fijar_volumen(ajustes["volumen"], guardar=False)
        if ajustes["coche_inicio"]:
            tabs.selected_index = 6
            barra_reproductor.visible = False
            actualizar_vista_coche()
        page.update()

    def _tarjeta_ajustes(titulo, controles):
        return ft.Container(
            padding=16, bgcolor=ft.Colors.GREY_900, border_radius=14,
            content=ft.Column(spacing=12, controls=[
                ft.Text(titulo, size=15, weight=ft.FontWeight.BOLD), *controles]))

    tarjetas_ajustes = [
        _tarjeta_ajustes("Reproducción y coche", [fila_auriculares, fila_precarga, fila_coche]),
        _tarjeta_ajustes("Descargas y almacenamiento", [
            ft.OutlinedButton(content=txt_hilos, on_click=_ciclar_hilos),
            ft.OutlinedButton("Carpeta de música", icon=ft.Icons.FOLDER_OPEN,
                              on_click=lambda _: page.run_task(abrir_selector_carpeta)),
            ft.OutlinedButton(content=txt_cache, on_click=_borrar_cache),
        ]),
        _tarjeta_ajustes("Privacidad", [ft.OutlinedButton(content=txt_borrar, on_click=_borrar_historial)]),
    ]

    vista_opciones = ft.Container(
        padding=ft.Padding.symmetric(horizontal=16, vertical=14),
        expand=True,
        content=ft.Column(
            spacing=14,
            scroll=ft.ScrollMode.AUTO,
            controls=[
                ft.Container(
                    padding=16,
                    bgcolor=ft.Colors.GREY_900,
                    border_radius=14,
                    border=ft.Border.all(1, ft.Colors.GREY_800),
                    content=ft.Column(
                        spacing=12,
                        controls=[
                            ft.Row(
                                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                controls=[
                                    ft.Row(
                                        spacing=8,
                                        controls=[
                                            ft.Icon(ft.Icons.TUNE_ROUNDED, color="#81C8A0", size=22),
                                            ft.Text("Transición entre canciones", size=15, weight=ft.FontWeight.BOLD),
                                        ],
                                    ),
                                    switch_transicion,
                                ],
                            ),
                            lbl_estado_transicion,
                            grupo_tipo_transicion,
                            lbl_estado_dj,
                            ft.Divider(height=1, color=ft.Colors.GREY_800),
                            lbl_segundos_transicion,
                            slider_segundos_transicion,
                        ],
                    ),
                ),
                *tarjetas_ajustes,
            ],
        ),
    )
    # ================= FIN MODO OPCIONES =================




    # ================= MODO COCHE =================
    img_caratula_coche = ft.Image(
        src="",
        width=230,
        height=230,
        fit=ft.BoxFit.COVER,
        border_radius=20,
        visible=False,
    )
    icono_caratula_coche = ft.Container(
        width=230,
        height=230,
        border_radius=20,
        bgcolor=ft.Colors.GREY_800,
        alignment=ft.Alignment.CENTER,
        content=ft.Icon(ft.Icons.ALBUM_ROUNDED, size=110, color="#81C8A0"),
    )

    lbl_titulo_coche = ft.Text(
        "Ninguna canción",
        size=22,
        weight=ft.FontWeight.BOLD,
        max_lines=2,
        overflow=ft.TextOverflow.ELLIPSIS,
        text_align=ft.TextAlign.CENTER,
    )
    lbl_tiempo_coche = ft.Text("00:00 / 00:00", size=16, color=ft.Colors.GREY_300)

    slider_progreso_coche = ft.Slider(
        min=0,
        max=100,
        value=0,
        active_color="#81C8A0",
        inactive_color=ft.Colors.GREY_700,
        on_change_start=on_slider_start,
        on_change_end=lambda e: page.run_task(on_slider_end, e),
    )

    btn_play_pause_coche = ft.IconButton(
        icon=ft.Icons.PLAY_CIRCLE_FILLED_ROUNDED,
        icon_size=88,
        icon_color="#81C8A0",
        on_click=lambda e: page.run_task(toggle_play_pause, e),
    )

    def actualizar_vista_coche():
        lbl_titulo_coche.value = lbl_cancion_actual.value
        lbl_tiempo_coche.value = lbl_tiempo.value
        slider_progreso_coche.max = slider_progreso.max
        slider_progreso_coche.value = min(slider_progreso.value or 0, slider_progreso.max or 100)
        btn_play_pause_coche.icon = (
            ft.Icons.PAUSE_CIRCLE_FILLED_ROUNDED
            if esta_reproduciendo
            else ft.Icons.PLAY_CIRCLE_FILLED_ROUNDED
        )

        ruta_img = None
        if 0 <= indice_actual < len(canciones_locales):
            ruta_img = obtener_caratula(canciones_locales[indice_actual])
        elif caratula_stream_actual and os.path.isfile(caratula_stream_actual):
            ruta_img = caratula_stream_actual

        if ruta_img and os.path.isfile(ruta_img):
            img_caratula_coche.src = ruta_img
            img_caratula_coche.visible = True
            icono_caratula_coche.visible = False
        else:
            img_caratula_coche.visible = False
            icono_caratula_coche.visible = True
            icono_caratula_coche.content = ft.Icon(
                ft.Icons.RADIO_ROUNDED if lbl_tiempo.value == "EN DIRECTO" else ft.Icons.ALBUM_ROUNDED,
                size=110,
                color=ft.Colors.RED_400 if lbl_tiempo.value == "EN DIRECTO" else "#81C8A0",
            )


    lbl_volumen = ft.Text("100%", size=14, weight=ft.FontWeight.BOLD)
    segmentos_volumen = []

    def alternar_mute(e=None):
        nonlocal silenciado
        silenciado = not silenciado
        btn_mute_coche.icon = ft.Icons.VOLUME_OFF_ROUNDED if silenciado else ft.Icons.VOLUME_UP_ROUNDED
        btn_mute_coche.icon_color = ft.Colors.WHITE if silenciado else "#81C8A0"
        btn_mute_coche.bgcolor = ft.Colors.RED_700 if silenciado else ft.Colors.GREY_900
        lbl_volumen.value = "MUTE" if silenciado else f"{int(ajustes['volumen'] * 100)}%"
        _aplicar_ganancia(ganancia_fade)
        page.update()

    btn_mute_coche = ft.IconButton(
        icon=ft.Icons.VOLUME_UP_ROUNDED, icon_size=34, icon_color="#81C8A0",
        bgcolor=ft.Colors.GREY_900, tooltip="Silenciar / activar sonido", on_click=alternar_mute,
    )

    def fijar_volumen(valor, guardar=True):
        if silenciado and guardar:
            alternar_mute()
        ajustes["volumen"] = round(max(0.0, min(1.0, valor)), 1)
        for i, seg in enumerate(segmentos_volumen):
            nivel = 10 - i
            seg.bgcolor = "#81C8A0" if nivel <= round(ajustes["volumen"] * 10) else ft.Colors.GREY_800
        lbl_volumen.value = f"{int(ajustes['volumen'] * 100)}%"
        _aplicar_ganancia(ganancia_fade)
        if guardar:
            _guardar_ajustes()
            page.update()

    for i in range(10):
        segmentos_volumen.append(ft.Container(
            width=46, height=22, border_radius=6, bgcolor="#81C8A0", ink=True,
            on_click=lambda _, n=10 - i: fijar_volumen(n / 10),
        ))

    barra_volumen_coche = ft.Column(
        width=56, spacing=4, alignment=ft.MainAxisAlignment.CENTER,
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            ft.IconButton(icon=ft.Icons.VOLUME_UP_ROUNDED, icon_size=32,
                          on_click=lambda _: fijar_volumen(ajustes["volumen"] + 0.1)),
            *segmentos_volumen,
            ft.IconButton(icon=ft.Icons.VOLUME_DOWN_ROUNDED, icon_size=32,
                          on_click=lambda _: fijar_volumen(ajustes["volumen"] - 0.1)),
            lbl_volumen,
            btn_mute_coche,
        ],
    )

    vista_coche = ft.Container(
        padding=ft.Padding.symmetric(horizontal=20, vertical=12),
        expand=True,
        bgcolor=ft.Colors.BLACK,
        content=ft.Row(controls=[ft.Column(
            alignment=ft.MainAxisAlignment.SPACE_EVENLY,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            expand=True,
            controls=[
                ft.Stack([icono_caratula_coche, img_caratula_coche]),
                ft.Column(
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=4,
                    controls=[
                        lbl_titulo_coche,
                        lbl_tiempo_coche,
                    ],
                ),
                slider_progreso_coche,
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_EVENLY,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.IconButton(
                            icon=ft.Icons.SKIP_PREVIOUS_ROUNDED,
                            icon_size=68,
                            icon_color=ft.Colors.WHITE,
                            on_click=lambda e: page.run_task(anterior_cancion, e),
                        ),
                        btn_play_pause_coche,
                        ft.IconButton(
                            icon=ft.Icons.SKIP_NEXT_ROUNDED,
                            icon_size=68,
                            icon_color=ft.Colors.WHITE,
                            on_click=lambda e: page.run_task(siguiente_cancion, e),
                        ),
                    ],
                ),
            ],
        ), barra_volumen_coche]),
    )
    # ================= FIN MODO COCHE =================



    # ================= ASMR =================
    CATEGORIAS_ASMR = {
        "😴 Dormir": [
            ("Para dormir rápido", "Suave y lento", "para dormir profundo", ft.Icons.BEDTIME_ROUNDED),
            ("Atención personal", "Te cuidan antes de dormir", "atencion personal para dormir", ft.Icons.FAVORITE_ROUNDED),
            ("Cuentos", "Historias en voz baja", "cuento para dormir susurrado", ft.Icons.AUTO_STORIES_ROUNDED),
            ("Masaje", "Sonidos de masaje", "masaje relajante", ft.Icons.SELF_IMPROVEMENT_ROUNDED),
        ],
        "🤫 Voz": [
            ("Susurros", "Voz muy suave", "susurros", ft.Icons.RECORD_VOICE_OVER_ROUNDED),
            ("Palabras gatillo", "Repetición relajante", "palabras gatillo", ft.Icons.REPEAT_ROUNDED),
            ("Soft spoken", "Hablado flojito", "voz suave soft spoken", ft.Icons.MIC_ROUNDED),
            ("Inaudible", "Murmullos", "susurros inaudibles", ft.Icons.HEARING_ROUNDED),
        ],
        "✨ Sonidos": [
            ("Tapping", "Golpecitos con uñas", "tapping sin hablar", ft.Icons.TOUCH_APP_ROUNDED),
            ("Cepillado", "Brochas al micro", "brushing microfono sin hablar", ft.Icons.BRUSH_ROUNDED),
            ("Teclado", "Teclas mecánicas", "teclado mecanico sin hablar", ft.Icons.KEYBOARD_ROUNDED),
            ("Slime y texturas", "Crujidos y cremas", "slime texturas sin hablar", ft.Icons.BUBBLE_CHART_ROUNDED),
            ("Comiendo", "Mukbang", "mukbang comiendo", ft.Icons.RESTAURANT_ROUNDED),
            ("Orejas", "Limpieza binaural", "limpieza de oidos binaural", ft.Icons.HEADPHONES_ROUNDED),
        ],
        "🎭 Roleplay": [
            ("Peluquería", "Corte y lavado", "roleplay peluqueria", ft.Icons.CONTENT_CUT_ROUNDED),
            ("Spa facial", "Limpieza de cara", "roleplay spa facial", ft.Icons.SPA_ROUNDED),
            ("Revisión médica", "Consulta tranquila", "roleplay doctor", ft.Icons.MEDICAL_SERVICES_ROUNDED),
            ("Biblioteca", "Libros y susurros", "roleplay biblioteca", ft.Icons.MENU_BOOK_ROUNDED),
        ],
        "🌧 Ambiente": [
            ("Lluvia", "En la ventana", "lluvia sonidos", ft.Icons.WATER_DROP_ROUNDED),
            ("Chimenea", "Fuego crepitando", "chimenea fuego sonidos", ft.Icons.LOCAL_FIRE_DEPARTMENT_ROUNDED),
            ("Bosque", "Pájaros y río", "bosque rio sonidos", ft.Icons.FOREST_ROUNDED),
            ("Mar", "Olas suaves", "olas del mar sonidos", ft.Icons.WAVES_ROUNDED),
        ],
        "📚 Concentrarse": [
            ("Estudiar", "Sin voz", "para estudiar sin hablar", ft.Icons.SCHOOL_ROUNDED),
            ("Escritura", "Lápiz y papel", "escritura lapiz papel sin hablar", ft.Icons.EDIT_ROUNDED),
            ("Páginas", "Pasar hojas", "pasar paginas sin hablar", ft.Icons.IMPORT_CONTACTS_ROUNDED),
        ],
    }
    CREADORES_ASMR = [
        "Gibi ASMR", "Gentle Whispering", "ASMR Darling", "ASMR Glow",
        "ASMR Zeitgeist", "Latte ASMR", "WhispersRed", "FrivolousFox",
        "Goodnight Moon", "PPOMO", "TingTing ASMR", "SAS ASMR",
        "Jane ASMR", "Zach Choi", "HunniBee", "ASMR Bakery",
        "Karuna Satori", "Moonlight Cottage", "The French Whisperer", "Ephemeral Rift",
        "MassageASMR", "ASMRrequests", "Heather Feather", "Cosmic Tingles",
        "TheWaterwhispers", "Articulate Design", "Made In France ASMR", "Matty Tingles",
        "Jocie B ASMR", "Slight Sounds", "ASMR Twix", "Scottish Murmurs",
        "Chynaunique", "ASMR Magic", "Diddly ASMR", "Bluewhisper",
        "Lune Innate", "Pelagea ASMR", "Tirar a Deguello", "Fred's Voice ASMR",
        "Coromo Sara", "Miniyu ASMR", "Edafoxx", "Seafoam Kitten",
        "Creative Calm", "Love ASMR", "ASMR with Sasha", "Susurros del Surr",
        "Sleepy Tingles", "ASMR Shanny",
    ]
    # Los creadores publican sobre todo en inglés: término de búsqueda por categoría
    TERMINOS_EN = {
        "Para dormir rápido": "sleep", "Atención personal": "personal attention", "Cuentos": "bedtime story",
        "Masaje": "massage", "Susurros": "whisper", "Palabras gatillo": "trigger words",
        "Soft spoken": "soft spoken", "Inaudible": "inaudible", "Tapping": "tapping", "Cepillado": "brushing",
        "Teclado": "keyboard", "Slime y texturas": "slime", "Comiendo": "eating", "Orejas": "ear cleaning",
        "Peluquería": "haircut roleplay", "Spa facial": "spa facial", "Revisión médica": "doctor roleplay",
        "Biblioteca": "library roleplay", "Lluvia": "rain", "Chimenea": "fireplace", "Bosque": "forest",
        "Mar": "ocean", "Estudiar": "study", "Escritura": "writing", "Páginas": "page turning",
    }
    categoria_asmr = next(iter(CATEGORIAS_ASMR))
    modo_asmr = "categorias"   # o "creadores"
    creador_asmr = None
    fila_modo_asmr = ft.Row(spacing=6)
    fila_creador_asmr = ft.Row(spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER)
    fila_categorias_asmr = ft.Row(scroll=ft.ScrollMode.AUTO, spacing=6)
    fila_apagado_asmr = ft.Row(scroll=ft.ScrollMode.AUTO, spacing=6)
    rejilla_asmr = ft.GridView(expand=True, max_extent=190, child_aspect_ratio=1.35,
                               spacing=8, run_spacing=8, padding=10)
    txt_creador_asmr = ft.TextField(hint_text="Buscar creador...", height=40, text_size=13,
                                    border=ft.OutlineInputBorder(border_radius=10))

    def _normalizar(texto):
        return re.sub(r"[^a-z0-9]", "", (texto or "").lower())

    def _buscar_asmr(consulta, creador=None):
        # Solo vídeos largos (10 min a 10 h) y, si hay creador, solo de su canal
        clave = _normalizar(creador)
        cortas = _normalizar(re.sub(r"(?i)asmr", "", creador or ""))
        if len(cortas) >= 6:
            clave = cortas
        cuantos = 50 if creador else 25
        return [(_url_de_entrada(x, "watch?v="), f"{x.get('title') or 'ASMR'} ({int(x['duration'] // 60)} min)")
                for x in _extraer_yt(f"ytsearch{cuantos}:{consulta}", cuantos)
                if 600 <= (x.get("duration") or 0) <= 36000
                and (not creador or clave in _normalizar(x.get("channel") or x.get("uploader")))]

    async def _poner_asmr(nombre, terminos):
        creador = creador_asmr if modo_asmr == "creadores" else None
        if creador:
            consulta = f"{creador} asmr {TERMINOS_EN.get(nombre, '')}"
            nombre = f"{creador} · {nombre}"
        else:
            consulta = f"asmr {terminos}"
        await _lanzar_cola(lambda: _buscar_asmr(consulta, creador), f"ASMR {nombre}")

    def _tarjeta_asmr(nombre, detalle, terminos, icono):
        return ft.Container(
            bgcolor=ft.Colors.GREY_900, border_radius=14, padding=10, ink=True,
            on_click=lambda e: page.run_task(_poner_asmr, nombre, terminos),
            content=ft.Column(spacing=2, alignment=ft.MainAxisAlignment.CENTER, controls=[
                ft.Icon(icono, size=30, color="#81C8A0"),
                ft.Text(nombre, size=13, weight=ft.FontWeight.BOLD, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                ft.Text(detalle, size=11, color=ft.Colors.GREY_400, max_lines=2),
            ]),
        )

    ruta_fotos_asmr = os.path.join(raiz_assets, ".fotos_asmr.json")
    try:
        with open(ruta_fotos_asmr, encoding="utf-8") as fh:
            fotos_asmr = dict(json.load(fh))
    except (OSError, ValueError, TypeError):
        fotos_asmr = {}
    cargando_fotos = False
    huecos_foto = {}   # creador -> contenedor redondo de su tarjeta

    def _imagen_creador(nombre):
        rel = fotos_asmr.get(nombre)
        if rel and os.path.isfile(os.path.join(raiz_assets, rel.lstrip("/"))):
            src = rel if page.web else os.path.join(raiz_assets, rel.lstrip("/"))
            return ft.Image(src=src, width=84, height=84, fit=ft.BoxFit.COVER, border_radius=42)
        return ft.Container(
            width=84, height=84, border_radius=42, bgcolor="#81C8A0", alignment=ft.Alignment.CENTER,
            content=ft.Text(nombre[0], size=30, weight=ft.FontWeight.BOLD, color=ft.Colors.BLACK))

    def _buscar_foto(nombre):
        """Foto de perfil del canal en YouTube; se guarda para no volver a bajarla."""
        url = ("https://www.youtube.com/results?search_query="
               + urllib.parse.quote(f"{nombre} asmr") + "&sp=EgIQAg%3D%3D")
        clave = _normalizar(re.sub(r"(?i)asmr", "", nombre))
        try:
            for canal in _extraer_yt(url, 3):
                titulo = _normalizar(canal.get("title") or canal.get("channel"))
                miniaturas = canal.get("thumbnails") or []
                if clave in titulo and miniaturas:
                    enlace = miniaturas[-1].get("url") or ""
                    if enlace.startswith("//"):
                        enlace = "https:" + enlace
                    return _icono_web(enlace)
        except Exception:
            pass
        return ""

    async def _cargar_fotos():
        nonlocal cargando_fotos
        turno = asyncio.Semaphore(4)

        async def _una(nombre):
            async with turno:
                rel = await asyncio.to_thread(_buscar_foto, nombre)
            if rel:
                fotos_asmr[nombre] = rel
                if nombre in huecos_foto:
                    huecos_foto[nombre].content = _imagen_creador(nombre)
                    page.update()

        try:
            await asyncio.gather(*[_una(c) for c in CREADORES_ASMR if c not in fotos_asmr])
            with open(ruta_fotos_asmr, "w", encoding="utf-8") as fh:
                json.dump(fotos_asmr, fh)
        except OSError:
            pass
        finally:
            cargando_fotos = False

    def _tarjeta_creador(nombre):
        hueco = huecos_foto[nombre] = ft.Container(width=84, height=84, content=_imagen_creador(nombre))
        return ft.Container(
            border_radius=12, ink=True,
            on_click=lambda e: _elegir_creador(nombre),
            content=ft.Column(spacing=4, horizontal_alignment=ft.CrossAxisAlignment.CENTER, controls=[
                hueco,
                ft.Text(nombre, size=11, text_align=ft.TextAlign.CENTER, max_lines=2,
                        overflow=ft.TextOverflow.ELLIPSIS),
            ]),
        )

    def _pastilla(texto, activa, accion):
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=12, vertical=8), border_radius=18, ink=True,
            bgcolor="#81C8A0" if activa else ft.Colors.GREY_900, on_click=accion,
            content=ft.Text(texto, size=13, color=ft.Colors.BLACK if activa else ft.Colors.WHITE),
        )

    def _pintar_asmr():
        en_lista = modo_asmr == "creadores" and not creador_asmr
        fila_modo_asmr.controls = [
            _pastilla("Por categoría", modo_asmr == "categorias", lambda e: _elegir_modo_asmr("categorias")),
            _pastilla("50 creadores", modo_asmr == "creadores", lambda e: _elegir_modo_asmr("creadores")),
        ]
        txt_creador_asmr.visible = en_lista
        fila_creador_asmr.visible = modo_asmr == "creadores" and bool(creador_asmr)
        fila_creador_asmr.controls = [
            ft.IconButton(ft.Icons.ARROW_BACK_ROUNDED, tooltip="Volver a creadores",
                          on_click=lambda e: _elegir_creador(None)),
            ft.Text(creador_asmr or "", size=16, weight=ft.FontWeight.BOLD),
        ]
        fila_categorias_asmr.visible = not en_lista
        fila_categorias_asmr.controls = [
            _pastilla(c, c == categoria_asmr, lambda e, c=c: _elegir_categoria_asmr(c))
            for c in CATEGORIAS_ASMR
        ]
        fila_apagado_asmr.controls = [ft.Icon(ft.Icons.TIMER_OUTLINED, size=20, color="#81C8A0")] + [
            _pastilla(f"{m} min" if m else "No", m == minutos_apagado, lambda e, m=m: _apagado_asmr(m))
            for m in (0, 15, 30, 45, 60, 90)
        ]
        if en_lista:
            filtro = _normalizar(txt_creador_asmr.value)
            rejilla_asmr.child_aspect_ratio = 0.78
            rejilla_asmr.max_extent = 100
            rejilla_asmr.controls = [_tarjeta_creador(c) for c in CREADORES_ASMR if filtro in _normalizar(c)]
        else:
            rejilla_asmr.child_aspect_ratio = 1.35
            rejilla_asmr.max_extent = 190
            rejilla_asmr.controls = [_tarjeta_asmr(*t) for t in CATEGORIAS_ASMR[categoria_asmr]]
            if creador_asmr and modo_asmr == "creadores":
                rejilla_asmr.controls.insert(0, _tarjeta_asmr(
                    "Todos sus vídeos", "Mezcla del creador", "", ft.Icons.PLAY_CIRCLE_ROUNDED))

    def _refrescar_asmr():
        nonlocal cargando_fotos
        _pintar_asmr()
        page.update()
        if modo_asmr == "creadores" and not cargando_fotos and any(c not in fotos_asmr for c in CREADORES_ASMR):
            cargando_fotos = True
            page.run_task(_cargar_fotos)

    def _elegir_modo_asmr(modo):
        nonlocal modo_asmr, creador_asmr
        modo_asmr, creador_asmr = modo, None
        _refrescar_asmr()

    def _elegir_creador(nombre):
        nonlocal creador_asmr
        creador_asmr = nombre
        _refrescar_asmr()

    def _elegir_categoria_asmr(c):
        nonlocal categoria_asmr
        categoria_asmr = c
        _refrescar_asmr()

    def _apagado_asmr(minutos):
        poner_apagado(minutos)
        _refrescar_asmr()

    def _asmr_sorpresa(e=None):
        nonlocal creador_asmr
        if modo_asmr == "creadores" and not creador_asmr:
            creador_asmr = random.choice(CREADORES_ASMR)
            _refrescar_asmr()
        nombre, _, terminos, _ = random.choice(CATEGORIAS_ASMR[categoria_asmr])
        page.run_task(_poner_asmr, nombre, terminos)

    txt_creador_asmr.on_change = lambda e: _refrescar_asmr()
    _pintar_asmr()
    vista_asmr = ft.Column(expand=True, spacing=4, controls=[
        ft.Container(
            padding=ft.Padding.only(left=10, right=10, top=8),
            content=ft.Column(spacing=6, controls=[
                ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, controls=[
                    fila_modo_asmr,
                    ft.IconButton(ft.Icons.CASINO_ROUNDED, tooltip="Sorpréndeme", on_click=_asmr_sorpresa),
                ]),
                fila_apagado_asmr,
                txt_creador_asmr,
                fila_creador_asmr,
                fila_categorias_asmr,
            ]),
        ),
        rejilla_asmr,
    ])

    logo_ar_player = ft.Container(
        padding=ft.Padding.symmetric(horizontal=6, vertical=2),
        margin=ft.Margin.only(right=10, left=4),
        content=ft.Column(
            spacing=2,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Text(
                    size=21,
                    spans=[
                        ft.TextSpan(
                            "A",
                            style=ft.TextStyle(
                                weight=ft.FontWeight.W_900,
                                color=ft.Colors.RED_600,
                                letter_spacing=-1.5,
                            ),
                        ),
                        ft.TextSpan(
                            "R",
                            style=ft.TextStyle(
                                weight=ft.FontWeight.W_900,
                                color=ft.Colors.BLUE_500,
                            ),
                        ),
                    ],
                ),
                ft.Container(
                    padding=ft.Padding.symmetric(horizontal=6, vertical=1),
                    bgcolor=ft.Colors.WHITE,
                    border_radius=3,
                    content=ft.Text(
                        "PLAYER",
                        size=7,
                        weight=ft.FontWeight.W_900,
                        color=ft.Colors.BLACK,
                        style=ft.TextStyle(letter_spacing=2.2),
                    ),
                ),
            ],
        ),
    )

    def al_cambiar_pestana(e):
        idx = e.control.selected_index
        barra_reproductor.visible = (idx != 6)
        if idx == 0:
            generar_sugerencias_historial()
        elif idx == 6:
            actualizar_vista_coche()
        elif idx == 7:
            _pintar_asmr()
        page.update()

    tabs = ft.Tabs(
        selected_index=0,
        length=10,
        expand=True,
        on_change=al_cambiar_pestana,
        content=ft.Column(
            expand=True,
            controls=[
                ft.Row(
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.TabBar(
                            expand=True,
                            scrollable=True,
                            tabs=[
                                ft.Tab(label="Para ti", icon=ft.Icons.HEADPHONES_ROUNDED),
                                ft.Tab(label="Mi Música", icon=ft.Icons.LIBRARY_MUSIC),
                                ft.Tab(label="Buscar", icon=ft.Icons.SEARCH),
                                ft.Tab(label="Radio", icon=ft.Icons.RADIO),
                                ft.Tab(label="Descargar", icon=ft.Icons.CLOUD_DOWNLOAD),
                                ft.Tab(label="Spotify", icon=ft.Icons.ALBUM),
                                ft.Tab(
                                    label="Coche",
                                    icon=ft.Icon(ft.Icons.DIRECTIONS_CAR_ROUNDED, color="#81C8A0"),
                                ),
                                ft.Tab(label="ASMR", icon=ft.Icons.SPA_ROUNDED),
                                ft.Tab(
                                    label="Opciones",
                                    icon=ft.Icon(ft.Icons.HARDWARE_ROUNDED, color=ft.Colors.CYAN_300),
                                ),
                                ft.Tab(label="Historial", icon=ft.Icons.HISTORY),
                            ],
                        ),
                        logo_ar_player,
                    ],
                ),

                ft.TabBarView(
                    expand=True,
                    controls=[
                        vista_sugerencias,
                        vista_biblioteca,
                        vista_buscador,
                        vista_radio,
                        vista_descargador,
                        vista_spotify,
                        vista_coche,
                        vista_asmr,
                        vista_opciones,
                        vista_historial,
                    ],
                ),
            ],
        ),
    )



    lista_lyrics_ui = ft.ListView(
        expand=True,
        spacing=4,
        item_extent=34,
        padding=ft.Padding.symmetric(vertical=65),
        auto_scroll=False,
    )


    def actualizar_resaltado_lyrics(pos_ms):
        nonlocal indice_linea_lrc
        if not lineas_lrc_actuales:
            return
        nuevo_idx = -1
        for i, (ms, _) in enumerate(lineas_lrc_actuales):
            if pos_ms >= ms:
                nuevo_idx = i
            else:
                break
        if nuevo_idx != indice_linea_lrc and 0 <= nuevo_idx < len(lista_lyrics_ui.controls):
            if 0 <= indice_linea_lrc < len(lista_lyrics_ui.controls):
                prev_item = lista_lyrics_ui.controls[indice_linea_lrc]
                prev_txt = prev_item.content if isinstance(prev_item, ft.Container) else prev_item
                prev_txt.color = ft.Colors.GREY_500
                prev_txt.weight = None
                prev_txt.size = 13
            curr_item = lista_lyrics_ui.controls[nuevo_idx]
            curr_txt = curr_item.content if isinstance(curr_item, ft.Container) else curr_item
            curr_txt.color = "#81C8A0"
            curr_txt.weight = ft.FontWeight.BOLD
            curr_txt.size = 15
            indice_linea_lrc = nuevo_idx
            lista_lyrics_ui.update()

            async def _centrar_linea(idx_target):
                try:
                    await lista_lyrics_ui.scroll_to(
                        offset=max(0, idx_target * 38),
                        duration=250,
                        curve=ft.AnimationCurve.EASE_OUT,
                    )
                except Exception:
                    pass

            page.run_task(_centrar_linea, nuevo_idx)

    def _sincronizar_linea_radio(ms_objetivo):
        nonlocal inicio_lyrics_radio_ms
        if lbl_tiempo.value == "EN DIRECTO":
            inicio_lyrics_radio_ms = (time.monotonic() * 1000.0) - ms_objetivo
            actualizar_resaltado_lyrics(ms_objetivo)

    async def _reloj_lyrics_radio():
        while panel_lyrics_abierto and lbl_tiempo.value == "EN DIRECTO":
            if lineas_lrc_actuales and inicio_lyrics_radio_ms > 0:
                pos_estimada_ms = int((time.monotonic() * 1000.0) - inicio_lyrics_radio_ms)
                actualizar_resaltado_lyrics(pos_estimada_ms)
            await asyncio.sleep(0.25)

    def cargar_lyrics_cancion_actual(titulo_custom=None):
        nonlocal lineas_lrc_actuales, indice_linea_lrc
        lineas_lrc_actuales = []
        indice_linea_lrc = -1
        lista_lyrics_ui.controls.clear()

        if 0 <= indice_actual < len(canciones_locales):
            nombre_archivo = canciones_locales[indice_actual]
            ruta_lyr = obtener_ruta_lyrics(nombre_archivo)
            if ruta_lyr:
                with open(ruta_lyr, "r", encoding="utf-8", errors="ignore") as f:
                    contenido = f.read()
                if ruta_lyr.endswith(".lrc"):
                    lineas_lrc_actuales = parsear_lrc(contenido)
                if lineas_lrc_actuales:
                    for i, (_, texto) in enumerate(lineas_lrc_actuales):
                        lista_lyrics_ui.controls.append(
                            ft.Container(
                                key=f"lyr_{i}",
                                height=34,
                                alignment=ft.Alignment.CENTER,
                                content=ft.Text(
                                    texto,
                                    size=13,
                                    color=ft.Colors.GREY_500,
                                    text_align=ft.TextAlign.CENTER,
                                    max_lines=1,
                                    overflow=ft.TextOverflow.ELLIPSIS,
                                ),
                            )
                        )


                else:
                    for linea in contenido.splitlines():
                        if linea.strip():
                            lista_lyrics_ui.controls.append(
                                ft.Text(linea.strip(), size=13, color=ft.Colors.GREY_200, text_align=ft.TextAlign.CENTER)
                            )
                page.update()
                return

        titulo_buscar = titulo_custom or titulo_stream_actual or lbl_cancion_actual.value
        es_radio_lyrics = bool(lbl_tiempo.value == "EN DIRECTO" or (titulo_buscar and titulo_buscar.startswith("📻 ")))
        if titulo_buscar and titulo_buscar.startswith("📻 "):
            sin_icono = titulo_buscar[2:].strip()
            titulo_buscar = sin_icono.split(": ", 1)[1].strip() if ": " in sin_icono else ""


        if not titulo_buscar or titulo_buscar == "Ninguna canción":
            lista_lyrics_ui.controls.append(ft.Text("Detecta la canción en la radio (Shazam) para ver su letra.", size=12, color=ft.Colors.GREY_400))
            page.update()
            return



        lista_lyrics_ui.controls.append(ft.Text("Buscando letra...", size=12, color=ft.Colors.GREY_400))
        page.update()

        def _fetch_individual():
            contenido, ext = _buscar_lyrics_online(titulo_buscar)
            if contenido and 0 <= indice_actual < len(canciones_locales):
                carpeta_lyrics = os.path.join(ruta_actual, ".lyrics")
                os.makedirs(carpeta_lyrics, exist_ok=True)
                base_nombre = os.path.splitext(canciones_locales[indice_actual])[0]
                with open(os.path.join(carpeta_lyrics, base_nombre + ext), "w", encoding="utf-8") as f:
                    f.write(contenido)
            def _pintar():
                lista_lyrics_ui.controls.clear()
                if not contenido:
                    lista_lyrics_ui.controls.append(ft.Text("No se encontró letra para esta canción.", size=12, color=ft.Colors.GREY_400))
                    return
                if ext == ".lrc":
                    nonlocal lineas_lrc_actuales, inicio_lyrics_radio_ms
                    lineas_lrc_actuales = parsear_lrc(contenido)
                    if es_radio_lyrics:
                        inicio_lyrics_radio_ms = time.monotonic() * 1000.0
                        page.run_task(_reloj_lyrics_radio)
                    for i, (ms_linea, texto) in enumerate(lineas_lrc_actuales):
                        lista_lyrics_ui.controls.append(
                            ft.Container(
                                key=f"lyr_{i}",
                                height=34,
                                alignment=ft.Alignment.CENTER,
                                ink=True,
                                on_click=(lambda _, ms_t=ms_linea: _sincronizar_linea_radio(ms_t)) if es_radio_lyrics
                                else (lambda _, ms_t=ms_linea: page.run_task(_saltar_a, ms_t)),
                                content=ft.Text(
                                    texto,
                                    size=13,
                                    color=ft.Colors.GREY_500,
                                    text_align=ft.TextAlign.CENTER,
                                    max_lines=1,
                                    overflow=ft.TextOverflow.ELLIPSIS,
                                ),
                            )
                        )
                else:
                    for linea in contenido.splitlines():
                        if linea.strip():
                            lista_lyrics_ui.controls.append(
                                ft.Text(linea.strip(), size=13, color=ft.Colors.GREY_200, text_align=ft.TextAlign.CENTER)
                            )
            ui_sync(_pintar)

        page.run_thread(_fetch_individual)

    def toggle_panel_lyrics(e=None):
        nonlocal panel_lyrics_abierto
        panel_lyrics_abierto = not panel_lyrics_abierto
        panel_lyrics.visible = panel_lyrics_abierto
        btn_ver_lyrics.icon = ft.Icons.LYRICS if panel_lyrics_abierto else ft.Icons.LYRICS_OUTLINED
        btn_ver_lyrics.icon_color = "#81C8A0" if panel_lyrics_abierto else None
        if panel_lyrics_abierto:
            cargar_lyrics_cancion_actual()
            if lbl_tiempo.value == "EN DIRECTO":
                page.run_task(_reloj_lyrics_radio)

        page.update()

    panel_lyrics = ft.Container(
        visible=False,
        height=170,
        padding=ft.Padding.symmetric(horizontal=10, vertical=8),
        margin=ft.Margin.only(bottom=6),
        bgcolor=ft.Colors.BLACK_54,
        border_radius=8,
        border=ft.Border.all(1, ft.Colors.GREY_800),
        content=lista_lyrics_ui,
    )

    btn_ver_lyrics = ft.IconButton(
        icon=ft.Icons.LYRICS_OUTLINED,
        icon_size=20,
        padding=0,
        width=32,
        height=32,
        tooltip="Ver lyrics",
        on_click=toggle_panel_lyrics,
    )

    
    panel_cola_abierto = False
    lista_cola_ui = ft.ListView(expand=True, spacing=2)
    
    duraciones_cache = {}
    calculando_duraciones = False

    def _obtener_duracion_nativa_s(ruta_f):
        try:
            ext = os.path.splitext(ruta_f)[1].lower()
            if ext == ".wav":
                import wave
                with wave.open(ruta_f, "rb") as w:
                    frames = w.getnframes()
                    rate = w.getframerate()
                    if rate > 0:
                        return frames / float(rate)
            elif ext in (".m4a", ".mp4"):
                import struct
                with open(ruta_f, "rb") as f:
                    datos = f.read(1048576)
                idx = datos.find(b"mvhd")
                if idx != -1 and idx + 28 <= len(datos):
                    version = datos[idx + 4]
                    if version == 0:
                        timescale, duration = struct.unpack(">II", datos[idx + 16:idx + 24])
                    else:
                        timescale, duration = struct.unpack(">IQ", datos[idx + 24:idx + 36])
                    if timescale > 0:
                        return duration / float(timescale)
        except Exception:
            pass
        return 0.0

    def _leer_duraciones_en_segundo_plano(carpeta_snap, lista_archivos):
        nonlocal calculando_duraciones
        if calculando_duraciones:
            return
        calculando_duraciones = True
        hubo_nuevas = False
        try:
            try:
                import mutagen
            except ImportError:
                mutagen = None

            try:
                import miniaudio
            except ImportError:
                miniaudio = None

            for arch in lista_archivos:
                if ruta_actual != carpeta_snap:
                    break
                ruta_f = os.path.join(carpeta_snap, arch)
                if ruta_f not in duraciones_cache:
                    dur_s = 0.0
                    if mutagen:
                        try:
                            audio_f = mutagen.File(ruta_f)
                            if audio_f and getattr(audio_f, "info", None) and audio_f.info.length:
                                dur_s = float(audio_f.info.length)
                        except Exception:
                            pass
                    if dur_s <= 0 and miniaudio:
                        try:
                            info_ma = miniaudio.get_file_info(ruta_f)
                            if info_ma and getattr(info_ma, "duration", 0) > 0:
                                dur_s = float(info_ma.duration)
                        except Exception:
                            pass
                    if dur_s <= 0:
                        dur_s = _obtener_duracion_nativa_s(ruta_f)

                    time.sleep(0.005)  # ceder CPU a la interfaz y al audio
                    duraciones_cache[ruta_f] = formatear_tiempo(int(dur_s * 1000)) if dur_s > 0 else ""
                    hubo_nuevas = True

            if hubo_nuevas and ruta_actual == carpeta_snap:
                ui_sync(actualizar_lista_ui)
        finally:
            calculando_duraciones = False


    LOTE_LISTA = 100
    inicio_lista = 0

    def _mover_lote(paso):
        nonlocal inicio_lista
        inicio_lista = max(0, inicio_lista + paso)
        actualizar_lista_ui(seguir_actual=False)

    def _boton_lote(texto, paso):
        return ft.Container(
            alignment=ft.Alignment.CENTER,
            content=ft.TextButton(texto, on_click=lambda _: _mover_lote(paso)),
        )

    def actualizar_lista_ui(seguir_actual=True):
        nonlocal inicio_lista
        # Sin pantalla no se redibuja: al volver a la app se repinta (RESUME)
        if app_en_segundo_plano:
            return
        lista_canciones_ui.controls.clear()
        faltan_duraciones = False

        orden = list(range(len(canciones_locales)))
        if orden_biblioteca == "A-Z":
            orden.sort(key=lambda i: canciones_locales[i].lower())
        elif orden_biblioteca == "Más escuchadas":
            orden.sort(key=lambda i: -veces.get(_clave(canciones_locales[i]), 0))

        if lista_activa in listas:
            orden = [i for i in orden if _clave(canciones_locales[i]) in listas[lista_activa]]
        if solo_gustan:
            orden = [i for i in orden if _clave(canciones_locales[i]) in gustan]
        if filtro_biblioteca:
            orden = [i for i in orden if filtro_biblioteca in canciones_locales[i].lower()]

        pos_actual = orden.index(indice_actual) if indice_actual in orden else -1
        if seguir_actual and pos_actual >= 0 and not inicio_lista <= pos_actual < inicio_lista + LOTE_LISTA:
            inicio_lista = max(0, pos_actual - 10)
        if inicio_lista >= len(orden):
            inicio_lista = 0
        if inicio_lista > 0:
            lista_canciones_ui.controls.append(_boton_lote("▲ Anteriores", -LOTE_LISTA))

        for i in orden[inicio_lista:inicio_lista + LOTE_LISTA]:
            archivo = canciones_locales[i]
            es_actual = (i == indice_actual)
            ruta_caratula = obtener_caratula(archivo)
            ruta_completa_arch = os.path.join(ruta_actual, archivo)
            dur_str = duraciones_cache.get(ruta_completa_arch)
            if dur_str is None:
                faltan_duraciones = True
                dur_str = ""

            if ruta_caratula:
                img = ft.Image(
                    src=ruta_caratula,
                    width=44,
                    height=44,
                    fit=ft.BoxFit.COVER,
                )
                miniatura = ft.Container(
                    width=44,
                    height=44,
                    border_radius=6,
                    clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                    content=ft.Stack(
                        [
                            img,
                            ft.Container(
                                bgcolor=ft.Colors.BLACK_54,
                                alignment=ft.Alignment.CENTER,
                                content=ft.Icon(ft.Icons.GRAPHIC_EQ, size=22, color="#81C8A0"),
                            ),
                        ]
                    ) if es_actual else img,
                )
            else:
                miniatura = ft.Container(
                    width=44,
                    height=44,
                    border_radius=6,
                    bgcolor="#81C8A0" if es_actual else ft.Colors.GREY_800,
                    alignment=ft.Alignment.CENTER,
                    content=ft.Icon(
                        ft.Icons.GRAPHIC_EQ if es_actual else ft.Icons.MUSIC_NOTE,
                        size=22,
                        color=ft.Colors.BLACK if es_actual else ft.Colors.WHITE,
                    ),
                )

            fila_cancion = ft.Container(
                key=f"song_{i}",
                bgcolor=ft.Colors.with_opacity(0.22, "#81C8A0") if es_actual else ft.Colors.TRANSPARENT,
                border=ft.Border.all(1.5, "#81C8A0") if es_actual else None,
                border_radius=8,
                padding=ft.Padding.symmetric(horizontal=6, vertical=2),
                # ... resto de tu ListTile igual ...

                content=ft.ListTile(
                    dense=True,
                    content_padding=ft.Padding.all(0),
                    leading=miniatura,
                    title=ft.Text(
                        os.path.splitext(archivo)[0],
                        size=13 if es_actual else 12,
                        weight=ft.FontWeight.BOLD if es_actual else None,
                        color="#81C8A0" if es_actual else ft.Colors.WHITE,
                        max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    ),
                    subtitle=ft.Text("▶ Reproduciendo ahora", size=10, color="#81C8A0") if es_actual else None,
                    trailing=ft.Row(tight=True, spacing=0, controls=[
                        ft.Text(dur_str, size=11, color=ft.Colors.GREY_400),
                        ft.PopupMenuButton(items=[
                            ft.PopupMenuItem(content=ft.Text("Reproducir a continuación"),
                                             on_click=lambda e, n=archivo: encolar(n, True)),
                            ft.PopupMenuItem(content=ft.Text("Añadir a la cola"),
                                             on_click=lambda e, n=archivo: encolar(n)),
                            ft.PopupMenuItem(content=ft.Text("Listas…"),
                                             on_click=lambda e, n=archivo: abrir_listas(n)),
                            ft.PopupMenuItem(content=ft.Text("Quitar de Me gusta" if ruta_completa_arch in gustan else "Me gusta"),
                                             on_click=lambda e, n=archivo: alternar_gusta(n)),
                        ]),
                    ]),
                    on_click=lambda e, idx=i: page.run_task(reproducir_indice, idx),
                ),
            )
            lista_canciones_ui.controls.append(fila_cancion)

        restantes = len(orden) - inicio_lista - LOTE_LISTA
        if restantes > 0:
            lista_canciones_ui.controls.append(_boton_lote(f"▼ Ver más ({restantes})", LOTE_LISTA))

        page.update()
        if seguir_actual and pos_actual >= 0 and not filtro_biblioteca:
            async def _scroll_diferido():
                await asyncio.sleep(0.15)
                try:
                    fila = pos_actual - inicio_lista + (1 if inicio_lista else 0)
                    await lista_canciones_ui.scroll_to(
                        offset=max(0, (fila - 2) * 60),
                        duration=300,
                    )
                except Exception:
                    pass
            page.run_task(_scroll_diferido)
        if faltan_duraciones and not calculando_duraciones:
            page.run_thread(_leer_duraciones_en_segundo_plano, ruta_actual, list(canciones_locales))



    def actualizar_lista_cola_ui():
        lista_cola_ui.controls.clear()
        if modo_video_yt and videos_yt_actuales:
            for i, (v_url, titulo) in enumerate(videos_yt_actuales):
                es_actual = (i == indice_video_yt)
                lista_cola_ui.controls.append(
                    ft.ListTile(
                        dense=True,
                        content_padding=ft.Padding.symmetric(horizontal=6, vertical=0),
                        leading=ft.Icon(
                            ft.Icons.GRAPHIC_EQ if es_actual else ft.Icons.MUSIC_NOTE,
                            size=16,
                            color="#81C8A0" if es_actual else ft.Colors.GREY_500,
                        ),
                        title=ft.Text(
                            f"{i + 1}. {titulo}",
                            size=12,
                            weight=ft.FontWeight.BOLD if es_actual else None,
                            color="#81C8A0" if es_actual else ft.Colors.GREY_200,
                            max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS,
                        ),
                        on_click=lambda _, u=v_url, t=titulo, iv=i: page.run_task(
                            reproducir_video_youtube, u, t, iv
                        ),
                    )
                )
        elif not modo_video_yt and canciones_locales:
            desde = max(0, indice_actual - 10)
            for i, archivo in enumerate(canciones_locales[desde:desde + 100], desde):
                es_actual = (i == indice_actual)
                titulo = os.path.splitext(archivo)[0]
                dur_cola = duraciones_cache.get(os.path.join(ruta_actual, archivo), "")
                lista_cola_ui.controls.append(
                    ft.ListTile(
                        dense=True,
                        content_padding=ft.Padding.symmetric(horizontal=6, vertical=0),
                        leading=ft.Icon(
                            ft.Icons.GRAPHIC_EQ if es_actual else ft.Icons.MUSIC_NOTE,
                            size=16,
                            color="#81C8A0" if es_actual else ft.Colors.GREY_500,
                        ),
                        title=ft.Text(
                            f"{i + 1}. {titulo}",
                            size=12,
                            weight=ft.FontWeight.BOLD if es_actual else None,
                            color="#81C8A0" if es_actual else ft.Colors.GREY_200,
                            max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS,
                        ),
                        trailing=ft.Text(
                            dur_cola,
                            size=11,
                            color="#81C8A0" if es_actual else ft.Colors.GREY_400,
                        ) if dur_cola else None,
                        on_click=lambda _, idx=i: page.run_task(reproducir_indice, idx),
                    )
                )
        else:
            lista_cola_ui.controls.append(
                ft.Text("No hay ninguna lista activa.", size=12, color=ft.Colors.GREY_400)
            )


    def toggle_panel_cola(e=None):
        nonlocal panel_cola_abierto, panel_lyrics_abierto
        panel_cola_abierto = not panel_cola_abierto
        panel_cola.visible = panel_cola_abierto
        btn_ver_cola.icon_color = "#81C8A0" if panel_cola_abierto else None

        # Cerrar lyrics si se abre la cola para que no ocupen demasiado alto
        if panel_cola_abierto and panel_lyrics_abierto:
            panel_lyrics_abierto = False
            panel_lyrics.visible = False
            btn_ver_lyrics.icon = ft.Icons.LYRICS_OUTLINED
            btn_ver_lyrics.icon_color = None

        if panel_cola_abierto:
            actualizar_lista_cola_ui()
        page.update()

    panel_cola = ft.Container(
        visible=False,
        height=170,
        padding=ft.Padding.symmetric(horizontal=6, vertical=6),
        margin=ft.Margin.only(bottom=6),
        bgcolor=ft.Colors.BLACK_54,
        border_radius=8,
        border=ft.Border.all(1, ft.Colors.GREY_800),
        content=lista_cola_ui,
    )

    btn_ver_cola = ft.IconButton(
        icon=ft.Icons.QUEUE_MUSIC_ROUNDED,
        icon_size=24,
        tooltip="Ver lista de reproducción",
        on_click=toggle_panel_cola,
    )
    
    panel_caratula_abierto = False
    url_stream_actual = None

    img_caratula_grande = ft.Image(
        src="",
        width=130,
        height=130,
        fit=ft.BoxFit.COVER,
        border_radius=12,
        visible=False,
    )
    icono_caratula_grande = ft.Container(
        width=130,
        height=130,
        border_radius=12,
        bgcolor=ft.Colors.GREY_800,
        alignment=ft.Alignment.CENTER,
        content=ft.Icon(ft.Icons.ALBUM_ROUNDED, size=64, color="#81C8A0"),
    )

    lbl_titulo_expandido = ft.Text(
        "Ninguna canción",
        size=15,
        weight=ft.FontWeight.BOLD,
        max_lines=2,
        overflow=ft.TextOverflow.ELLIPSIS,
        text_align=ft.TextAlign.CENTER,
    )

    pitch_porcentaje = 0.0
    url_stream_actual = None

    lbl_pitch_valor = ft.Text(
        "PITCH: 0.0%",
        size=12,
        weight=ft.FontWeight.BOLD,
        color="#81C8A0",
    )

    async def _aplicar_pitch_al_motor():
        factor = round(1.0 + (pitch_porcentaje / 100.0), 3)
        try:
            if video_player:
                if hasattr(video_player, "set_playback_rate"):
                    await video_player.set_playback_rate(factor)
                else:
                    video_player.playback_rate = factor
                if hasattr(video_player, "set_pitch"):
                    await video_player.set_pitch(factor)
                video_player.update()
            elif audio_player:
                if hasattr(audio_player, "set_playback_rate"):
                    await audio_player.set_playback_rate(factor)
                else:
                    if audio_player.playback_rate == factor and factor != 1.0:
                        # Forzar el reenvío: al cambiar de canción el motor vuelve a 1x
                        audio_player.playback_rate = factor + 0.001
                        audio_player.update()
                    audio_player.playback_rate = factor
                audio_player.update()
        except Exception:
            pass

    def on_pitch_change(e):
        nonlocal pitch_porcentaje
        val = round(float(e.control.value), 1)
        if abs(val) <= 0.4:
            val = 0.0
            e.control.value = 0.0
        pitch_porcentaje = val
        signo = "+" if val > 0 else ""
        lbl_pitch_valor.value = f"PITCH: {signo}{val:.1f}%"
        lbl_pitch_valor.color = "#81C8A0" if val == 0.0 else ft.Colors.CYAN_300
        page.run_task(_aplicar_pitch_al_motor)
        page.update()

    def reset_pitch(e=None):
        nonlocal pitch_porcentaje
        pitch_porcentaje = 0.0
        slider_pitch.value = 0.0
        lbl_pitch_valor.value = "PITCH: 0.0%"
        lbl_pitch_valor.color = "#81C8A0"
        page.run_task(_aplicar_pitch_al_motor)
        page.update()



    slider_pitch = ft.Slider(
        min=-16.0,
        max=16.0,
        divisions=320,
        value=0.0,
        active_color=ft.Colors.CYAN_300,
        inactive_color=ft.Colors.GREY_700,
        expand=True,
        on_change=on_pitch_change,
    )

    txt_modo_sonido = ft.Text(f"SONIDO: {MODOS_SONIDO[modo_sonido][0]}", size=12)

    def cambiar_modo_sonido(e=None):
        nonlocal modo_sonido
        claves = list(MODOS_SONIDO)
        modo_sonido = claves[(claves.index(modo_sonido) + 1) % len(claves)]
        try:
            with open(ruta_modo_sonido, "w", encoding="utf-8") as fh:
                fh.write(modo_sonido)
            aviso = "(reinicia la app)"
        except OSError:
            aviso = "(no se pudo guardar)"
        txt_modo_sonido.value = f"SONIDO: {MODOS_SONIDO[modo_sonido][0]} {aviso}"
        page.update()

    btn_modo_sonido = ft.TextButton(
        content=txt_modo_sonido,
        visible=bool(video_player),
        on_click=cambiar_modo_sonido,
    )

    control_pitch_dj = ft.Container(
        padding=ft.Padding.symmetric(horizontal=10, vertical=4),
        bgcolor=ft.Colors.GREY_900,
        border_radius=8,
        border=ft.Border.all(1, ft.Colors.GREY_800),
        content=ft.Column(
            spacing=0,
            tight=True,
            controls=[
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Text("-16%", size=10, color=ft.Colors.GREY_500),
                        lbl_pitch_valor,
                        ft.Row(
                            spacing=2,
                            tight=True,
                            controls=[
                                ft.Text("+16%", size=10, color=ft.Colors.GREY_500),
                                ft.IconButton(
                                    icon=ft.Icons.RESTART_ALT_ROUNDED,
                                    icon_size=16,
                                    tooltip="Resetear Pitch a 0%",
                                    on_click=reset_pitch,
                                ),
                            ],
                        ),
                    ],
                ),
                slider_pitch,
                btn_modo_sonido,
            ],
        ),
    )

   


    btn_guardar_stream = ft.Button(
        "Guardar en Mi Música",
        icon=ft.Icons.DOWNLOAD,
        visible=False,
        on_click=lambda _: iniciar_descarga_desde_busqueda(url_stream_actual, 1) if url_stream_actual else None,
    )

    def actualizar_panel_caratula():
        lbl_titulo_expandido.value = lbl_cancion_actual.value
        ruta_img = None
        if 0 <= indice_actual < len(canciones_locales):
            ruta_img = obtener_caratula(canciones_locales[indice_actual])
            btn_guardar_stream.visible = False
        else:
            btn_guardar_stream.visible = bool(url_stream_actual and lbl_tiempo.value != "EN DIRECTO")

        if ruta_img and os.path.isfile(ruta_img):
            img_caratula_grande.src = ruta_img
            img_caratula_grande.visible = True
            icono_caratula_grande.visible = False
        else:
            img_caratula_grande.visible = False
            icono_caratula_grande.visible = True

    def toggle_panel_caratula(e=None):
        nonlocal panel_caratula_abierto, panel_lyrics_abierto, panel_cola_abierto
        panel_caratula_abierto = not panel_caratula_abierto
        panel_caratula.visible = panel_caratula_abierto

        if panel_caratula_abierto:
            # Cerrar lyrics o cola si estaban abiertos para que no ocupe toda la pantalla
            panel_lyrics_abierto = False
            panel_lyrics.visible = False
            btn_ver_lyrics.icon = ft.Icons.LYRICS_OUTLINED
            btn_ver_lyrics.icon_color = None
            panel_cola_abierto = False
            panel_cola.visible = False
            btn_ver_cola.icon_color = None
            actualizar_panel_caratula()
        page.update()

    panel_caratula = ft.Container(
        visible=False,
        padding=ft.Padding.symmetric(horizontal=12, vertical=10),
        margin=ft.Margin.only(bottom=6),
        bgcolor=ft.Colors.BLACK_54,
        border_radius=10,
        border=ft.Border.all(1, ft.Colors.GREY_800),
        content=ft.Column(
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=8,
            controls=[
                ft.Stack([icono_caratula_grande, img_caratula_grande]),
                lbl_titulo_expandido,
                control_pitch_dj,
                btn_guardar_stream,
            ],
        ),
    )


    fila_titulo_reproductor = ft.Row(
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        spacing=4,
        controls=[
            ft.Container(
                content=ft.Row([
                    ft.Icon(ft.Icons.ALBUM_ROUNDED, size=16, color="#81C8A0"),
                    ft.Container(content=lbl_cancion_actual, expand=True),
                ], spacing=6),
                expand=True,
                ink=True,
                on_click=toggle_panel_caratula,
                tooltip="Toca para ver carátula y velocidad",
            ),
            lbl_calidad,
            btn_gusta,
            btn_ver_lyrics,
            lbl_tiempo,
        ],
    )

    fila_controles_centrales = ft.Row(
        [
            ft.IconButton(icon=ft.Icons.SKIP_PREVIOUS_ROUNDED, icon_size=32, on_click=lambda e: page.run_task(anterior_cancion, e)),
            btn_play_pause,
            ft.IconButton(icon=ft.Icons.SKIP_NEXT_ROUNDED, icon_size=32, on_click=lambda e: page.run_task(siguiente_cancion, e)),
            btn_ver_cola,
        ],
        alignment=ft.MainAxisAlignment.CENTER,
        spacing=0,
    )

    fila_controles_derechos = ft.Row(
        [btn_aleatorio, btn_repetir],
        spacing=0,
        tight=True,
    )

    
    reproductor_minimizado = False

    def toggle_minimizar_reproductor(e=None):
        nonlocal reproductor_minimizado, panel_lyrics_abierto, panel_cola_abierto, panel_caratula_abierto
        reproductor_minimizado = not reproductor_minimizado

        # Ocultar o mostrar las filas del reproductor
        fila_titulo_reproductor.visible = not reproductor_minimizado
        slider_progreso.visible = not reproductor_minimizado
        fila_controles_centrales.visible = not reproductor_minimizado
        fila_controles_derechos.visible = not reproductor_minimizado

        # Si se minimiza, cerrar también lyrics y cola para que no ocupen espacio
        if reproductor_minimizado:
            panel_caratula_abierto = False
            panel_caratula.visible = False
            if panel_lyrics_abierto:
                panel_lyrics_abierto = False
                panel_lyrics.visible = False
                btn_ver_lyrics.icon = ft.Icons.LYRICS_OUTLINED
                btn_ver_lyrics.icon_color = None
            if panel_cola_abierto:
                panel_cola_abierto = False
                panel_cola.visible = False
                btn_ver_cola.icon_color = None

            btn_minimizar_reproductor.icon = ft.Icons.KEYBOARD_ARROW_UP_ROUNDED
            btn_minimizar_reproductor.tooltip = "Mostrar reproductor"
            barra_reproductor.padding = ft.Padding.symmetric(horizontal=10, vertical=2)
        else:
            btn_minimizar_reproductor.icon = ft.Icons.KEYBOARD_ARROW_DOWN_ROUNDED
            btn_minimizar_reproductor.tooltip = "Ocultar reproductor"
            barra_reproductor.padding = ft.Padding.only(left=14, right=14, top=8, bottom=10)

        page.update()

    btn_minimizar_reproductor = ft.IconButton(
        icon=ft.Icons.KEYBOARD_ARROW_DOWN_ROUNDED,
        icon_size=24,
        icon_color=ft.Colors.GREY_400,
        tooltip="Ocultar reproductor",
        on_click=toggle_minimizar_reproductor,
    )

    barra_reproductor = ft.Container(
        padding=ft.Padding.only(left=14, right=14, top=6, bottom=10),
        margin=ft.Margin.only(left=6, right=6, bottom=6),
        bgcolor="#181818",
        border_radius=14,
        border=ft.Border.all(1, "#282828"),
        shadow=ft.BoxShadow(blur_radius=16, color=ft.Colors.BLACK_87),
        content=ft.Column([
            barra_carga_stream,
            panel_caratula,
            panel_lyrics,
            panel_cola,
            fila_titulo_reproductor,
            slider_progreso,
            ft.Row([
                btn_minimizar_reproductor,
                fila_controles_centrales,
                fila_controles_derechos,
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
        ], spacing=2),
    )

    _sensor_bt_audio = None

    async def _pausar_por_desconexion_auriculares():
        nonlocal esta_reproduciendo, pausado_por_usuario
        if not esta_reproduciendo or not ajustes["pausa_auriculares"]:
            return
        pausado_por_usuario = True
        esta_reproduciendo = False
        try:
            if video_player:
                await video_player.pause()
            elif audio_player:
                await audio_player.pause()
        except Exception:
            pass
        btn_play_pause.icon = ft.Icons.PLAY_CIRCLE_FILLED_ROUNDED
        btn_play_pause_coche.icon = ft.Icons.PLAY_CIRCLE_FILLED_ROUNDED
        if not app_en_segundo_plano:
            page.update()
        await actualizar_notificacion_bloqueo()

    def _crear_wav_silencio_sensor():
        """Genera un WAV silencioso de 1s para mantener WakeLock, AudioFocus y ACTION_AUDIO_BECOMING_NOISY."""
        import wave
        ruta_wav = os.path.join(raiz_assets, ".bt_sensor_silence.wav")
        if not os.path.isfile(ruta_wav):
            with wave.open(ruta_wav, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(8000)
                wf.writeframes(b"\x00\x00" * 8000)
        return ruta_wav

    async def _on_sensor_bt_state(e: fta.AudioStateChangeEvent):
        if e.state == fta.AudioState.PAUSED and esta_reproduciendo and not pausado_por_usuario and not cambiando_pista:
            await _pausar_por_desconexion_auriculares()

    async def _vigilar_desconexion_bluetooth():
        """Mantiene activo el WakeLock, AudioFocus y receptor nativo de auriculares en Android."""
        nonlocal _sensor_bt_audio
        if not es_android or not video_player:
            return
        try:
            ruta_silencio = await asyncio.to_thread(_crear_wav_silencio_sensor)
        # REEMPLAZA ESTE BLOQUE EN _vigilar_desconexion_bluetooth():
            try:
                ctx_sensor = fta.AudioContext(
                    respect_silence=False,
                    stay_awake=True,
                )
            except TypeError:
                ctx_sensor = fta.AudioContext(
                    respect_silence=False,
                )



            _sensor_bt_audio = fta.Audio(
                src=ruta_silencio,
                autoplay=False,
                volume=0.0,
                release_mode=fta.ReleaseMode.LOOP,
                context=ctx_sensor,
                on_state_change=_on_sensor_bt_state,
            )
            page.services.append(_sensor_bt_audio) if hasattr(page, "services") else page.overlay.append(_sensor_bt_audio)
            page.update()

            estaba_activo = False
            while True:
                await asyncio.sleep(0.5)
                debe_estar_activo = bool(esta_reproduciendo and not pausado_por_usuario)
                if debe_estar_activo and not estaba_activo:
                    try:
                        await _sensor_bt_audio.play()
                    except Exception:
                        pass
                elif not debe_estar_activo and estaba_activo:
                    try:
                        await _sensor_bt_audio.pause()
                    except Exception:
                        pass
                estaba_activo = debe_estar_activo
        except Exception:
            pass




    async def _vigilar_salidas_audio():
        """Pregunta a Android qué auriculares hay; si desaparecen todos, pausa."""
        # Cableados (3, 4, 22), Bluetooth (8, 26, 27) y audífonos (23)
        tipos_auricular = {3, 4, 8, 22, 23, 26, 27}
        try:
            import jnius
            app = jnius.autoclass("android.app.ActivityThread").currentApplication()
            gestor = jnius.cast("android.media.AudioManager", app.getSystemService("audio"))

            def _hay_auriculares():
                return any(d.getType() in tipos_auricular for d in gestor.getDevices(2))

            habia = _hay_auriculares()
        except Exception as ex:
            _aviso(f"No puedo detectar los auriculares: {str(ex)[:90]}")
            return
        while True:
            await asyncio.sleep(0.4)
            try:
                hay = _hay_auriculares()
                if habia and not hay:
                    await _pausar_por_desconexion_auriculares()
                habia = hay
            except Exception:
                pass

    async def inicializar_app():
        limpiar_temporales_stream()
        _cargar_ajustes()
        _cargar_historial_disco()        
        
        actualizar_lista_historial_ui() 
        generar_sugerencias_historial()
        page.run_task(_precalentar_para_ti_bg)
        permisos_solicitados = [
            fph.Permission.AUDIO,
            fph.Permission.MANAGE_EXTERNAL_STORAGE,
            fph.Permission.STORAGE,
            fph.Permission.IGNORE_BATTERY_OPTIMIZATIONS,
        ]
        if hasattr(fph.Permission, "BLUETOOTH_CONNECT"):
            permisos_solicitados.append(fph.Permission.BLUETOOTH_CONNECT)

        for p in permisos_solicitados:
            try:
                await permisos.request(p)
            except Exception:
                pass


        try:
            await notificaciones.request_permissions()
        except Exception:
            pass


        # carpeta_guardada = await prefs.get("ultima_carpeta")
        # if carpeta_guardada and os.path.isdir(carpeta_guardada):
            # establecer_carpeta(carpeta_guardada)
            # # return # ESTO ES PARA PROBAR EN WINDOWS 

        # carpeta_music = os.path.join(raiz_storage, "Music")
        # try:
            # if os.path.isdir(carpeta_music) and os.listdir(carpeta_music):
                # establecer_carpeta(carpeta_music)
                # # return # ESTO ES PARA PROBAR EN WINDOWS
        # except Exception:
            # pass
        # escanear_canciones()
        nonlocal modo_aleatorio, modo_repetir, transicion_activa, segundos_transicion  # <-- Añade las dos nuevas variables aquí
        if await prefs.get("modo_aleatorio"):
            toggle_aleatorio()
        rep_guardado = await prefs.get("modo_repetir")
        if rep_guardado in ("all", "one", "none") and rep_guardado != modo_repetir:
            while modo_repetir != rep_guardado:
                toggle_repetir()

        # --- PEGA AQUÍ EL BLOQUE OPCIONAL ---
        trans_guardada = await prefs.get("transicion_activa")
        if trans_guardada is not None:
            transicion_activa = bool(trans_guardada)
            switch_transicion.value = transicion_activa
            lbl_estado_transicion.value = (
                "Transición conectada (se aplicará a todas tus listas)"
                if transicion_activa
                else "Transición desconectada"
            )
            lbl_estado_transicion.color = "#81C8A0" if transicion_activa else ft.Colors.GREY_400

        _poner_tipo_transicion(await prefs.get("tipo_transicion") or "suave")

        seg_guardados = await prefs.get("segundos_transicion")
        if seg_guardados:
            segundos_transicion = int(seg_guardados)
            slider_segundos_transicion.value = segundos_transicion
            lbl_segundos_transicion.value = f"Duración de transición: {segundos_transicion}s"
        # ------------------------------------

        carpeta_guardada = await prefs.get("ultima_carpeta")
        if page.web:
            # El puerto cambia en cada arranque y el navegador olvida: se lee del disco
            try:
                with open(ruta_ultima, encoding="utf-8") as fh:
                    carpeta_guardada = fh.read().strip()
            except OSError:
                pass
        carpeta_music = os.path.join(raiz_storage, "Music")


        if carpeta_guardada and os.path.isdir(carpeta_guardada):
            establecer_carpeta(carpeta_guardada)
        elif os.path.isdir(carpeta_music) and os.listdir(carpeta_music):
            establecer_carpeta(carpeta_music)
        else:
            escanear_canciones()
            
        ultima_cancion = await prefs.get("ultima_cancion")
        ultima_pos = await prefs.get("ultima_posicion_ms")
        if ultima_cancion and ultima_cancion in canciones_locales and not page.web:
            pos_ms = int(ultima_pos or 0)
            _anotar_posicion(0)
            await reproducir_indice(canciones_locales.index(ultima_cancion))
            if pos_ms > 0:
                # Saltar solo cuando el reproductor ya esté sonando
                limite = time.monotonic() + 5.0
                while pos_activa_ms <= 0 and time.monotonic() < limite:
                    await asyncio.sleep(0.1)
                try:
                    await _saltar_a(pos_ms)
                except Exception:
                    pass
            actualizar_lista_ui()

        # page.run_task(cargar_radios)
        # if await prefs.get("spotify_sp_dc"):
            # page.run_task(cargar_playlists_spotify)
        if es_android:
            page.run_task(_vigilar_desconexion_bluetooth)
            page.run_task(_vigilar_salidas_audio)
        page.run_task(cargar_radios)
        if await _leer_sp_dc_guardado():
            lbl_estado_spotify.value = "Reconectando con Spotify..."
            page.update()
            page.run_task(cargar_playlists_spotify)


    ruta_para_ti = os.path.join(raiz_assets, ".para_ti.json")

    def _con_cache(clave, funcion):
        def _envuelta(artistas):
            k = clave + "_".join(sorted(x.lower() for x in artistas))
            guardada = cache_colas_para_ti.get(k)
            if guardada and time.monotonic() < guardada[1]:
                return list(guardada[0])
            cola = funcion(artistas)
            if cola:
                cache_colas_para_ti[k] = (list(cola), time.monotonic() + 3600)
            return cola
        return _envuelta

    _obtener_radar_novedades = _con_cache("radar_", _obtener_radar_novedades)
    _obtener_sesiones_nuevas_favoritos = _con_cache("sesiones_", _obtener_sesiones_nuevas_favoritos)

    _buscar_cola_red = _buscar_cola

    def _buscar_cola(consulta, modo):
        k = f"q_{modo}_{consulta}"
        guardada = cache_colas_para_ti.get(k)
        if guardada and time.monotonic() < guardada[1]:
            return list(guardada[0])
        cola = _buscar_cola_red(consulta, modo)
        if cola:
            cache_colas_para_ti[k] = (list(cola), time.monotonic() + 3600)
        return cola

    async def _precalentar_para_ti_bg():
        # 1) Al instante: las listas guardadas la última vez
        fecha = time.time()
        try:
            with open(ruta_para_ti, encoding="utf-8") as fh:
                datos = json.load(fh)
            # Pasadas 12 h se descartan para que las listas se renueven
            if time.time() - datos["fecha"] < 43200:
                fecha = datos["fecha"]
                for k, cola in datos["listas"].items():
                    cola = [tuple(x) if isinstance(x, list) else x for x in cola]
                    cache_colas_para_ti[k] = (cola, time.monotonic() + 3600)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        # 2) En segundo plano: cada lista y, en cuanto llega, el audio de su primera canción
        artistas = _extraer_artistas_favoritos()
        turno_listas = asyncio.Semaphore(3)
        turno_audio = asyncio.Semaphore(1)   # de una en una para no frenar lo que pulses

        async def _preparar(funcion, *args):
            try:
                async with turno_listas:
                    cola = await asyncio.to_thread(funcion, *args)
                if cola:
                    async with turno_audio:
                        await asyncio.to_thread(_resolver_directo, cola[0][0])
            except Exception:
                pass

        trabajos = [_preparar(_obtener_top_spotify_es)]
        grupos = list(listas_para_precargar)
        if artistas:
            top = list(artistas[:3])
            grupos = [top] + [[x] for x in top] + grupos
            trabajos.append(_preparar(_obtener_radar_novedades, list(artistas)))
            trabajos.append(_preparar(_obtener_sesiones_nuevas_favoritos, list(artistas)))
        trabajos += [_preparar(_obtener_canciones_sueltas_spotify, list(g)) for g in grupos]
        def _guardar_listas():
            try:
                copia = dict(cache_colas_para_ti)
                with open(ruta_para_ti + ".tmp", "w", encoding="utf-8") as fh:
                    json.dump({"fecha": fecha, "listas": {k: v[0] for k, v in copia.items()}}, fh)
                os.replace(ruta_para_ti + ".tmp", ruta_para_ti)
            except (OSError, TypeError):
                pass

        await asyncio.gather(*trabajos)
        _guardar_listas()
        # Listas por búsqueda: de una en una y guardando cada una
        for consulta, modo in list(consultas_para_precargar):
            await _preparar(_buscar_cola, consulta, modo)
            _guardar_listas()




    page.add(
        ft.SafeArea(
            expand=True,
            content=ft.Column([tabs, contenedor_video_mini, barra_reproductor], expand=True, spacing=0)
        )
    )


    page.run_task(inicializar_app)


raiz_assets = "/storage/emulated/0" if os.path.exists("/storage/emulated/0") else os.path.abspath("descargas")
os.makedirs(raiz_assets, exist_ok=True)
try:
    puerto_web = int(os.environ.get("PORT", "7860" if os.environ.get("SPACE_ID") else "0"))
    if puerto_web > 0:
        ft.run(main, assets_dir=raiz_assets, view=ft.AppView.WEB_BROWSER, host="0.0.0.0", port=puerto_web)
    else:
        ft.run(main, assets_dir=raiz_assets)
finally:
    carpeta_cache_final = os.path.join(raiz_assets, ".stream_cache")
    if os.path.isdir(carpeta_cache_final):
        for f in os.listdir(carpeta_cache_final):
            try:
                os.remove(os.path.join(carpeta_cache_final, f))
            except Exception:
                pass






