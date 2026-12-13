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


try:
    import certifi
    os.environ["SSL_CERT_FILE"] = certifi.where()
    os.environ["REQUESTS_CA_BUNDLE"] = certifi.where()
except Exception:
    pass
ssl._create_default_https_context = ssl._create_unverified_context


try:
    import flet_video as ftv
except ImportError:
    ftv = None


from concurrent.futures import ThreadPoolExecutor

def main(page: ft.Page):
    page.title = "AR Player"
    page.vertical_alignment = ft.MainAxisAlignment.CENTER
    page.theme_mode = ft.ThemeMode.DARK
    page.padding = 0

    permisos = fph.PermissionHandler()
    prefs = ft.SharedPreferences()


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


    notificaciones = ftn.Notifications(on_action=manejar_accion_notificacion)
    page.services.append(notificaciones) if hasattr(page, "services") else page.overlay.append(notificaciones)

    async def _enviar_notificacion_async(titulo, ruta_caratula, reproduciendo, progreso_ms=0, duracion_ms=0, con_delay=True):
        nonlocal ultima_caratula_cache
        if con_delay:
            await asyncio.sleep(0.1)

        texto_boton = "❚❚" if reproduciendo else "▶"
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

        es_directo = (lbl_tiempo.value == "EN DIRECTO") or duracion_ms <= 0
        max_prog = 0 if es_directo else int(duracion_ms // 1000)
        val_prog = 0 if es_directo else min(int(progreso_ms // 1000), max_prog)
        texto_cuerpo = (
            "En directo" if es_directo
            else f"{formatear_tiempo(progreso_ms)} / {formatear_tiempo(duracion_ms)}"
        )

        barra_android = (
            ftn.AndroidProgress(value=val_prog, max=max_prog)
            if (max_prog > 0 and hasattr(ftn, "AndroidProgress"))
            else None
        )

        # Forzar estilo expandido / multimedia en Android para evitar tener que pulsar la flecha
        extra_opts = {}
        if hasattr(ftn, "AndroidNotificationStyle") and hasattr(ftn.AndroidNotificationStyle, "MEDIA"):
            extra_opts["style"] = ftn.AndroidNotificationStyle.MEDIA

        android_opts = ftn.AndroidOptions(
            ongoing=reproduciendo,
            silent=True,
            only_alert_once=True,
            large_icon=large_icon,
            progress=barra_android,
            category=ftn.AndroidCategory.TRANSPORT,
            visibility=ftn.AndroidVisibility.PUBLIC,
            priority=ftn.AndroidPriority.MAX,
            **extra_opts,
        )


        try:
            await asyncio.wait_for(
                notificaciones.show(
                    id=1001,
                    title=titulo,
                    body=texto_cuerpo if reproduciendo else f"En pausa • {texto_cuerpo}",
                    actions=[
                        ftn.NotificationAction(
                            id="prev",
                            title="Anterior",
                            cancel_notification=False,
                            foreground=False,
                            require_authentication=False,
                        ),
                        ftn.NotificationAction(
                            id="play_pause",
                            title="Pausar" if reproduciendo else "Reproducir",
                            cancel_notification=False,
                            foreground=False,
                            require_authentication=False,
                        ),
                        ftn.NotificationAction(
                            id="next",
                            title="Siguiente",
                            cancel_notification=False,
                            foreground=False,
                            require_authentication=False,
                        ),
                    ],
                    options=ftn.NotificationOptions(android=android_opts),
                ),
                timeout=5.0,
            )
        except Exception:
            pass




    async def actualizar_notificacion_bloqueo(titulo_custom=None, caratula_custom=None, progreso_ms=None, duracion_ms=None):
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

        p_ms = int(progreso_ms if progreso_ms is not None else (slider_progreso.value or 0))
        d_ms = int(duracion_ms if duracion_ms is not None else (slider_progreso.max if slider_progreso.max > 100 else 0))

        if tarea_notif_pendiente and not tarea_notif_pendiente.done():
            tarea_notif_pendiente.cancel()

        tarea_notif_pendiente = page.run_task(
            _enviar_notificacion_async,
            titulo,
            ruta_caratula,
            esta_reproduciendo,
            p_ms,
            d_ms,
            progreso_ms is None,
        )


    
    page.services.append(permisos) if hasattr(page, "services") else page.overlay.append(permisos)

    raiz_storage = "/storage/emulated/0" if os.path.exists("/storage/emulated/0") else os.path.abspath(".")
    ruta_actual = os.path.join(raiz_storage, "Download") if os.path.exists("/storage/emulated/0") else os.path.join(raiz_storage, "descargas")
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
                video_player.update()
            lbl_ruta_actual.value = formatear_ruta_corta(ruta_actual)
            page.run_task(prefs.set, "ultima_carpeta", nueva_ruta)
            cola_autodj.clear()
            escanear_canciones()
            status_text.value = f"Carpeta: {os.path.basename(ruta_actual)}"
        else:
            status_text.value = "No se pudo acceder a la carpeta."
        page.update()




    async def abrir_selector_carpeta(e=None):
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
    arrastrando_slider = False

    lbl_cancion_actual = ft.Text("Ninguna canción", weight=ft.FontWeight.BOLD, size=14, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
    lbl_tiempo = ft.Text("00:00 / 00:00", size=12)
    slider_progreso = ft.Slider(min=0, max=100, value=0, expand=True)
    btn_play_pause = ft.IconButton(icon=ft.Icons.PLAY_ARROW, icon_size=32)
    lista_canciones_ui = ft.ListView(expand=True, spacing=4)

    def formatear_tiempo(ms):
        if not ms or ms < 0:
            return "00:00"
        s = int(ms // 1000)
        return f"{s // 60:02d}:{s % 60:02d}"

    async def on_position_changed(e: fta.AudioPositionChangeEvent):
        nonlocal ultimo_guardado_pos, ultima_notif_progreso
        if lbl_tiempo.value == "EN DIRECTO":
            return
        pos_ms = e.position.in_milliseconds if hasattr(e.position, "in_milliseconds") else int(e.position or 0)
        pos_ms = max(0, pos_ms)
        if not arrastrando_slider and slider_progreso.max > 0:
            slider_progreso.value = min(pos_ms, slider_progreso.max)
            lbl_tiempo.value = f"{formatear_tiempo(pos_ms)} / {formatear_tiempo(slider_progreso.max)}"
            ahora = time.monotonic()
            if esta_reproduciendo and (ahora - ultimo_guardado_pos) >= 3.0:
                ultimo_guardado_pos = ahora
                page.run_task(guardar_estado_reproduccion, pos_ms)
            if panel_lyrics_abierto and lineas_lrc_actuales:
                actualizar_resaltado_lyrics(pos_ms)
            if esta_reproduciendo and (ahora - ultima_notif_progreso) >= 1.0:
                ultima_notif_progreso = ahora
                page.run_task(actualizar_notificacion_bloqueo, progreso_ms=pos_ms, duracion_ms=slider_progreso.max)
            if tabs.selected_index == 8:
                slider_progreso_coche.max = slider_progreso.max
                slider_progreso_coche.value = slider_progreso.value
                lbl_tiempo_coche.value = lbl_tiempo.value
            if not app_en_segundo_plano:
                page.update()



    
    async def on_duration_changed(e: fta.AudioDurationChangeEvent):
        dur_ms = e.duration.in_milliseconds if hasattr(e.duration, "in_milliseconds") else int(e.duration or 0)
        if dur_ms > 0:
            slider_progreso.max = dur_ms
            lbl_tiempo.value = f"{formatear_tiempo(slider_progreso.value)} / {formatear_tiempo(dur_ms)}"
            if not app_en_segundo_plano:
                page.update()
       

    cambiando_pista = False
    ignorar_estados_hasta = 0.0

    async def on_state_changed(e: fta.AudioStateChangeEvent):
        nonlocal esta_reproduciendo
        ahora = time.monotonic()
        if e.state == fta.AudioState.COMPLETED:
            if cambiando_pista or ahora < ignorar_estados_hasta:
                return
            await siguiente_cancion(None, auto=True)
        elif e.state == fta.AudioState.PLAYING:
            esta_reproduciendo = True
            btn_play_pause.icon = ft.Icons.PAUSE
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
            btn_play_pause.icon = ft.Icons.PLAY_ARROW
            btn_play_pause_coche.icon = ft.Icons.PLAY_CIRCLE_FILLED_ROUNDED
            page.run_task(guardar_estado_reproduccion, slider_progreso.value)
            if not app_en_segundo_plano:
                page.update()
            page.run_task(actualizar_notificacion_bloqueo)






    
    app_en_segundo_plano = False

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

    videos_yt_actuales = []
    indice_video_yt = -1
    reproduccion_lock = asyncio.Lock()
    token_reproduccion = 0
    modo_video_yt = False
    playlist_local_cargada = False

  

    modo_aleatorio = False
    modo_repetir = "all"  # Opciones: "all" (lista), "one" (una), "none" (no repetir)


    def toggle_repetir(e=None):
        nonlocal modo_repetir
        ciclo = {"all": "one", "one": "none", "none": "all"}
        modo_repetir = ciclo[modo_repetir]

        if modo_repetir == "one":
            btn_repetir.icon = ft.Icons.REPEAT_ONE_ROUNDED
            btn_repetir.icon_color = ft.Colors.AMBER_300
            btn_repetir.tooltip = "Repetir: Canción actual"
        elif modo_repetir == "all":
            btn_repetir.icon = ft.Icons.REPEAT_ROUNDED
            btn_repetir.icon_color = ft.Colors.AMBER_300
            btn_repetir.tooltip = "Repetir: Toda la lista"
        else:
            btn_repetir.icon = ft.Icons.REPEAT_ROUNDED
            btn_repetir.icon_color = ft.Colors.GREY_500
            btn_repetir.tooltip = "Repetir: Desactivado"

        page.run_task(prefs.set, "modo_repetir", modo_repetir)
        page.update()

    
    async def reproducir_indice(indice):
        nonlocal indice_actual, esta_reproduciendo, cambiando_pista, ignorar_estados_hasta, token_reproduccion, titulo_stream_actual, url_stream_actual, modo_video_yt

        if not canciones_locales or indice < 0 or indice >= len(canciones_locales):
            return

        token_reproduccion += 1
        mi_token = token_reproduccion
        indice_actual = indice
        url_stream_actual = None
        titulo_stream_actual = None
        modo_video_yt = False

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
        if tabs.selected_index == 8:
            actualizar_vista_coche()

        if not app_en_segundo_plano:
            actualizar_lista_ui()

        await asyncio.sleep(0.12)
        if mi_token != token_reproduccion:
            return

        async with reproduccion_lock:
            if mi_token != token_reproduccion:
                return

            cambiando_pista = True
            ignorar_estados_hasta = time.monotonic() + 1.5

            if os.path.exists("/storage/emulated/0"):
                ruta_completa = os.path.join(ruta_actual, nombre)
            else:
                rel = os.path.relpath(os.path.join(ruta_actual, nombre), raiz_assets).replace("\\", "/")
                ruta_completa = f"/{rel}"

            try:
                try:
                    await audio_player.pause()
                except Exception:
                    pass

                if video_player:
                    configurar_modo_visual_video(False)
                    modo_video_yt = False
                    await video_player.pause()
                    video_player.playlist = [ftv.VideoMedia(resource=ruta_completa)]
                    video_player.update()
                    await asyncio.sleep(0.08)
                    if mi_token != token_reproduccion:
                        return
                    await video_player.jump_to(0)
                    await video_player.play()
                    if pitch_porcentaje != 0.0:
                        _aplicar_pitch_al_motor()
                    esta_reproduciendo = True
                    btn_play_pause.icon = ft.Icons.PAUSE
                    btn_play_pause_coche.icon = ft.Icons.PAUSE_CIRCLE_FILLED_ROUNDED
                else:
                    audio_player.src = ruta_completa
                    audio_player.update()
                    await asyncio.sleep(0.05)
                    await asyncio.wait_for(audio_player.play(), timeout=5.0)
                    if pitch_porcentaje != 0.0:
                        _aplicar_pitch_al_motor()
                    esta_reproduciendo = True
                    btn_play_pause.icon = ft.Icons.PAUSE
                    btn_play_pause_coche.icon = ft.Icons.PAUSE_CIRCLE_FILLED_ROUNDED

                if not app_en_segundo_plano:
                    page.update()

                registrar_en_historial(os.path.splitext(nombre)[0], "local", os.path.join(ruta_actual, nombre))
                await actualizar_notificacion_bloqueo()
            finally:
                await asyncio.sleep(0.3)
                if mi_token == token_reproduccion:
                    cambiando_pista = False
                    ignorar_estados_hasta = time.monotonic() + 0.6

    async def toggle_play_pause(e):
        nonlocal esta_reproduciendo
        if not modo_video_yt and (indice_actual < 0 or indice_actual >= len(canciones_locales)):
            if canciones_locales:
                await reproducir_indice(0)
            return
        if video_player:
            if esta_reproduciendo:
                await video_player.pause()
                esta_reproduciendo = False
            else:
                await video_player.play()
                esta_reproduciendo = True
            btn_play_pause.icon = ft.Icons.PAUSE if esta_reproduciendo else ft.Icons.PLAY_ARROW
            btn_play_pause_coche.icon = ft.Icons.PAUSE_CIRCLE_FILLED_ROUNDED if esta_reproduciendo else ft.Icons.PLAY_CIRCLE_FILLED_ROUNDED
            if not app_en_segundo_plano:
                page.update()
            await actualizar_notificacion_bloqueo()
        else:
            if esta_reproduciendo:
                await audio_player.pause()
            else:
                await audio_player.play()



    btn_repetir = ft.IconButton(
        icon=ft.Icons.REPEAT_ROUNDED,
        icon_size=22,
        icon_color=ft.Colors.AMBER_300,
        tooltip="Repetir: Toda la lista",
        on_click=toggle_repetir,
    )

    async def siguiente_cancion(e, auto=False):
        nonlocal indice_video_yt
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

            if modo_aleatorio and total > 1:
                candidatos = [i for i in range(total) if i != base]
                await reproducir_indice(random.choice(candidatos))
                return

            if auto and modo_repetir == "none" and (base + 1) >= total:
                return

            await reproducir_indice((base + 1) % total)

    async def anterior_cancion(e):
        nonlocal indice_video_yt
        if modo_video_yt and videos_yt_actuales:
            anterior_idx = (indice_video_yt - 1) % len(videos_yt_actuales)
            indice_video_yt = anterior_idx
            v_url, titulo = videos_yt_actuales[indice_video_yt]
            await reproducir_video_youtube(v_url, titulo, idx_lista=indice_video_yt)
            return

        if canciones_locales:
            total = len(canciones_locales)
            base = indice_actual if 0 <= indice_actual < total else 0
            if modo_aleatorio and total > 1:
                candidatos = [i for i in range(total) if i != base]
                await reproducir_indice(random.choice(candidatos))
            else:
                await reproducir_indice((base - 1) % total)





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
                ctx = ssl._create_unverified_context()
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
        nonlocal filtro_biblioteca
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

    def escanear_canciones(e=None):
        nonlocal canciones_locales, indice_actual, playlist_local_cargada
        exts = (".m4a", ".mp3", ".webm", ".opus", ".ogg", ".wav", ".flac", ".aac")
        try:
            archivos = [
                f for f in os.listdir(ruta_actual)
                if os.path.isfile(os.path.join(ruta_actual, f)) and f.lower().endswith(exts)
            ]
            archivos.sort(key=lambda x: os.path.getmtime(os.path.join(ruta_actual, x)), reverse=True)
            canciones_locales = archivos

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
                        leading=ft.Icon(ft.Icons.FOLDER, size=14, color=ft.Colors.AMBER_300),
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
                                color=ft.Colors.AMBER_300,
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


 

    def actualizar_lista_ui():
        lista_canciones_ui.controls.clear()
        for i, archivo in enumerate(canciones_locales):
            if filtro_biblioteca and filtro_biblioteca not in archivo.lower():
                continue

            es_actual = (i == indice_actual)
            ruta_caratula = obtener_caratula(archivo)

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
                                content=ft.Icon(ft.Icons.GRAPHIC_EQ, size=22, color=ft.Colors.AMBER_300),
                            ),
                        ]
                    ) if es_actual else img,
                )
            else:
                miniatura = ft.Container(
                    width=44,
                    height=44,
                    border_radius=6,
                    bgcolor=ft.Colors.AMBER_400 if es_actual else ft.Colors.GREY_800,
                    alignment=ft.Alignment.CENTER,
                    content=ft.Icon(
                        ft.Icons.GRAPHIC_EQ if es_actual else ft.Icons.MUSIC_NOTE,
                        size=22,
                        color=ft.Colors.BLACK if es_actual else ft.Colors.WHITE,
                    ),
                )

            fila_cancion = ft.Container(
                bgcolor=ft.Colors.with_opacity(0.22, ft.Colors.AMBER_400) if es_actual else ft.Colors.TRANSPARENT,
                border=ft.Border.all(1.5, ft.Colors.AMBER_400) if es_actual else None,
                border_radius=8,
                padding=ft.Padding.symmetric(horizontal=6, vertical=2),
                content=ft.ListTile(
                    dense=True,
                    content_padding=ft.Padding.all(0),
                    leading=miniatura,
                    title=ft.Text(
                        os.path.splitext(archivo)[0],
                        size=13 if es_actual else 12,
                        weight=ft.FontWeight.BOLD if es_actual else None,
                        color=ft.Colors.AMBER_300 if es_actual else ft.Colors.WHITE,
                        max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    ),
                    subtitle=ft.Text("▶ Reproduciendo ahora", size=10, color=ft.Colors.AMBER_200) if es_actual else None,
                    on_click=lambda e, idx=i: page.run_task(reproducir_indice, idx),
                ),
            )
            lista_canciones_ui.controls.append(fila_cancion)
        page.update()



    
           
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
        def _agregar():
            log_column.controls.append(ft.Text(mensaje, size=12, selectable=True))
            if len(log_column.controls) > 150:
                log_column.controls = log_column.controls[-150:]
        ui_sync(_agregar)

    def _descargar_bytes_url(url_img):
        if not url_img:
            return None
        ctx = ssl._create_unverified_context()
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
            dominio = "://apple.com"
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
                "nocheckcertificate": True,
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
        if descarga_en_curso:
            log("⚠ Ya hay una descarga en curso. Espera a que termine.")
            return

        descarga_en_curso = True
        try:
            os.makedirs(ruta_actual, exist_ok=True)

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
                'nocheckcertificate': True,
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
                carpeta_caratulas = os.path.join(ruta_actual, ".caratulas")
                os.makedirs(carpeta_caratulas, exist_ok=True)

                ydl_opts = {
                    'format': 'bestaudio[ext=m4a]/bestaudio/best',
                    'noplaylist': True,
                    'outtmpl': {
                        'default': f'{ruta_actual}/%(title)s.m4a',
                        'thumbnail': f'{carpeta_caratulas}/%(title)s.%(ext)s',
                    },
                    'writethumbnail': True,
                    'ignoreerrors': False,
                    'abort_on_error': False,
                    'quiet': True,
                    'no_warnings': True,
                    'nocheckcertificate': True,
                    'retries': 3,
                    'fragment_retries': 3,
                }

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
                        with ui_lock:
                            exitosas += 1
                        log(f"✔ Descarga finalizada (.m4a): {titulo_real}")
                except BaseException as e:
                    with ui_lock:
                        fallidas += 1
                    msg_error = str(e).replace("ERROR: ", "").strip() or "Error desconocido"
                    log(f"✖ Falló ({titulo_previo}): {msg_error[:75]}")
                finally:
                    with ui_lock:
                        completadas += 1
                        c_snap, e_snap, f_snap = completadas, exitosas, fallidas
                    def _prog():
                        progress_bar.value = c_snap / total
                        status_text.value = f"Progreso: {c_snap}/{total} (✔ {e_snap} | ✖ {f_snap})"
                    ui_sync(_prog)

            with ThreadPoolExecutor(max_workers=max_hilos) as executor:
                futures = [executor.submit(descargar_una, item) for item in urls_videos]
                for f in futures:
                    try:
                        f.result()
                    except BaseException:
                        pass

            def _fin_total():
                escanear_canciones()
                status_text.value = f"¡Finalizado! ✔ {exitosas} descargadas | ✖ {fallidas} fallidas"
                btn_descargar.disabled = False
            ui_sync(_fin_total)
        finally:
            descarga_en_curso = False


    def iniciar_descarga_desde_busqueda(url_destino, hilos):
        url_input.value = url_destino
        tabs.selected_index = 2
        page.update()
        threading.Thread(target=descargar_playlist, args=(url_destino, hilos), daemon=True).start()

    def iniciar_click(e):
        url = url_input.value.strip()
        if not url:
            status_text.value = "Por favor, introduce un enlace válido."
            page.update()
            return
        max_hilos = os.cpu_count() or 4
        threading.Thread(target=descargar_playlist, args=(url, max_hilos), daemon=True).start()

    btn_descargar = ft.Button("Descargar Todo", icon=ft.Icons.DOWNLOAD, on_click=iniciar_click)

    # escanear_canciones()  
    btn_caratulas = ft.Button("Carátulas", icon=ft.Icons.IMAGE_SEARCH, on_click=iniciar_descarga_caratulas)
    btn_lyrics = ft.Button("Lyrics", icon=ft.Icons.LYRICS, on_click=iniciar_descarga_lyrics)

    vista_biblioteca = ft.Container(
        padding=ft.Padding.symmetric(horizontal=12, vertical=8),
        expand=True,
        content=ft.Column([
            ft.Row([
                ft.Button("Elegir carpeta", icon=ft.Icons.FOLDER_OPEN, on_click=lambda _: page.run_task(abrir_selector_carpeta)),
                btn_caratulas,
                btn_lyrics,
                ft.IconButton(icon=ft.Icons.REFRESH, tooltip="Actualizar", on_click=escanear_canciones),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, wrap=True),
            ft.Row([ft.Icon(ft.Icons.FOLDER, size=14, color=ft.Colors.GREY_400), lbl_ruta_actual]),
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
            btn_fuente_busqueda.icon_color = ft.Colors.GREEN_400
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


    async def on_video_position_change(e):
        nonlocal ultimo_guardado_pos
        if lbl_tiempo.value == "EN DIRECTO":
            return
        pos_ms = e.data.in_milliseconds if hasattr(e.data, "in_milliseconds") else int(e.data or 0)
        pos_ms = max(0, pos_ms)  # <--- CAMBIO: Evita que pos_ms sea negativo (-187)
        if not arrastrando_slider and slider_progreso.max > 0:
            slider_progreso.value = min(pos_ms, slider_progreso.max)
            lbl_tiempo.value = f"{formatear_tiempo(pos_ms)} / {formatear_tiempo(slider_progreso.max)}"
            ahora = time.monotonic()
            if esta_reproduciendo and not modo_video_yt and (ahora - ultimo_guardado_pos) >= 3.0:
                ultimo_guardado_pos = ahora
                page.run_task(guardar_estado_reproduccion, pos_ms)
            if panel_lyrics_abierto and lineas_lrc_actuales:
                actualizar_resaltado_lyrics(pos_ms)
            nonlocal ultima_notif_progreso
            if esta_reproduciendo and (ahora - ultima_notif_progreso) >= 1.0:
                ultima_notif_progreso = ahora
                page.run_task(actualizar_notificacion_bloqueo, progreso_ms=pos_ms, duracion_ms=slider_progreso.max)
            if tabs.selected_index == 8:
                slider_progreso_coche.max = slider_progreso.max
                slider_progreso_coche.value = slider_progreso.value
                lbl_tiempo_coche.value = lbl_tiempo.value
            if not app_en_segundo_plano:
                page.update()
            if not app_en_segundo_plano:
                page.update()



    async def on_video_duration_change(e):
        dur_ms = e.data.in_milliseconds if hasattr(e.data, "in_milliseconds") else int(e.data or 0)
        if dur_ms > 0:
            slider_progreso.max = dur_ms
            lbl_tiempo.value = f"{formatear_tiempo(slider_progreso.value)} / {formatear_tiempo(dur_ms)}"
            if not app_en_segundo_plano:
                page.update()

    async def on_video_complete(e):
        nonlocal esta_reproduciendo, ignorar_estados_hasta
        ahora = time.monotonic()
        if cambiando_pista or ahora < ignorar_estados_hasta:
            return
        ignorar_estados_hasta = ahora + 1.5  # Evita doble salto o bucle
        esta_reproduciendo = False
        await siguiente_cancion(None, auto=True)


    video_player = ftv.Video(
        playlist=[],
        playlist_mode=ftv.PlaylistMode.NONE,  # <-- EVITA EL LOOP NATIVO
        aspect_ratio=16 / 9,
        autoplay=True,
        expand=True,
        fill_color=ft.Colors.BLACK,
        on_position_change=on_video_position_change,
        on_duration_change=on_video_duration_change,
        on_complete=on_video_complete,
    ) if ftv else None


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
        content=video_player if video_player else ft.Container(),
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
            btn_play_pause.icon = ft.Icons.PLAY_ARROW
        configurar_modo_visual_video(False)
        page.update()



    # Añade este diccionario justo encima de async def reproducir_video_youtube:
    cache_streams_yt = {}
    
    cache_streams_yt = {}
    descargas_en_curso_yt = {}

    def _descargar_a_cache_sync(url_objetivo):
        ahora = time.monotonic()
        if url_objetivo in cache_streams_yt:
            src_cache, tit_cache, expira = cache_streams_yt[url_objetivo]
            # Comprobar que el archivo sigue existiendo en disco y no caducó
            ruta_real = os.path.join(raiz_assets, src_cache.lstrip("/")) if src_cache.startswith("/.stream_cache") else src_cache
            if ahora < expira and os.path.isfile(ruta_real):
                return src_cache, tit_cache

        carpeta_cache = os.path.join(raiz_assets, ".stream_cache")
        os.makedirs(carpeta_cache, exist_ok=True)
        try:
            archivos_c = sorted(
                [os.path.join(carpeta_cache, f) for f in os.listdir(carpeta_cache)],
                key=os.path.getmtime,
            )
            for viejo in archivos_c[:-15]:
                os.remove(viejo)
        except Exception:
            pass

        opts = {
            "format": "bestaudio[ext=m4a]/best[ext=mp4]/bestaudio/best",
            "quiet": True,
            "no_warnings": True,
            "nocheckcertificate": True,
            "noplaylist": True,
            "default_search": "ytsearch1",
            "outtmpl": os.path.join(carpeta_cache, "%(id)s.%(ext)s"),
        }
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url_objetivo, download=True)
            if info and "entries" in info:
                entries = [e for e in (info.get("entries") or []) if e]
                if not entries:
                    return None, ""
                info = entries[0]

            ruta_local = ydl.prepare_filename(info)
            if not os.path.isfile(ruta_local):
                vid_id = info.get("id") or ""
                for f in os.listdir(carpeta_cache):
                    if vid_id and vid_id in f:
                        ruta_local = os.path.join(carpeta_cache, f)
                        break

            nombre_archivo = os.path.basename(ruta_local)
            src_reproductor = (
                ruta_local
                if os.path.exists("/storage/emulated/0")
                else f"/.stream_cache/{nombre_archivo}"
            )
            titulo_real = info.get("title", "")
            cache_streams_yt[url_objetivo] = (src_reproductor, titulo_real, time.monotonic() + 14400)
            return src_reproductor, titulo_real

    async def obtener_archivo_cache_yt(url_objetivo):
        # Si ya se está precargando esta misma canción en segundo plano, esperar a esa tarea en vez de duplicarla
        if url_objetivo in descargas_en_curso_yt:
            return await descargas_en_curso_yt[url_objetivo]

        tarea = asyncio.create_task(asyncio.to_thread(_descargar_a_cache_sync, url_objetivo))
        descargas_en_curso_yt[url_objetivo] = tarea
        try:
            return await tarea
        finally:
            descargas_en_curso_yt.pop(url_objetivo, None)

    semaforo_precarga = asyncio.Semaphore(3)

    async def precargar_siguiente_yt():
        if not videos_yt_actuales or len(videos_yt_actuales) <= 1 or modo_aleatorio:
            return
        total = len(videos_yt_actuales)
        indices_siguientes = []
        for salto in range(1, 5):  # De la +1 a la +4 (pistas 2 a 5)
            if total > salto:
                idx = (indice_video_yt + salto) % total
                if idx not in indices_siguientes:
                    indices_siguientes.append(idx)

        async def _precargar_con_limite(url_pista):
            async with semaforo_precarga:
                await obtener_archivo_cache_yt(url_pista)

        tareas = [
            _precargar_con_limite(videos_yt_actuales[idx][0])
            for idx in indices_siguientes
        ]
        if tareas:
            await asyncio.gather(*tareas, return_exceptions=True)

            
    def limpiar_temporales_stream():
        carpeta_cache = os.path.join(raiz_assets, ".stream_cache")
        if os.path.isdir(carpeta_cache):
            for archivo in os.listdir(carpeta_cache):
                try:
                    ruta_f = os.path.join(carpeta_cache, archivo)
                    if os.path.isfile(ruta_f):
                        os.remove(ruta_f)
                except Exception:
                    pass



    async def reproducir_video_youtube(video_url, titulo, idx_lista=None):
        nonlocal indice_actual, esta_reproduciendo, indice_video_yt
        indice_actual = -1
        nonlocal url_stream_actual
        url_stream_actual = video_url
        if idx_lista is not None:
            indice_video_yt = idx_lista

        lbl_cancion_actual.value = f"Cargando: {titulo}..."
        lbl_video_mini.value = titulo
        slider_progreso.value = 0
        slider_progreso.max = 100
        if panel_lyrics_abierto:
            cargar_lyrics_cancion_actual(titulo_custom=titulo)
        if panel_cola_abierto:
            actualizar_lista_cola_ui()
        if panel_caratula_abierto:
            actualizar_panel_caratula()
        if tabs.selected_index == 8:
            actualizar_vista_coche()



        page.update()

        try:
            stream_url, titulo_real = await obtener_archivo_cache_yt(video_url)
            if not stream_url:
                status_busqueda.value = "No se pudo obtener el audio."
                page.update()
                return

            titulo_final = titulo_real or titulo
            lbl_cancion_actual.value = titulo_final
            lbl_video_mini.value = titulo_final

            nonlocal modo_video_yt, playlist_local_cargada
            modo_video_yt = True
            es_solo_audio_spotify = video_url.startswith("ytsearch1:")

            if video_player:
                playlist_local_cargada = False
                try:
                    await audio_player.pause()
                except Exception:
                    pass
                try:
                    await video_player.pause()
                except Exception:
                    pass

                configurar_modo_visual_video(not es_solo_audio_spotify)
                modo_video_yt = True
                video_player.playlist = [ftv.VideoMedia(resource=stream_url)]
                video_player.update()
                await asyncio.sleep(0.1)
                await video_player.jump_to(0)
                await video_player.play()
                if pitch_porcentaje != 0.0:
                    _aplicar_pitch_al_motor()
                esta_reproduciendo = True
                btn_play_pause.icon = ft.Icons.PAUSE
                page.update()
            else:
                audio_player.src = stream_url
                audio_player.update()
                await asyncio.sleep(0.1)
                await audio_player.play()
                if pitch_porcentaje != 0.0:
                    _aplicar_pitch_al_motor()
                esta_reproduciendo = True
                btn_play_pause.icon = ft.Icons.PAUSE
                page.update()


            registrar_en_historial(titulo_final, "stream", video_url)
            page.run_task(actualizar_notificacion_bloqueo, titulo_custom=titulo_final)
            page.run_task(precargar_siguiente_yt)

        except Exception as err:
            lbl_cancion_actual.value = "Error al reproducir"
            msg_err = str(err) or type(err).__name__
            status_busqueda.value = f"Error: {msg_err[:65]}"
            page.update()



    async def on_lifecycle_change(e: ft.AppLifecycleStateChangeEvent):
        nonlocal app_en_segundo_plano
        if e.state in (ft.AppLifecycleState.PAUSE, ft.AppLifecycleState.HIDE, ft.AppLifecycleState.INACTIVE):
            app_en_segundo_plano = True
            if video_player and esta_reproduciendo:
                await asyncio.sleep(0.2)
                try:
                    await video_player.play()
                except Exception:
                    pass
        elif e.state == ft.AppLifecycleState.RESUME:
            app_en_segundo_plano = False
            try:
                page.update()
            except Exception:
                pass


    page.on_app_lifecycle_state_change = on_lifecycle_change

    def al_cerrar_app(e=None):
        limpiar_temporales_stream()

    page.on_disconnect = al_cerrar_app
    if hasattr(page, "window") and hasattr(page.window, "on_event"):
        def _on_window_event(e):
            if e.data == "close":
                limpiar_temporales_stream()
        page.window.on_event = _on_window_event


    def buscar_youtube_click(e=None):
        query = busqueda_input.value.strip()
        if not query:
            return
        status_busqueda.value = "Buscando vídeos y colecciones en YouTube..."
        lista_resultados_yt.controls = []
        page.update()

        def tarea_busqueda():
            nonlocal videos_yt_actuales, indice_video_yt
            yt_watch_base = "https://www.youtube.com/watch?v="
            yt_playlist_base = "https://youtube.com"
            yt_img_base = "https://i.ytimg.com/vi/"

            ydl_search_opts = {
                "extract_flat": "in_playlist",
                "quiet": True,
                "no_warnings": True,
                "ignoreerrors": True,
                "nocheckcertificate": True,
                "socket_timeout": 10,
            }

            entries_listas = []
            entries_videos = []

            try:
                query_encoded = urllib.parse.quote(query)
                url_listas = f"https://youtube.com{query_encoded}&sp=EgIQAw%3D%3D"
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
                            subtitle=ft.Text(subtitulo, size=11, color=ft.Colors.AMBER_200),
                            on_click=lambda _, u=v_url: iniciar_descarga_desde_busqueda(u, os.cpu_count() or 4),
                            trailing=ft.IconButton(
                                icon=ft.Icons.DOWNLOAD,
                                tooltip="Descargar todas las canciones",
                                on_click=lambda _, u=v_url: iniciar_descarga_desde_busqueda(u, os.cpu_count() or 4),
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
                                content=ft.Icon(ft.Icons.PLAY_ARROW, color=ft.Colors.WHITE, size=20),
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
            ctx = ssl._create_unverified_context()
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
                else ft.Icon(ft.Icons.QUEUE_MUSIC, color=ft.Colors.GREEN_400),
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
                else ft.Icon(ft.Icons.MUSIC_NOTE, color=ft.Colors.GREEN_400),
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
        max_extent=130,
        child_aspect_ratio=0.92,
        spacing=10,
        run_spacing=10,
        padding=10,
    )
    radio_actual_url = None
    radio_actual_nombre = ""
    lbl_estado_radio = ft.Text("Selecciona una emisora para escuchar", size=12, color=ft.Colors.GREY_400)

    txt_buscar_radio = ft.TextField(
        hint_text="Buscar emisora (ej. Rock FM, Los 40, SER...)",
        expand=True,
        height=44,
        text_size=14,
        border=ft.OutlineInputBorder(border_radius=10),
        on_submit=lambda e: page.run_task(cargar_radios, txt_buscar_radio.value),
    )
    
    def actualizar_resaltado_radios():
        for tarjeta in lista_radios_ui.controls:
            if not isinstance(tarjeta, ft.Container) or not tarjeta.data:
                continue
            es_activa = (tarjeta.data == radio_actual_url)
            tarjeta.border = ft.Border.all(
                2 if es_activa else 1,
                ft.Colors.AMBER_300 if es_activa else ft.Colors.GREY_800,
            )
            tarjeta.bgcolor = ft.Colors.AMBER_900 if es_activa else ft.Colors.GREY_900
            # Mostrar/ocultar el badge de ecualizador en la esquina superior derecha
            col = tarjeta.content
            if isinstance(col, ft.Column) and col.controls:
                stack_logo = col.controls[0].content
                if isinstance(stack_logo, ft.Stack) and len(stack_logo.controls) > 1:
                    stack_logo.controls[1].visible = es_activa


    
    

    async def reproducir_radio(nombre, stream_url):
        nonlocal modo_video_yt, indice_actual, esta_reproduciendo, playlist_local_cargada
        nonlocal radio_actual_url, radio_actual_nombre
        indice_actual = -1
        playlist_local_cargada = False
        radio_actual_url = stream_url
        radio_actual_nombre = nombre

        if modo_video_yt:
            await cerrar_reproductor_video()

        lbl_cancion_actual.value = f"📻 {nombre}"
        lbl_estado_radio.value = f"Sonando: {nombre}"
        lbl_tiempo.value = "EN DIRECTO"
        slider_progreso.value = 0
        slider_progreso.max = 100
        esta_reproduciendo = True
        btn_play_pause.icon = ft.Icons.PAUSE
        actualizar_resaltado_radios()
        page.update()

        if video_player:
            configurar_modo_visual_video(False)
            video_player.playlist = [ftv.VideoMedia(resource=stream_url)]
            video_player.update()
            await asyncio.sleep(0.05)
            await video_player.jump_to(0)
            await video_player.play()
        else:
            audio_player.src = stream_url
            audio_player.update()
            await audio_player.play()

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

    async def cargar_radios(filtro=""):
        lista_radios_ui.controls = [
            ft.Container(
                padding=20,
                alignment=ft.Alignment.CENTER,
                content=ft.ProgressRing(color=ft.Colors.AMBER_300),
            )
        ]
        page.update()

        def _fetch_radios():
            params = {
                "hidebroken": "true",
                "order": "clickcount",
                "reverse": "true",
                "limit": "35",
            }
            if filtro and filtro.strip():
                params["name"] = filtro.strip()
            else:
                params["countrycode"] = "ES"

            query_str = urllib.parse.urlencode(params)
            servidores = [
                "de1.api.radio-browser.info",
                "fi1.api.radio-browser.info",
                "at1.api.radio-browser.info",
            ]
            ctx = ssl._create_unverified_context()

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
            items = []
            for st in emisoras:
                nombre = (st.get("name") or "Emisora").strip()
                stream = st.get("url_resolved") or st.get("url")
                favicon = (st.get("favicon") or "").strip()
                if not stream:
                    continue

                es_activa = (stream == radio_actual_url)

                icono_emisora = (
                    ft.Image(
                        src=favicon,
                        width=54,
                        height=54,
                        fit=ft.BoxFit.CONTAIN,
                        border_radius=10,
                    )
                    if favicon.startswith("http")
                    else ft.Icon(ft.Icons.RADIO, size=40, color=ft.Colors.RED_400)
                )

                badge_sonando = ft.Container(
                    visible=es_activa,
                    right=0,
                    bottom=0,
                    width=20,
                    height=20,
                    border_radius=10,
                    bgcolor=ft.Colors.AMBER_300,
                    alignment=ft.Alignment.CENTER,
                    content=ft.Icon(ft.Icons.GRAPHIC_EQ, size=13, color=ft.Colors.BLACK),
                )

                items.append(
                    ft.Container(
                        data=stream,
                        bgcolor=ft.Colors.AMBER_900 if es_activa else ft.Colors.GREY_900,
                        border=ft.Border.all(
                            2 if es_activa else 1,
                            ft.Colors.AMBER_300 if es_activa else ft.Colors.GREY_800,
                        ),
                        border_radius=12,
                        padding=8,
                        ink=True,
                        on_click=lambda e, n=nombre, u=stream: page.run_task(reproducir_radio, n, u),
                        content=ft.Column(
                            alignment=ft.MainAxisAlignment.CENTER,
                            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                            spacing=6,
                            controls=[
                                ft.Container(
                                    width=58,
                                    height=58,
                                    border_radius=10,
                                    bgcolor=ft.Colors.BLACK_38,
                                    alignment=ft.Alignment.CENTER,
                                    content=ft.Stack([
                                        ft.Container(alignment=ft.Alignment.CENTER, content=icono_emisora),
                                        badge_sonando,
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
            lista_radios_ui.controls = items if items else [ft.Text("No se encontraron emisoras.", color=ft.Colors.GREY_400)]



        except Exception as ex:
            lista_radios_ui.controls = [ft.Text(f"Error cargando emisoras: {ex}", color=ft.Colors.RED_400)]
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
            ctx = ssl._create_unverified_context()

            # 1. Intento rápido por metadatos ICY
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

            # 2. Huella acústica estilo Shazam (4.5s de audio)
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
        txt_titulo_detectado = ft.TextField(
            value=cancion,
            label="Canción identificada",
            text_size=14,
        )

        def _cerrar_dlg(dlg):
            dlg.open = False
            page.update()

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
                tabs.selected_index = 1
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
                ft.TextButton("Cancelar", on_click=lambda _: _cerrar_dlg(dlg_detectada)),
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

    vista_radio = ft.Column(
        expand=True,
        controls=[
            ft.Container(
                padding=ft.Padding.only(left=10, right=10, top=10, bottom=4),
                content=ft.Column(
                    spacing=6,
                    controls=[
                        ft.Row(
                            spacing=6,
                            controls=[
                                txt_buscar_radio,
                                ft.IconButton(
                                    icon=ft.Icons.SEARCH,
                                    bgcolor=ft.Colors.AMBER_300,
                                    icon_color=ft.Colors.BLACK,
                                    tooltip="Buscar emisora",
                                    on_click=lambda e: page.run_task(cargar_radios, txt_buscar_radio.value),
                                ),
                                ft.IconButton(
                                    icon=ft.Icons.GRAPHIC_EQ_ROUNDED,
                                    bgcolor=ft.Colors.BLUE_600,
                                    icon_color=ft.Colors.WHITE,
                                    tooltip="Identificar canción (estilo Shazam)",
                                    on_click=lambda e: page.run_task(detectar_cancion_radio, e),
                                ),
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
    
    
    ruta_sesion_spotify = os.path.join(raiz_assets, ".spotify_session.json")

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
            ctx = ssl._create_unverified_context()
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
            ctx = ssl._create_unverified_context()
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
            ctx = ssl._create_unverified_context()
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

        tabs.selected_index = 2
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
                max_hilos = os.cpu_count() or 4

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
                    ydl_opts = {
                        "format": "bestaudio[ext=m4a]/bestaudio/best",
                        "noplaylist": True,
                        "outtmpl": {
                            "default": f"{ruta_actual}/%(title)s.m4a",
                            "thumbnail": f"{carpeta_caratulas}/%(title)s.%(ext)s",
                        },
                        "writethumbnail": True,
                        "quiet": True,
                        "no_warnings": True,
                        "nocheckcertificate": True,
                        "retries": 3,
                    }
                    try:
                        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                            info = ydl.extract_info(yt_query, download=True)
                            entry = (info.get("entries") or [info])[0] if info else None
                            if not entry:
                                raise RuntimeError("No encontrada")
                            ruta_archivo = ydl.prepare_filename(entry)
                            base_nombre, _ = os.path.splitext(os.path.basename(ruta_archivo))
                            incrustar_caratula_en_audio(ruta_archivo, entry.get("thumbnail"), carpeta_caratulas, base_nombre)
                            with ui_lock:
                                exitosas += 1
                            log(f"✔ {nombre_pista}")
                    except Exception as err:
                        with ui_lock:
                            fallidas += 1
                        log(f"✖ {nombre_pista}: {str(err)[:50]}")
                    finally:
                        with ui_lock:
                            completadas += 1
                            c_s, e_s, f_s = completadas, exitosas, fallidas
                        ui_sync(lambda: (
                            setattr(progress_bar, "value", c_s / total),
                            setattr(status_text, "value", f"Spotify: {c_s}/{total} (✔ {e_s} | ✖ {f_s})"),
                        ))

                with ThreadPoolExecutor(max_workers=max_hilos) as executor:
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

        tabs.selected_index = 2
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
                max_hilos = os.cpu_count() or 4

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

                    ydl_opts = {
                        "format": "bestaudio[ext=m4a]/bestaudio/best",
                        "noplaylist": True,
                        "outtmpl": {
                            "default": f"{carpeta_destino}/%(title)s.m4a",
                            "thumbnail": f"{carpeta_caratulas}/%(title)s.%(ext)s",
                        },
                        "writethumbnail": True,
                        "quiet": True,
                        "no_warnings": True,
                        "nocheckcertificate": True,
                        "retries": 3,
                    }
                    try:
                        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                            info = ydl.extract_info(yt_query, download=True)
                            entry = (info.get("entries") or [info])[0] if info else None
                            if not entry:
                                raise RuntimeError("No encontrada")
                            ruta_archivo = ydl.prepare_filename(entry)
                            base_nombre, _ = os.path.splitext(os.path.basename(ruta_archivo))
                            incrustar_caratula_en_audio(ruta_archivo, entry.get("thumbnail"), carpeta_caratulas, base_nombre)
                            with ui_lock:
                                exitosas += 1
                            log(f"✔ [{nombre_carpeta}] {nombre_pista}")
                    except Exception as err:
                        with ui_lock:
                            fallidas += 1
                        log(f"✖ [{nombre_carpeta}] {nombre_pista}: {str(err)[:50]}")
                    finally:
                        with ui_lock:
                            completadas += 1
                            c_s, e_s, f_s = completadas, exitosas, fallidas
                        ui_sync(lambda: (
                            setattr(progress_bar, "value", c_s / total),
                            setattr(status_text, "value", f"Spotify Total: {c_s}/{total} (✔ {e_s} | ✖ {f_s})"),
                        ))

                with ThreadPoolExecutor(max_workers=max_hilos) as executor:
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
            ft.Container(padding=20, alignment=ft.Alignment.CENTER, content=ft.ProgressRing(color=ft.Colors.GREEN_400))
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
                            leading=ft.Icon(ft.Icons.FAVORITE, color=ft.Colors.GREEN_400),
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
                        else ft.Icon(ft.Icons.QUEUE_MUSIC, color=ft.Colors.GREEN_400)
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
                        bgcolor=ft.Colors.GREEN_600,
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
                                            bgcolor=ft.Colors.GREEN_600,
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
   
    ruta_historial = os.path.join(raiz_assets, ".historial_reproduccion.json")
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
                icono = ft.Icon(ft.Icons.MUSIC_NOTE, color=ft.Colors.AMBER_300)
                sub = f"Local • {fecha}"
            elif tipo == "radio":
                icono = ft.Icon(ft.Icons.RADIO, color=ft.Colors.RED_400)
                sub = f"Radio • {fecha}"
            else:
                icono = ft.Icon(ft.Icons.ONDEMAND_VIDEO, color=ft.Colors.GREEN_400)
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
    
    lista_sugerencias_ui = ft.ListView(expand=True, spacing=6, padding=10)
    lbl_estado_sugerencias = ft.Text(
        "Genera listas basadas en lo que más escuchas",
        size=12,
        color=ft.Colors.GREY_400,
    )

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
        return [x["nombre"] for x in ordenados[:5]]
        
    def _obtener_canciones_sueltas_spotify(artistas_lista):
        ctx = ssl._create_unverified_context()
        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/136.0.0.0 Safari/537.36"
        it_host = "itunes.apple" + ".com"
        cola = []
        vistos = set()

        limite_por_artista = max(5, 20 // max(1, len(artistas_lista)))
        for art in artistas_lista:
            try:
                q = urllib.parse.quote(art)
                url_cat = f"https://{it_host}/search?term={q}&media=music&entity=song&limit={limite_por_artista}"
                req = urllib.request.Request(url_cat, headers={"User-Agent": ua})
                with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
                    datos = json.loads(resp.read().decode("utf-8", errors="ignore"))
                for item in (datos.get("results") or []):
                    track = (item.get("trackName") or "").strip()
                    artist = (item.get("artistName") or "").strip()
                    if track and artist:
                        clave = f"{artist.lower()} - {track.lower()}"
                        if clave not in vistos:
                            vistos.add(clave)
                            titulo_limpio = f"{artist} - {track}"
                            cola.append((f"ytsearch1:{titulo_limpio}", titulo_limpio))
            except Exception:
                continue

        random.shuffle(cola)
        return cola[:25]


    async def reproducir_mix_sugerido(artistas_lista, nombre_mix):
        nonlocal videos_yt_actuales, indice_video_yt
        lbl_estado_sugerencias.value = f"Creando '{nombre_mix}' desde Spotify..."
        page.update()

        try:
            cola_mix = await asyncio.to_thread(_obtener_canciones_sueltas_spotify, artistas_lista)
        except Exception as ex:
            lbl_estado_sugerencias.value = f"Error al crear mix: {str(ex)[:55]}"
            page.update()
            return

        if not cola_mix:
            lbl_estado_sugerencias.value = "No se encontraron canciones para este mix."
            page.update()
            return

        videos_yt_actuales = cola_mix
        indice_video_yt = 0
        lbl_estado_sugerencias.value = f"Reproduciendo: {nombre_mix} ({len(cola_mix)} canciones)"
        page.update()

        v_url, tit = videos_yt_actuales[0]
        await reproducir_video_youtube(v_url, tit, idx_lista=0)
        
    def _obtener_top_spotify_es():
        ctx = ssl._create_unverified_context()
        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/136.0.0.0 Safari/537.36"
        cola = []
        vistos = set()

        # 1. Intentar leer la playlist oficial Top 50 España de Spotify (37i9dQZEVXbNFJfN1Vw8d9)
        try:
            embed_host = "open." + "spotify" + ".com"
            url_embed = f"https://{embed_host}/embed/playlist/37i9dQZEVXbNFJfN1Vw8d9"
            req = urllib.request.Request(url_embed, headers={"User-Agent": ua})
            with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
                html = resp.read().decode("utf-8", errors="ignore")
            m_json = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html)
            if m_json:
                data = json.loads(m_json.group(1))
                track_list = (
                    (((data.get("props") or {}).get("pageProps") or {}).get("state") or {})
                    .get("data", {})
                    .get("entity", {})
                    .get("trackList", [])
                )
                for tr in track_list:
                    tit = (tr.get("title") or "").strip()
                    art = (tr.get("subtitle") or "").strip()
                    if tit and art:
                        consulta = f"{art} - {tit}"
                        if consulta.lower() not in vistos:
                            vistos.add(consulta.lower())
                            cola.append((f"ytsearch1:{consulta}", consulta))
        except Exception:
            pass

        # 2. Respaldo con el Top Canciones España en tiempo real si Spotify bloquea el embed
        if not cola:
            try:
                rss_host = "rss.applemarketingtools" + ".com"
                url_rss = f"https://{rss_host}/api/v2/es/music/most-played/30/songs.json"
                req_rss = urllib.request.Request(url_rss, headers={"User-Agent": ua})
                with urllib.request.urlopen(req_rss, timeout=10, context=ctx) as resp_rss:
                    datos_rss = json.loads(resp_rss.read().decode("utf-8", errors="ignore"))
                for item in ((datos_rss.get("feed") or {}).get("results") or []):
                    tit = (item.get("name") or "").strip()
                    art = (item.get("artistName") or "").strip()
                    if tit and art:
                        consulta = f"{art} - {tit}"
                        if consulta.lower() not in vistos:
                            vistos.add(consulta.lower())
                            cola.append((f"ytsearch1:{consulta}", consulta))
            except Exception:
                pass

        return cola[:35]
        
    async def reproducir_top_spotify(e=None):
        nonlocal videos_yt_actuales, indice_video_yt
        lbl_estado_sugerencias.value = "Cargando Top Éxitos de Spotify..."
        page.update()

        

        try:
            cola_top = await asyncio.to_thread(_obtener_top_spotify_es)
        except Exception as ex:
            lbl_estado_sugerencias.value = f"Error al cargar Top Spotify: {str(ex)[:50]}"
            page.update()
            return

        if not cola_top:
            lbl_estado_sugerencias.value = "No se pudo obtener el Top de Spotify."
            page.update()
            return

        videos_yt_actuales = cola_top
        indice_video_yt = 0
        lbl_estado_sugerencias.value = f"Reproduciendo: Top 50 Spotify ({len(cola_top)} éxitos)"
        page.update()

        v_url, tit = videos_yt_actuales[0]
        await reproducir_video_youtube(v_url, tit, idx_lista=0)


    def descargar_cola_canciones(cola_canciones, nombre_lista="Lista sugerida"):
        if not cola_canciones:
            return
        tabs.selected_index = 2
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
                max_hilos = os.cpu_count() or 4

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
                    ydl_opts = {
                        "format": "bestaudio[ext=m4a]/bestaudio/best",
                        "noplaylist": True,
                        "outtmpl": {
                            "default": f"{ruta_actual}/%(title)s.m4a",
                            "thumbnail": f"{carpeta_caratulas}/%(title)s.%(ext)s",
                        },
                        "writethumbnail": True,
                        "quiet": True,
                        "no_warnings": True,
                        "nocheckcertificate": True,
                        "retries": 3,
                    }
                    try:
                        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                            info = ydl.extract_info(yt_query, download=True)
                            entry = (info.get("entries") or [info])[0] if info else None
                            if not entry:
                                raise RuntimeError("No encontrada")
                            ruta_archivo = ydl.prepare_filename(entry)
                            base_nombre, _ = os.path.splitext(os.path.basename(ruta_archivo))
                            incrustar_caratula_en_audio(ruta_archivo, entry.get("thumbnail"), carpeta_caratulas, base_nombre)
                            with ui_lock:
                                exitosas += 1
                            log(f"✔ {titulo_pista}")
                    except Exception as err:
                        with ui_lock:
                            fallidas += 1
                        log(f"✖ {titulo_pista}: {str(err)[:50]}")
                    finally:
                        with ui_lock:
                            completadas += 1
                            c_s, e_s, f_s = completadas, exitosas, fallidas
                        ui_sync(lambda: (
                            setattr(progress_bar, "value", c_s / total),
                            setattr(status_text, "value", f"{nombre_lista}: {c_s}/{total} (✔ {e_s} | ✖ {f_s})"),
                        ))

                with ThreadPoolExecutor(max_workers=max_hilos) as executor:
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
        lbl_estado_sugerencias.value = "Preparando descarga de Top 50 Spotify..."
        page.update()
        cola = await asyncio.to_thread(_obtener_top_spotify_es)
        if cola:
            descargar_cola_canciones(cola, "Top 50 Spotify")
        else:
            lbl_estado_sugerencias.value = "No se pudo obtener el Top de Spotify."
            page.update()

    async def descargar_mix_sugerido(artistas_lista, nombre_mix):
        lbl_estado_sugerencias.value = f"Preparando descarga de '{nombre_mix}'..."
        page.update()
        cola = await asyncio.to_thread(_obtener_canciones_sueltas_spotify, artistas_lista)
        if cola:
            descargar_cola_canciones(cola, nombre_mix)
        else:
            lbl_estado_sugerencias.value = "No se encontraron canciones para descargar."
            page.update()



    def generar_sugerencias_historial(e=None):
        lista_sugerencias_ui.controls.clear()

        # Tarjeta fija: Top lo más escuchado en Spotify
        lista_sugerencias_ui.controls.append(
            ft.Card(
                bgcolor=ft.Colors.GREY_900,
                content=ft.ListTile(
                    leading=ft.Container(
                        width=46,
                        height=46,
                        border_radius=8,
                        bgcolor=ft.Colors.GREEN_700,
                        alignment=ft.Alignment.CENTER,
                        content=ft.Icon(ft.Icons.TRENDING_UP_ROUNDED, color=ft.Colors.WHITE, size=26),
                    ),
                    title=ft.Text("Top 50: Lo más escuchado", weight=ft.FontWeight.BOLD, size=14),
                    subtitle=ft.Text("Éxitos más sonados ahora en Spotify España", size=12, color=ft.Colors.GREEN_300),
                    trailing=ft.Row(
                        tight=True,
                        spacing=0,
                        controls=[
                            ft.IconButton(
                                icon=ft.Icons.DOWNLOAD,
                                tooltip="Descargar Top 50",
                                on_click=lambda _: page.run_task(descargar_top_spotify),
                            ),
                            ft.IconButton(
                                icon=ft.Icons.PLAY_CIRCLE_FILL,
                                icon_size=30,
                                icon_color=ft.Colors.GREEN_400,
                                on_click=lambda _: page.run_task(reproducir_top_spotify),
                            ),
                        ],
                    ),
                    on_click=lambda _: page.run_task(reproducir_top_spotify),
                ),
            )
        )

        if not historial_reproduccion:
            lbl_estado_sugerencias.value = "Escucha algunas canciones primero para crear tus mixes."
            lista_sugerencias_ui.controls.append(
                ft.Container(
                    padding=20,
                    alignment=ft.Alignment.CENTER,
                    content=ft.Text(
                        "Tu historial está vacío. Reproduce música para desbloquear listas.",
                        color=ft.Colors.GREY_400,
                        size=13,
                        text_align=ft.TextAlign.CENTER,
                    ),
                )
            )
            page.update()
            return

        artistas_top = _extraer_artistas_favoritos()
        lbl_estado_sugerencias.value = f"Basado en tus {len(historial_reproduccion)} reproducciones"

        pistas_historial = [
            (h["recurso"], h["titulo"]) if h.get("tipo") == "stream" else (f"ytsearch1:{h['titulo']}", h["titulo"])
            for h in historial_reproduccion[:20]
            if h.get("tipo") in ("stream", "local") and h.get("titulo")
        ]

        if pistas_historial:
            async def _play_repetidos(_, cola=list(pistas_historial)):
                nonlocal videos_yt_actuales, indice_video_yt
                videos_yt_actuales = cola
                indice_video_yt = 0
                lbl_estado_sugerencias.value = "Reproduciendo: Mix en bucle"
                page.update()
                await reproducir_video_youtube(cola[0][0], cola[0][1], idx_lista=0)

            lista_sugerencias_ui.controls.append(
                ft.Card(
                    bgcolor=ft.Colors.GREY_900,  # <-- CAMBIADO DE color A bgcolor
                    content=ft.ListTile(
                        leading=ft.Container(
                            width=46, height=46, border_radius=8,
                            bgcolor=ft.Colors.AMBER_800, alignment=ft.Alignment.CENTER,
                            content=ft.Icon(ft.Icons.REPLAY_ROUNDED, color=ft.Colors.WHITE, size=26),
                        ),
                        title=ft.Text("En bucle: Tus recientes", weight=ft.FontWeight.BOLD, size=14),
                        subtitle=ft.Text(f"{len(pistas_historial)} canciones de tu historial", size=12, color=ft.Colors.GREY_400),
                        trailing=ft.Row(
                            tight=True,
                            spacing=0,
                            controls=[
                                ft.IconButton(
                                    icon=ft.Icons.DOWNLOAD,
                                    tooltip="Descargar recientes",
                                    on_click=lambda _, cola=list(pistas_historial): descargar_cola_canciones(cola, "Tus recientes"),
                                ),
                                ft.IconButton(
                                    icon=ft.Icons.PLAY_CIRCLE_FILL,
                                    icon_size=30,
                                    icon_color=ft.Colors.AMBER_300,
                                    on_click=_play_repetidos,
                                ),
                            ],
                        ),
                        on_click=_play_repetidos,
                    ),
                )
            )

        if len(artistas_top) >= 2:
            top3 = list(artistas_top[:3])
            titulo_combo = f"Daily Mix: {', '.join(top3)}"
            lista_sugerencias_ui.controls.append(
                ft.Card(
                    bgcolor=ft.Colors.GREY_900,
                    content=ft.ListTile(
                        leading=ft.Container(
                            width=46, height=46, border_radius=8,
                            bgcolor=ft.Colors.BLUE_800, alignment=ft.Alignment.CENTER,
                            content=ft.Icon(ft.Icons.WHATSHOT_ROUNDED, color=ft.Colors.AMBER_300, size=26),
                        ),
                        title=ft.Text(titulo_combo, weight=ft.FontWeight.BOLD, size=14, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                        subtitle=ft.Text("Canciones sueltas de tus artistas favoritos", size=12, color=ft.Colors.GREY_400),
                        trailing=ft.Row(
                            tight=True,
                            spacing=0,
                            controls=[
                                ft.IconButton(
                                    icon=ft.Icons.DOWNLOAD,
                                    tooltip="Descargar Daily Mix",
                                    on_click=lambda _, arts=top3, t=titulo_combo: page.run_task(descargar_mix_sugerido, arts, t),
                                ),
                                ft.IconButton(
                                    icon=ft.Icons.PLAY_CIRCLE_FILL,
                                    icon_size=30,
                                    icon_color=ft.Colors.BLUE_300,
                                    on_click=lambda _, arts=top3, t=titulo_combo: page.run_task(reproducir_mix_sugerido, arts, t),
                                ),
                            ],
                        ),

                        on_click=lambda _, arts=top3, t=titulo_combo: page.run_task(reproducir_mix_sugerido, arts, t),
                    ),
                )
            )

        colores_mix = [ft.Colors.RED_800, ft.Colors.GREEN_800, ft.Colors.PURPLE_800, ft.Colors.TEAL_800, ft.Colors.INDIGO_800]
        for idx, artista in enumerate(artistas_top):
            titulo_art = f"Mix de {artista}"
            lista_sugerencias_ui.controls.append(
                ft.Card(
                    bgcolor=ft.Colors.GREY_900,
                    content=ft.ListTile(
                        leading=ft.Container(
                            width=46, height=46, border_radius=8,
                            bgcolor=colores_mix[idx % len(colores_mix)], alignment=ft.Alignment.CENTER,
                            content=ft.Icon(ft.Icons.ALBUM_ROUNDED, color=ft.Colors.WHITE, size=24),
                        ),
                        title=ft.Text(titulo_art, weight=ft.FontWeight.BOLD, size=13),
                        subtitle=ft.Text(f"Canciones sueltas de {artista}", size=11, color=ft.Colors.GREY_400),
                        trailing=ft.Row(
                            tight=True,
                            spacing=0,
                            controls=[
                                ft.IconButton(
                                    icon=ft.Icons.DOWNLOAD,
                                    tooltip=f"Descargar {titulo_art}",
                                    on_click=lambda _, arts=[artista], t=titulo_art: page.run_task(descargar_mix_sugerido, arts, t),
                                ),
                                ft.IconButton(
                                    icon=ft.Icons.PLAY_CIRCLE_FILL,
                                    icon_size=28,
                                    icon_color=ft.Colors.GREEN_400,
                                    on_click=lambda _, arts=[artista], t=titulo_art: page.run_task(reproducir_mix_sugerido, arts, t),
                                ),
                            ],
                        ),
                        on_click=lambda _, arts=[artista], t=titulo_art: page.run_task(reproducir_mix_sugerido, arts, t),
                    ),
                )
            )


        page.update()

    vista_sugerencias = ft.Column(
        expand=True,
        controls=[
            ft.Container(
                padding=ft.Padding.only(left=12, right=12, top=10, bottom=4),
                content=ft.Column(
                    spacing=4,
                    controls=[
                        ft.Row(
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            controls=[
                                ft.Text("Listas sugeridas para ti", size=14, weight=ft.FontWeight.BOLD),
                                ft.IconButton(icon=ft.Icons.REFRESH, tooltip="Actualizar", on_click=generar_sugerencias_historial),
                            ],
                        ),
                        lbl_estado_sugerencias,
                    ],
                ),
            ),
            ft.Divider(height=1),
            lista_sugerencias_ui,
        ],
    )


    # ================= MODO AUTODJ (ESTILO MIXXX) =================
    autodj_activo = False
    autodj_sync_bpm = True
    autodj_crossfade_seg = 15
    autodj_en_transicion = False
    plato_activo = "A"
    plato_master_dj = "A"
    plato_precargado_manual = None


    cola_autodj = []
    indice_autodj = -1
    cache_bpm_dj = {}

    deck_a_info = {"ruta": None, "titulo": "Plato A vacío", "bpm": 120.0, "bpm_base": 120.0, "pos_ms": 0, "dur_ms": 0, "sonando": False}
    deck_b_info = {"ruta": None, "titulo": "Plato B vacío", "bpm": 120.0, "bpm_base": 120.0, "pos_ms": 0, "dur_ms": 0, "sonando": False}

    
    
    ruta_bpm_cache = os.path.join(raiz_assets, ".bpm_cache.json")

    def _cargar_bpm_disco():
        if os.path.isfile(ruta_bpm_cache):
            try:
                with open(ruta_bpm_cache, "r", encoding="utf-8") as f:
                    datos = json.load(f)
                    if isinstance(datos, dict):
                        for k, v in datos.items():
                            if isinstance(v, list) and len(v) == 2:
                                cache_bpm_dj[k] = (float(v[0]), int(v[1]))
            except Exception:
                pass

    def _guardar_bpm_disco():
        try:
            serializable = {k: [v[0], v[1]] for k, v in cache_bpm_dj.items()}
            with open(ruta_bpm_cache, "w", encoding="utf-8") as f:
                json.dump(serializable, f, ensure_ascii=False, indent=2)
        except Exception:
            pass


    def _analizar_beatgrid_pista(ruta_archivo):
        if ruta_archivo in cache_bpm_dj and len(cache_bpm_dj[ruta_archivo]) == 4:
            return cache_bpm_dj[ruta_archivo]

        bpm_calc = 0.0
        offset_ms = 0
        cue_in_ms = 0
        waveform = []
        muestras_pcm = None
        sr = 8000

        try:
            import mutagen
            audio_tag = mutagen.File(ruta_archivo)
            if audio_tag and getattr(audio_tag, "tags", None):
                for clave in ("TBPM", "tmpo", "BPM", "bpm"):
                    if clave in audio_tag.tags:
                        val_raw = audio_tag.tags[clave]
                        val_num = val_raw[0] if isinstance(val_raw, (list, tuple)) else val_raw
                        bpm_tag = float(str(val_num).strip())
                        if 50.0 <= bpm_tag <= 220.0:
                            bpm_calc = round(bpm_tag, 1)
                            break
        except Exception:
            pass

        try:
            import subprocess, struct
            cmd = ["ffmpeg", "-v", "quiet", "-i", ruta_archivo, "-t", "90", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=6)
            if res.stdout and len(res.stdout) > 24000:
                muestras_pcm = struct.unpack(f"<{len(res.stdout)//2}h", res.stdout)
        except Exception:
            pass

        if muestras_pcm is None:
            try:
                import miniaudio
                dec = miniaudio.decode_file(ruta_archivo, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=sr)
                muestras_pcm = dec.samples[:sr * 90]
            except Exception:
                pass

        if muestras_pcm and len(muestras_pcm) > sr * 10:
            num_barras = 64
            bloque_wf = max(1, len(muestras_pcm) // num_barras)
            picos_wf = [max((abs(x) for x in muestras_pcm[i:i + bloque_wf]), default=0) for i in range(0, num_barras * bloque_wf, bloque_wf)]
            max_wf = max(picos_wf) or 1
            waveform = [round(max(0.15, v / max_wf), 2) for v in picos_wf[:num_barras]]

            inicio_m = min(sr * 5, len(muestras_pcm) // 6)
            fin_m = min(sr * 55, len(muestras_pcm))
            tramo = muestras_pcm[inicio_m:fin_m]

            graves = []
            y_prev = 0.0
            for x in tramo:
                y_prev = y_prev + 0.10 * (x - y_prev)
                graves.append(abs(y_prev))

            win = sr // 200  # 5 ms
            energias = [sum(graves[i:i + win]) / win for i in range(0, len(graves) - win, win)]
            flujo = [max(0.0, energias[i] - energias[i - 1]) for i in range(1, len(energias))]
            umbral = (sum(flujo) / max(1, len(flujo))) * 2.1
            picos = [i for i in range(1, len(flujo) - 1) if flujo[i] > umbral and flujo[i] > flujo[i - 1] and flujo[i] >= flujo[i + 1]]

            if bpm_calc <= 0 and len(picos) >= 8:
                conteo = {}
                for i in range(len(picos)):
                    for j in range(i + 1, min(i + 8, len(picos))):
                        diff = picos[j] - picos[i]
                        if 65 <= diff <= 160:
                            conteo[diff] = conteo.get(diff, 0) + 1
                if conteo:
                    mejor_diff = max(conteo, key=conteo.get)
                    bpm_calc = round(12000.0 / mejor_diff, 1)

            if bpm_calc > 0 and picos:
                while bpm_calc < 85.0:
                    bpm_calc *= 2.0
                while bpm_calc > 165.0:
                    bpm_calc /= 2.0
                pico_maestro = max(picos, key=lambda idx_p: flujo[idx_p])
                tiempo_pico_ms = (inicio_m / sr * 1000.0) + (pico_maestro * 5.0)
                beat_ms = 60000.0 / bpm_calc
                offset_ms = int(round(tiempo_pico_ms % beat_ms))
                # Primer golpe fuerte donde ya hay ritmo real (Cue In automático)
                primer_pico = picos[0]
                cue_in_ms = int((inicio_m / sr * 1000.0) + (primer_pico * 5.0))
        else:
            try:
                tam = os.path.getsize(ruta_archivo)
                with open(ruta_archivo, "rb") as f:
                    datos = f.read(min(tam, 1500000))
                num_barras = 64
                paso = max(1, len(datos) // num_barras)
                vals = [sum(abs(b - 128) for b in datos[i:i + paso:16]) / max(1, len(datos[i:i + paso:16])) for i in range(0, num_barras * paso, paso)]
                max_v = max(vals) or 1
                waveform = [round(max(0.18, v / max_v), 2) for v in vals[:num_barras]]
            except Exception:
                waveform = [0.35] * 64

        if bpm_calc <= 0:
            bpm_calc = 120.0
        while bpm_calc < 85.0:
            bpm_calc *= 2.0
        while bpm_calc > 165.0:
            bpm_calc /= 2.0

        resultado = (round(bpm_calc, 1), int(offset_ms), waveform, int(cue_in_ms))
        cache_bpm_dj[ruta_archivo] = resultado
        _guardar_bpm_disco()
        return resultado



    async def _sincronizar_fase_platos(plato_maestro, plato_entrante):
        info_m = deck_a_info if plato_maestro == "A" else deck_b_info
        info_e = deck_a_info if plato_entrante == "A" else deck_b_info
        deck_e = deck_a if plato_entrante == "A" else deck_b
        bpm_m = info_m["bpm"]
        if bpm_m <= 0:
            return

        rate_m = info_m.get("rate", 1.0) or 1.0
        rate_e = info_e.get("rate", 1.0) or 1.0
        beat_ms_m = 60000.0 / bpm_m
        beat_ms_e = 60000.0 / (info_e["bpm"] if info_e["bpm"] > 0 else bpm_m)

        # 1. Salto inicial aproximado al golpe más cercano
        ahora = time.monotonic()
        pos_m = info_m["pos_ms"] + ((ahora - info_m.get("pos_ts", ahora)) * 1000.0 * rate_m if info_m["sonando"] else 0.0)
        pos_e = info_e["pos_ms"] + ((ahora - info_e.get("pos_ts", ahora)) * 1000.0 * rate_e if info_e["sonando"] else 0.0)

        fase_m = (pos_m - info_m.get("offset_ms", 0)) % beat_ms_m
        fase_e_obj = (fase_m / beat_ms_m) * beat_ms_e

        offset_e = info_e.get("offset_ms", 0)
        if pos_e < 2000 and info_e["dur_ms"] > 30000:
            pos_e = 15000
        num_golpe = max(0, round((pos_e - offset_e) / beat_ms_e))
        destino_ms = int(offset_e + (num_golpe * beat_ms_e) + fase_e_obj)
        if info_e["dur_ms"] > 0:
            destino_ms = max(0, min(info_e["dur_ms"] - 1000, destino_ms))

        await deck_e.seek(ft.Duration(milliseconds=destino_ms))
        info_e["pos_ms"] = destino_ms
        info_e["pos_ts"] = time.monotonic()

        # 2. Bucle de Pitch Bend automático (como Mixxx) durante 2.5s para eliminar la latencia del seek()
        for _ in range(12):
            await asyncio.sleep(0.18)
            if not info_m["sonando"] or not info_e["sonando"]:
                break
            t_now = time.monotonic()
            pm = info_m["pos_ms"] + (t_now - info_m.get("pos_ts", t_now)) * 1000.0 * rate_m
            pe = info_e["pos_ms"] + (t_now - info_e.get("pos_ts", t_now)) * 1000.0 * rate_e

            fm = ((pm - info_m.get("offset_ms", 0)) % beat_ms_m) / beat_ms_m
            fe = ((pe - info_e.get("offset_ms", 0)) % beat_ms_e) / beat_ms_e

            # Error de fase normalizado entre -0.5 y +0.5 golpes
            error_golpe = fm - fe
            if error_golpe > 0.5:
                error_golpe -= 1.0
            elif error_golpe < -0.5:
                error_golpe += 1.0

            # Si el error ya es menor a 12 ms (~0.025 golpes), clavado
            if abs(error_golpe) < 0.025:
                deck_e.playback_rate = rate_e
                deck_e.update()
                break

            # Aplicar Pitch Bend momentáneo (+4% o -4%) para alcanzar el golpe sin cortes
            bend = 1.04 if error_golpe > 0 else 0.96
            deck_e.playback_rate = round(rate_e * bend, 3)
            deck_e.update()

        deck_e.playback_rate = rate_e
        deck_e.update()






    lbl_deck_a_titulo = ft.Text("Plato A: Vacío", size=12, weight=ft.FontWeight.BOLD, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
    lbl_deck_a_meta = ft.Text("BPM: -- • Pitch: 0.0% • 00:00", size=11, color=ft.Colors.CYAN_300)
    # prog_deck_a = ft.ProgressBar(value=0, color=ft.Colors.CYAN_400, bgcolor=ft.Colors.GREY_800)

    lbl_deck_b_titulo = ft.Text("Plato B: Vacío", size=12, weight=ft.FontWeight.BOLD, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
    lbl_deck_b_meta = ft.Text("BPM: -- • Pitch: 0.0% • 00:00", size=11, color=ft.Colors.AMBER_300)
    # prog_deck_b = ft.ProgressBar(value=0, color=ft.Colors.AMBER_400, bgcolor=ft.Colors.GREY_800)

    lbl_estado_autodj = ft.Text("AutoDJ detenido. Carga tu carpeta para empezar.", size=12, color=ft.Colors.GREY_400)
    lbl_crossfade_sec = ft.Text(f"Intercalado: {autodj_crossfade_seg}s", size=12, weight=ft.FontWeight.BOLD, color=ft.Colors.GREEN_300)
    lista_cola_dj_ui = ft.ListView(expand=True, spacing=2)
    
    onda_deck_a_row = ft.Row(spacing=1, alignment=ft.MainAxisAlignment.SPACE_BETWEEN, vertical_alignment=ft.CrossAxisAlignment.CENTER, height=42)
    onda_deck_b_row = ft.Row(spacing=1, alignment=ft.MainAxisAlignment.SPACE_BETWEEN, vertical_alignment=ft.CrossAxisAlignment.CENTER, height=42)

    async def _saltar_en_onda(plato, e: ft.TapEvent):
        info = deck_a_info if plato == "A" else deck_b_info
        deck = deck_a if plato == "A" else deck_b
        if not info["ruta"] or info["dur_ms"] <= 0:
            return
        # Estimar ancho del contenedor de onda (~160px en móvil) o usar proporción
        ancho_est = max(120.0, (page.width or 360) * 0.42)
        ratio = max(0.0, min(1.0, e.local_x / ancho_est))
        destino_ms = int(ratio * info["dur_ms"])
        await deck.seek(ft.Duration(milliseconds=destino_ms))

    gesture_onda_a = ft.GestureDetector(
        on_tap_up=lambda e: page.run_task(_saltar_en_onda, "A", e),
        content=ft.Container(
            bgcolor=ft.Colors.BLACK_45,
            border_radius=4,
            padding=ft.Padding.symmetric(horizontal=2, vertical=2),
            content=onda_deck_a_row,
        ),
    )

    gesture_onda_b = ft.GestureDetector(
        on_tap_up=lambda e: page.run_task(_saltar_en_onda, "B", e),
        content=ft.Container(
            bgcolor=ft.Colors.BLACK_45,
            border_radius=4,
            padding=ft.Padding.symmetric(horizontal=2, vertical=2),
            content=onda_deck_b_row,
        ),
    )



    def _pintar_onda_plato(plato, progreso_0_a_1=0.0):
        info = deck_a_info if plato == "A" else deck_b_info
        fila = onda_deck_a_row if plato == "A" else onda_deck_b_row
        color_activa = ft.Colors.CYAN_300 if plato == "A" else ft.Colors.AMBER_300
        color_inactiva = ft.Colors.CYAN_900 if plato == "A" else ft.Colors.AMBER_900

        wf = info.get("waveform") or [0.25] * 64
        total_b = len(wf)
        idx_cursor = int(progreso_0_a_1 * total_b)

        barras = []
        for idx, amp in enumerate(wf):
            es_cursor = (idx == idx_cursor)
            ya_paso = (idx < idx_cursor)
            # Resaltar picos fuertes (bombos) con un tono más brillante
            es_pico = amp > 0.78
            if es_cursor:
                col = ft.Colors.WHITE
            elif ya_paso:
                col = ft.Colors.WHITE_70 if es_pico else color_activa
            else:
                col = color_activa if es_pico else color_inactiva


            barras.append(
                ft.Container(
                    expand=True,
                    height=max(4, int(amp * 38)),
                    border_radius=1,
                    bgcolor=col,
                )
            )
        fila.controls = barras


    _pintar_onda_plato("A", 0.0)
    _pintar_onda_plato("B", 0.0)

    async def _nudge_fase_plato(plato, delta_ms):
        info = deck_a_info if plato == "A" else deck_b_info
        deck = deck_a if plato == "A" else deck_b
        if not info["ruta"] or info["dur_ms"] <= 0:
            return
        nueva_pos = max(0, min(info["dur_ms"], info["pos_ms"] + delta_ms))
        await deck.seek(ft.Duration(milliseconds=nueva_pos))

    
    arrastrando_deck_a = False
    arrastrando_deck_b = False

    async def _seek_deck_a(e):
        nonlocal arrastrando_deck_a
        arrastrando_deck_a = False
        dur = deck_a_info["dur_ms"]
        if dur > 0:
            ms_dest = int(float(e.control.value) * dur)
            await deck_a.seek(ft.Duration(milliseconds=ms_dest))

    async def _seek_deck_b(e):
        nonlocal arrastrando_deck_b
        arrastrando_deck_b = False
        dur = deck_b_info["dur_ms"]
        if dur > 0:
            ms_dest = int(float(e.control.value) * dur)
            await deck_b.seek(ft.Duration(milliseconds=ms_dest))

    def _start_seek_a(e):
        nonlocal arrastrando_deck_a
        arrastrando_deck_a = True

    def _start_seek_b(e):
        nonlocal arrastrando_deck_b
        arrastrando_deck_b = True

    prog_deck_a = ft.Slider(
        min=0.0,
        max=1.0,
        value=0.0,
        active_color=ft.Colors.CYAN_400,
        inactive_color=ft.Colors.GREY_800,
        on_change_start=_start_seek_a,
        on_change_end=lambda e: page.run_task(_seek_deck_a, e),
    )

    prog_deck_b = ft.Slider(
        min=0.0,
        max=1.0,
        value=0.0,
        active_color=ft.Colors.AMBER_400,
        inactive_color=ft.Colors.GREY_800,
        on_change_start=_start_seek_b,
        on_change_end=lambda e: page.run_task(_seek_deck_b, e),
    )


    slider_crossfader = ft.Slider(
        min=0.0,
        max=1.0,
        value=0.0,
        active_color=ft.Colors.GREEN_400,
        inactive_color=ft.Colors.GREY_700,
        expand=True,
    )

    def _aplicar_volumen_crossfader(pos_cf):
        vol_a = round(max(0.0, min(1.0, (1.0 - pos_cf) ** 0.7)), 3)
        vol_b = round(max(0.0, min(1.0, pos_cf ** 0.7)), 3)
        try:
            deck_a.volume = vol_a
            deck_b.volume = vol_b
            deck_a.update()
            deck_b.update()
        except Exception:
            pass

    slider_crossfader.on_change = lambda e: _aplicar_volumen_crossfader(float(e.control.value))

    async def _on_pos_deck_a(e: fta.AudioPositionChangeEvent):
        pos = max(0, e.position.in_milliseconds if hasattr(e.position, "in_milliseconds") else int(e.position or 0))
        deck_a_info["pos_ms"] = pos
        deck_a_info["pos_ts"] = time.monotonic()
        dur = deck_a_info["dur_ms"]
        if dur > 0:
            # prog_deck_a.value = min(1.0, pos / dur)
            if not arrastrando_deck_a: prog_deck_a.value = min(1.0, pos / dur)
            _pintar_onda_plato("A", min(1.0, pos / dur))
            restante_s = max(0, (dur - pos) // 1000)
            lbl_deck_a_meta.value = f"BPM: {deck_a_info['bpm']} • Restante: -{restante_s}s"
            if autodj_activo and plato_activo == "A" and not autodj_en_transicion:
                if restante_s <= autodj_crossfade_seg and dur > (autodj_crossfade_seg * 1000 + 3000):
                    page.run_task(_ejecutar_transicion_autodj, "A", "B")
        if not app_en_segundo_plano and tabs.selected_index == 7:
            page.update()

  

    async def _on_pos_deck_b(e: fta.AudioPositionChangeEvent):
        pos = max(0, e.position.in_milliseconds if hasattr(e.position, "in_milliseconds") else int(e.position or 0))
        deck_b_info["pos_ms"] = pos
        deck_b_info["pos_ts"] = time.monotonic()
        dur = deck_b_info["dur_ms"]
        if dur > 0:
            # prog_deck_b.value = min(1.0, pos / dur)
            if not arrastrando_deck_b: prog_deck_b.value = min(1.0, pos / dur)
            _pintar_onda_plato("B", min(1.0, pos / dur))
            restante_s = max(0, (dur - pos) // 1000)
            lbl_deck_b_meta.value = f"BPM: {deck_b_info['bpm']} • Restante: -{restante_s}s"
            if autodj_activo and plato_activo == "B" and not autodj_en_transicion:
                if restante_s <= autodj_crossfade_seg and dur > (autodj_crossfade_seg * 1000 + 3000):
                    page.run_task(_ejecutar_transicion_autodj, "B", "A")
        if not app_en_segundo_plano and tabs.selected_index == 7:
            page.update()
            
    async def _on_dur_deck_a(e: fta.AudioDurationChangeEvent):
        dur = e.duration.in_milliseconds if hasattr(e.duration, "in_milliseconds") else int(e.duration or 0)
        if dur > 0:
            deck_a_info["dur_ms"] = dur

    async def _on_dur_deck_b(e: fta.AudioDurationChangeEvent):
        dur = e.duration.in_milliseconds if hasattr(e.duration, "in_milliseconds") else int(e.duration or 0)
        if dur > 0:
            deck_b_info["dur_ms"] = dur

    async def _on_state_deck_a(e: fta.AudioStateChangeEvent):
        if e.state == fta.AudioState.COMPLETED and autodj_activo and plato_activo == "A" and not autodj_en_transicion:
            page.run_task(_ejecutar_transicion_autodj, "A", "B")

    async def _on_state_deck_b(e: fta.AudioStateChangeEvent):
        if e.state == fta.AudioState.COMPLETED and autodj_activo and plato_activo == "B" and not autodj_en_transicion:
            page.run_task(_ejecutar_transicion_autodj, "B", "A")

    deck_a = fta.Audio(
        autoplay=False,
        release_mode=fta.ReleaseMode.STOP,
        on_position_change=_on_pos_deck_a,
        on_duration_change=_on_dur_deck_a,
        on_state_change=_on_state_deck_a,
    )
    deck_b = fta.Audio(
        autoplay=False,
        release_mode=fta.ReleaseMode.STOP,
        on_position_change=_on_pos_deck_b,
        on_duration_change=_on_dur_deck_b,
        on_state_change=_on_state_deck_b,
    )

    page.services.extend([deck_a, deck_b]) if hasattr(page, "services") else page.overlay.extend([deck_a, deck_b])

    def _ruta_para_reproductor_dj(ruta_local):
        if os.path.exists("/storage/emulated/0"):
            return ruta_local
        rel = os.path.relpath(ruta_local, raiz_assets).replace("\\", "/")
        return f"/{rel}"

    def _obtener_duracion_archivo_ms(ruta_local):
        try:
            import mutagen
            f = mutagen.File(ruta_local)
            if f and getattr(f, "info", None) and f.info.length:
                return int(f.info.length * 1000)
        except Exception:
            pass
        return 0


    async def _cargar_pista_en_plato(plato, ruta_local, bpm_objetivo=None):
        titulo = os.path.splitext(os.path.basename(ruta_local))[0]
        bpm_pista, offset_ms, wf, cue_in_ms = await asyncio.to_thread(_analizar_beatgrid_pista, ruta_local)
        dur_respaldo_ms = await asyncio.to_thread(_obtener_duracion_archivo_ms, ruta_local)

        rate = 1.0
        if autodj_sync_bpm and bpm_objetivo and bpm_pista > 0:
            rate = max(0.84, min(1.16, round(bpm_objetivo / bpm_pista, 3)))

        pitch_pct = round((rate - 1.0) * 100.0, 1)
        signo = "+" if pitch_pct > 0 else ""
        src_deck = _ruta_para_reproductor_dj(ruta_local)
        bpm_efectivo = round(bpm_pista * rate, 1)

        if plato == "A":
            deck_a_info.update({
                "ruta": ruta_local, "titulo": titulo, "bpm": bpm_efectivo,
                "bpm_base": bpm_pista, "offset_ms": offset_ms, "cue_in_ms": cue_in_ms,
                "pos_ms": 0, "dur_ms": dur_respaldo_ms, "waveform": wf, "pos_ts": 0.0, "rate": rate
            })
            lbl_deck_a_titulo.value = f"Plato A: {titulo}"
            lbl_deck_a_meta.value = f"BPM: {bpm_efectivo} (Base {bpm_pista}) • {signo}{pitch_pct}%"
            prog_deck_a.value = 0
            _pintar_onda_plato("A", 0.0)
            deck_a.src = ""
            deck_a.update()
            await asyncio.sleep(0.05)
            deck_a.src = src_deck
            deck_a.playback_rate = rate
            deck_a.update()
        else:
            deck_b_info.update({
                "ruta": ruta_local, "titulo": titulo, "bpm": bpm_efectivo,
                "bpm_base": bpm_pista, "offset_ms": offset_ms, "cue_in_ms": cue_in_ms,
                "pos_ms": 0, "dur_ms": dur_respaldo_ms, "waveform": wf, "pos_ts": 0.0, "rate": rate
            })
            lbl_deck_b_titulo.value = f"Plato B: {titulo}"
            lbl_deck_b_meta.value = f"BPM: {bpm_efectivo} (Base {bpm_pista}) • {signo}{pitch_pct}%"
            prog_deck_b.value = 0
            _pintar_onda_plato("B", 0.0)
            deck_b.src = ""
            deck_b.update()
            await asyncio.sleep(0.05)
            deck_b.src = src_deck
            deck_b.playback_rate = rate
            deck_b.update()




    async def _sincronizar_fase_platos(plato_maestro, plato_entrante):
        info_m = deck_a_info if plato_maestro == "A" else deck_b_info
        info_e = deck_a_info if plato_entrante == "A" else deck_b_info
        bpm_m = info_m["bpm"]
        if bpm_m <= 0:
            return

        # Calcular la posición REAL al milisegundo usando el reloj desde el último evento
        ahora = time.monotonic()
        transcurrido_m = (ahora - info_m.get("pos_ts", ahora)) * 1000.0 * info_m.get("rate", 1.0) if info_m["sonando"] else 0.0
        pos_m_real = info_m["pos_ms"] + transcurrido_m

        transcurrido_e = (ahora - info_e.get("pos_ts", ahora)) * 1000.0 * info_e.get("rate", 1.0) if info_e["sonando"] else 0.0
        pos_e_real = info_e["pos_ms"] + transcurrido_e

        # Duración real de 1 golpe en tiempo de reloj (teniendo en cuenta el rate del maestro)
        rate_m = info_m.get("rate", 1.0) or 1.0
        rate_e = info_e.get("rate", 1.0) or 1.0
        beat_ms_archivo_m = 60000.0 / bpm_m
        beat_ms_archivo_e = 60000.0 / (info_e["bpm"] if info_e["bpm"] > 0 else bpm_m)

        # Compensar latencia fija del comando seek (~65ms) en el plato entrante
        latencia_seek_ms = 65.0 * rate_e

        # Fase actual del golpe en el plato maestro (en posición de archivo)
        fase_m_archivo = (pos_m_real - info_m.get("offset_ms", 0)) % beat_ms_archivo_m
        # Convertir esa fracción de golpe al equivalente de archivo del plato entrante
        proporcion_golpe = fase_m_archivo / beat_ms_archivo_m
        fase_e_archivo = proporcion_golpe * beat_ms_archivo_e

        offset_e = info_e.get("offset_ms", 0)
        if pos_e_real < 2000 and info_e["dur_ms"] > 35000:
            pos_e_real = 15000

        num_golpe = max(0, round((pos_e_real - offset_e) / beat_ms_archivo_e))
        seek_destino_ms = int(offset_e + (num_golpe * beat_ms_archivo_e) + fase_e_archivo + latencia_seek_ms)

        if info_e["dur_ms"] > 0:
            seek_destino_ms = max(0, min(info_e["dur_ms"] - 1000, seek_destino_ms))

        deck_dest = deck_a if plato_entrante == "A" else deck_b
        await deck_dest.seek(ft.Duration(milliseconds=seek_destino_ms))
        info_e["pos_ms"] = seek_destino_ms
        info_e["pos_ts"] = time.monotonic()





    async def _ejecutar_transicion_autodj(desde_plato, hacia_plato):
        nonlocal autodj_en_transicion, plato_activo, plato_master_dj, indice_autodj, plato_precargado_manual
        if autodj_en_transicion or not cola_autodj:
            return
        autodj_en_transicion = True
        try:
            info_origen = deck_a_info if desde_plato == "A" else deck_b_info
            info_destino = deck_b_info if hacia_plato == "B" else deck_a_info
            deck_origen = deck_a if desde_plato == "A" else deck_b
            deck_destino = deck_b if hacia_plato == "B" else deck_a

            bpm_maestro = info_origen["bpm"]

            # 1. Cargar siguiente canción de la cola (o respetar la precargada manualmente)
            if plato_precargado_manual == hacia_plato and info_destino["ruta"]:
                plato_precargado_manual = None
                if info_destino["ruta"] in cola_autodj:
                    indice_autodj = cola_autodj.index(info_destino["ruta"])
            else:
                indice_autodj = (indice_autodj + 1) % len(cola_autodj)
                siguiente_ruta = cola_autodj[indice_autodj]
                lbl_estado_autodj.value = f"🤖 AutoDJ: Analizando siguiente tema en Plato {hacia_plato}..."
                _actualizar_cola_dj_ui()
                page.update()
                await _cargar_pista_en_plato(hacia_plato, siguiente_ruta, bpm_objetivo=bpm_maestro)
                await asyncio.sleep(0.15)

            # 2. Calcular velocidad sincronizada (si están dentro del rango DJ ±16%)
            bpm_base_dest = info_destino.get("bpm_base") or info_destino["bpm"] or bpm_maestro
            if bpm_base_dest * 1.6 < bpm_maestro:
                bpm_base_dest *= 2.0
            elif bpm_base_dest * 0.6 > bpm_maestro:
                bpm_base_dest /= 2.0

            ratio_bpm = bpm_maestro / max(1.0, bpm_base_dest)
            if autodj_sync_bpm and 0.84 <= ratio_bpm <= 1.18:
                rate_inicial = round(ratio_bpm, 3)
            else:
                rate_inicial = 1.0

            info_destino["rate"] = rate_inicial
            info_destino["bpm"] = round(bpm_base_dest * rate_inicial, 1)
            deck_destino.playback_rate = rate_inicial
            deck_destino.update()

            # 3. Arrancar plato entrante en su primer golpe fuerte (Cue In)
            await deck_destino.play()
            info_destino["sonando"] = True
            if hacia_plato == "B":
                btn_play_deck_b.icon = ft.Icons.PAUSE
            else:
                btn_play_deck_a.icon = ft.Icons.PAUSE

            cue_ms = info_destino.get("cue_in_ms", 0)
            if cue_ms > 500:
                await deck_destino.seek(ft.Duration(milliseconds=cue_ms))
                info_destino["pos_ms"] = cue_ms
                info_destino["pos_ts"] = time.monotonic()

            # 4. Alinear golpes (Beat Sync)
            if autodj_sync_bpm and 0.84 <= ratio_bpm <= 1.18:
                await _sincronizar_fase_platos(desde_plato, hacia_plato)

            lbl_estado_autodj.value = f"🎛 AutoDJ mezclando en fase ({autodj_crossfade_seg}s)..."
            page.update()

            # 5. Crossfade suave
            pasos = max(12, autodj_crossfade_seg * 4)
            espera_paso = autodj_crossfade_seg / pasos
            inicio_cf = 0.0 if hacia_plato == "B" else 1.0
            fin_cf = 1.0 if hacia_plato == "B" else 0.0

            step = 1
            while step <= pasos:
                if not autodj_activo:
                    break
                if not deck_a_info["sonando"] and not deck_b_info["sonando"]:
                    await asyncio.sleep(0.2)
                    continue

                progreso = step / pasos
                pos_actual_cf = inicio_cf + (fin_cf - inicio_cf) * progreso
                slider_crossfader.value = pos_actual_cf
                _aplicar_volumen_crossfader(pos_actual_cf)
                if not app_en_segundo_plano and tabs.selected_index == 7:
                    page.update()
                await asyncio.sleep(espera_paso)
                step += 1

            # 6. Finalizar transición, pasar la corona y devolver tempo original suavemente
            if autodj_activo:
                await deck_origen.pause()
                deck_origen.volume = 0.0
                deck_origen.update()
                deck_destino.volume = 1.0
                deck_destino.update()
                info_origen["sonando"] = False
                if desde_plato == "A":
                    btn_play_deck_a.icon = ft.Icons.PLAY_ARROW
                else:
                    btn_play_deck_b.icon = ft.Icons.PLAY_ARROW


                plato_activo = hacia_plato
                plato_master_dj = hacia_plato
                _actualizar_visual_master_dj()

                # Devolver progresivamente el pitch a 1.0 (0%) para que suene a su velocidad natural
                if abs(rate_inicial - 1.0) > 0.005:
                    for k in range(1, 6):
                        if not autodj_activo:
                            break
                        r_interp = round(rate_inicial + (1.0 - rate_inicial) * (k / 5.0), 3)
                        deck_destino.playback_rate = r_interp
                        deck_destino.update()
                        info_destino["rate"] = r_interp
                        info_destino["bpm"] = round(bpm_base_dest * r_interp, 1)
                        await asyncio.sleep(0.4)

                lbl_estado_autodj.value = f"👑 AutoDJ activo en Plato {plato_activo} ({info_destino['bpm']} BPM)"
                page.update()
        finally:
            autodj_en_transicion = False


            
    async def cargar_cancion_manual_plato(plato, ruta_local):
        nonlocal cola_autodj, indice_autodj, plato_activo, plato_precargado_manual
        if not cola_autodj:
            cola_autodj = [os.path.join(ruta_actual, f) for f in canciones_locales]
        if ruta_local in cola_autodj:
            indice_autodj = cola_autodj.index(ruta_local)

        otro_sonando = (deck_b_info["sonando"] if plato == "A" else deck_a_info["sonando"])
        bpm_ref = (deck_b_info["bpm"] if plato == "A" else deck_a_info["bpm"]) if otro_sonando else None

        await _cargar_pista_en_plato(plato, ruta_local, bpm_objetivo=bpm_ref)
        await asyncio.sleep(0.1)

        if otro_sonando:
            # Si el otro plato ya está sonando, dejamos este listo en pausa para la mezcla
            plato_precargado_manual = plato
            if plato == "A":
                deck_a_info["sonando"] = False
                btn_play_deck_a.icon = ft.Icons.PLAY_ARROW
            else:
                deck_b_info["sonando"] = False
                btn_play_deck_b.icon = ft.Icons.PLAY_ARROW
            lbl_estado_autodj.value = f"⏳ Lista en Plato {plato} (entrará en la próxima mezcla)"
        else:
            # Si no sonaba nada, arrancamos este plato directamente
            plato_precargado_manual = None
            plato_activo = plato
            if plato == "A":
                await deck_a.play()
                deck_a_info["sonando"] = True
                btn_play_deck_a.icon = ft.Icons.PAUSE
                slider_crossfader.value = 0.0
                _aplicar_volumen_crossfader(0.0)
            else:
                await deck_b.play()
                deck_b_info["sonando"] = True
                btn_play_deck_b.icon = ft.Icons.PAUSE
                slider_crossfader.value = 1.0
                _aplicar_volumen_crossfader(1.0)
            lbl_estado_autodj.value = f"🎧 Sonando en Plato {plato}: {os.path.splitext(os.path.basename(ruta_local))[0]}"

        _actualizar_cola_dj_ui()
        page.update()



    async def forzar_mezcla_ahora(e=None):
        nonlocal autodj_activo, cola_autodj, indice_autodj
        if autodj_en_transicion:
            return
        if not cola_autodj:
            if not canciones_locales:
                lbl_estado_autodj.value = "⚠ No hay canciones en la carpeta actual."
                page.update()
                return
            cola_autodj = [os.path.join(ruta_actual, f) for f in canciones_locales]
            indice_autodj = 0

        autodj_activo = True
        btn_toggle_autodj.content = "Detener AutoDJ"
        btn_toggle_autodj.icon = ft.Icons.STOP_ROUNDED
        btn_toggle_autodj.bgcolor = ft.Colors.RED_700

        destino = "B" if plato_activo == "A" else "A"
        await _ejecutar_transicion_autodj(plato_activo, destino)


    def _actualizar_cola_dj_ui():
        if not cola_autodj and canciones_locales:
            cola_autodj.extend([os.path.join(ruta_actual, f) for f in canciones_locales])
        lista_cola_dj_ui.controls.clear()
        for idx, r in enumerate(cola_autodj):
            es_act = (idx == indice_autodj)
            nombre_pista = os.path.splitext(os.path.basename(r))[0]
            lista_cola_dj_ui.controls.append(
                ft.ListTile(
                    dense=True,
                    content_padding=ft.Padding.symmetric(horizontal=4, vertical=0),
                    leading=ft.Icon(
                        ft.Icons.GRAPHIC_EQ if es_act else ft.Icons.QUEUE_MUSIC,
                        size=16,
                        color=ft.Colors.GREEN_400 if es_act else ft.Colors.GREY_500,
                    ),
                    title=ft.Text(
                        f"{idx + 1}. {nombre_pista}",
                        size=12,
                        weight=ft.FontWeight.BOLD if es_act else None,
                        color=ft.Colors.GREEN_300 if es_act else ft.Colors.GREY_200,
                        max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    ),
                    trailing=ft.Row(
                        tight=True,
                        spacing=4,
                        controls=[
                            ft.OutlinedButton(
                                "A",
                                tooltip="Cargar y sonar en Plato A",
                                style=ft.ButtonStyle(padding=ft.Padding.symmetric(horizontal=8, vertical=0)),
                                on_click=lambda _, ruta=r: page.run_task(cargar_cancion_manual_plato, "A", ruta),
                            ),
                            ft.OutlinedButton(
                                "B",
                                tooltip="Cargar y sonar en Plato B",
                                style=ft.ButtonStyle(padding=ft.Padding.symmetric(horizontal=8, vertical=0)),
                                on_click=lambda _, ruta=r: page.run_task(cargar_cancion_manual_plato, "B", ruta),
                            ),
                        ],
                    ),
                )
            )


    async def iniciar_detener_autodj(e=None):
        nonlocal autodj_activo, cola_autodj, indice_autodj, plato_activo, plato_master_dj, plato_precargado_manual

        if autodj_activo:
            autodj_activo = False
            btn_toggle_autodj.content = "Iniciar AutoDJ"
            btn_toggle_autodj.icon = ft.Icons.PLAY_ARROW
            btn_toggle_autodj.bgcolor = ft.Colors.GREEN_700
            lbl_estado_autodj.value = "AutoDJ pausado."
            try:
                await deck_a.pause()
                await deck_b.pause()
            except Exception:
                pass
            deck_a_info["sonando"] = False          # <--- AÑADIDO
            deck_b_info["sonando"] = False          # <--- AÑADIDO
            btn_play_deck_a.icon = ft.Icons.PLAY_ARROW  # <--- AÑADIDO
            btn_play_deck_b.icon = ft.Icons.PLAY_ARROW  # <--- AÑADIDO
            page.update()
            return

        if not canciones_locales:
            lbl_estado_autodj.value = "⚠ No hay canciones en la carpeta actual."
            page.update()
            return

        if esta_reproduciendo:
            await toggle_play_pause(None)

        cola_autodj = [os.path.join(ruta_actual, f) for f in canciones_locales]
        indice_autodj = 0
        plato_activo = "A"
        plato_master_dj = "A"
        plato_precargado_manual = None
        autodj_activo = True

        btn_toggle_autodj.content = "Detener AutoDJ"
        btn_toggle_autodj.icon = ft.Icons.STOP_ROUNDED
        btn_toggle_autodj.bgcolor = ft.Colors.RED_700
        lbl_estado_autodj.value = f"▶ AutoDJ activo (mezcla a los -{autodj_crossfade_seg}s)"
        _actualizar_cola_dj_ui()

        slider_crossfader.value = 0.0
        _aplicar_volumen_crossfader(0.0)
        await _cargar_pista_en_plato("A", cola_autodj[0])
        await asyncio.sleep(0.1)
        await deck_a.play()
        deck_a_info["sonando"] = True
        btn_play_deck_a.icon = ft.Icons.PAUSE      # <--- AÑADIDO
        btn_play_deck_b.icon = ft.Icons.PLAY_ARROW # <--- AÑADIDO
        page.update()


    def on_cambiar_tiempo_crossfade(e):
        nonlocal autodj_crossfade_seg
        autodj_crossfade_seg = int(e.control.value)
        lbl_crossfade_sec.value = f"Intercalado: {autodj_crossfade_seg}s"
        page.update()

    def on_toggle_sync_bpm(e):
        nonlocal autodj_sync_bpm
        autodj_sync_bpm = bool(e.control.value)
        page.update()

    btn_toggle_autodj = ft.Button(
        "Iniciar AutoDJ",
        icon=ft.Icons.PLAY_ARROW,
        bgcolor=ft.Colors.GREEN_700,
        color=ft.Colors.WHITE,
        on_click=lambda e: page.run_task(iniciar_detener_autodj, e),
    )
    
    btn_mezclar_ahora = ft.Button(
        "Mezclar ahora",
        icon=ft.Icons.SWAP_HORIZ_ROUNDED,
        bgcolor=ft.Colors.CYAN_800,
        color=ft.Colors.WHITE,
        on_click=lambda e: page.run_task(forzar_mezcla_ahora, e),
    )

    async def toggle_play_deck_a(e=None):
        if not deck_a_info["ruta"]:
            return
        if deck_a_info["sonando"]:
            await deck_a.pause()
            deck_a_info["sonando"] = False
            btn_play_deck_a.icon = ft.Icons.PLAY_ARROW
        else:
            await deck_a.play()
            deck_a_info["sonando"] = True
            btn_play_deck_a.icon = ft.Icons.PAUSE
        page.update()

    async def toggle_play_deck_b(e=None):
        if not deck_b_info["ruta"]:
            return
        if deck_b_info["sonando"]:
            await deck_b.pause()
            deck_b_info["sonando"] = False
            btn_play_deck_b.icon = ft.Icons.PLAY_ARROW
        else:
            await deck_b.play()
            deck_b_info["sonando"] = True
            btn_play_deck_b.icon = ft.Icons.PAUSE
        page.update()

    btn_play_deck_a = ft.IconButton(
        icon=ft.Icons.PLAY_ARROW,
        icon_size=22,
        icon_color=ft.Colors.CYAN_300,
        tooltip="Play / Pausa Plato A",
        on_click=lambda e: page.run_task(toggle_play_deck_a, e),
    )

    btn_play_deck_b = ft.IconButton(
        icon=ft.Icons.PLAY_ARROW,
        icon_size=22,
        icon_color=ft.Colors.AMBER_300,
        tooltip="Play / Pausa Plato B",
        on_click=lambda e: page.run_task(toggle_play_deck_b, e),
    )

    def _ajustar_bpm_plato(plato, delta_bpm):
        info = deck_a_info if plato == "A" else deck_b_info
        if not info["ruta"]:
            return
        nuevo_bpm = round(max(60.0, min(200.0, info["bpm"] + delta_bpm)), 1)
        info["bpm"] = nuevo_bpm

        # Guardar este nuevo BPM como referencia real de la canción
        offset_actual = cache_bpm_dj.get(info["ruta"], (nuevo_bpm, 0))[1]
        cache_bpm_dj[info["ruta"]] = (nuevo_bpm, offset_actual)
        _guardar_bpm_disco()

        # Mantener velocidad normal sobre el nuevo BPM calibrado (o sincronizar si el otro suena)
        otro = deck_b_info if plato == "A" else deck_a_info
        if autodj_sync_bpm and otro["sonando"] and otro["bpm"] > 0:
            rate = max(0.75, min(1.30, round(otro["bpm"] / nuevo_bpm, 3)))
        else:
            rate = 1.0

        info["rate"] = rate  # <--- MOVIDO AQUÍ ABAJO
        pitch_pct = round((rate - 1.0) * 100.0, 1)
        signo = "+" if pitch_pct > 0 else ""

        if plato == "A":
            deck_a.playback_rate = rate
            deck_a.update()
            lbl_deck_a_meta.value = f"BPM: {nuevo_bpm} ({signo}{pitch_pct}%)"
        else:
            deck_b.playback_rate = rate
            deck_b.update()
            lbl_deck_b_meta.value = f"BPM: {nuevo_bpm} ({signo}{pitch_pct}%)"
        page.update()


    async def _sync_manual_plato(plato_pulsado):
        # Si pulsas SYNC en el plato que tiene la corona, sincroniza el otro hacia este;
        # si pulsas SYNC en el otro plato, sincroniza este hacia el que tiene la corona.
        if plato_pulsado == plato_master_dj:
            maestro = plato_master_dj
            esclavo = "B" if maestro == "A" else "A"
        else:
            maestro = plato_master_dj
            esclavo = plato_pulsado

        info_m = deck_a_info if maestro == "A" else deck_b_info
        info_e = deck_a_info if esclavo == "A" else deck_b_info
        if not info_m["ruta"] or not info_e["ruta"]:
            lbl_estado_autodj.value = "⚠ Carga canciones en ambos platos para sincronizar."
            page.update()
            return

        bpm_objetivo = info_m["bpm"]
        bpm_base = info_e.get("bpm_base") or info_e["bpm"] or bpm_objetivo

        if bpm_base * 1.6 < bpm_objetivo:
            bpm_base *= 2.0
        elif bpm_base * 0.6 > bpm_objetivo:
            bpm_base /= 2.0

        rate = max(0.75, min(1.35, round(bpm_objetivo / bpm_base, 3)))
        info_e["bpm"] = round(bpm_base * rate, 1)
        info_e["rate"] = rate
        pitch_pct = round((rate - 1.0) * 100.0, 1)
        signo = "+" if pitch_pct > 0 else ""

        if esclavo == "A":
            deck_a.playback_rate = rate
            deck_a.update()
            lbl_deck_a_meta.value = f"BPM: {info_e['bpm']} ({signo}{pitch_pct}%)"
            if not deck_a_info["sonando"]:
                await deck_a.play()
                deck_a_info["sonando"] = True
                btn_play_deck_a.icon = ft.Icons.PAUSE
        else:
            deck_b.playback_rate = rate
            deck_b.update()
            lbl_deck_b_meta.value = f"BPM: {info_e['bpm']} ({signo}{pitch_pct}%)"
            if not deck_b_info["sonando"]:
                await deck_b.play()
                deck_b_info["sonando"] = True
                btn_play_deck_b.icon = ft.Icons.PAUSE

        await asyncio.sleep(0.08)
        await _sincronizar_fase_platos(maestro, esclavo)
        lbl_estado_autodj.value = f"👑 Master {maestro} ({bpm_objetivo} BPM) ➔ Plato {esclavo} sincronizado"
        page.update()




        
    taps_tempo_a = []
    taps_tempo_b = []

    def registrar_tap_tempo(plato):
        ahora = time.monotonic()
        lista_taps = taps_tempo_a if plato == "A" else taps_tempo_b
        info = deck_a_info if plato == "A" else deck_b_info
        if not info["ruta"]:
            return

        # Reiniciar si han pasado más de 2.5 segundos desde el último toque
        if lista_taps and (ahora - lista_taps[-1]) > 2.5:
            lista_taps.clear()

        lista_taps.append(ahora)
        if len(lista_taps) > 8:
            del lista_taps[0]

        if len(lista_taps) >= 2:
            intervalos = [lista_taps[i] - lista_taps[i - 1] for i in range(1, len(lista_taps))]
            media_seg = sum(intervalos) / len(intervalos)
            if media_seg > 0:
                bpm_tap = round(max(60.0, min(200.0, 60.0 / media_seg)), 1)
                info["bpm"] = bpm_tap
                offset_act = cache_bpm_dj.get(info["ruta"], (bpm_tap, 0))[1]
                cache_bpm_dj[info["ruta"]] = (bpm_tap, offset_act)
                _guardar_bpm_disco()

                if plato == "A":
                    lbl_deck_a_meta.value = f"BPM: {bpm_tap} (Tap x{len(lista_taps)})"
                else:
                    lbl_deck_b_meta.value = f"BPM: {bpm_tap} (Tap x{len(lista_taps)})"
                page.update()

    async def sincronizar_ambos_platos(e=None):
        if not deck_a_info["ruta"] or not deck_b_info["ruta"]:
            lbl_estado_autodj.value = "⚠ Carga una canción en ambos platos para sincronizar."
            page.update()
            return

        # Decidir cuál manda (maestro) y cuál se sincroniza (esclavo)
        if deck_a_info["sonando"] and not deck_b_info["sonando"]:
            maestro, esclavo = "A", "B"
        elif deck_b_info["sonando"] and not deck_a_info["sonando"]:
            maestro, esclavo = "B", "A"
        else:
            # Si ambos suenan (o ambos están en pausa), manda el plato activo según el crossfader
            maestro = "A" if slider_crossfader.value <= 0.5 else "B"
            esclavo = "B" if maestro == "A" else "A"

        await _sync_manual_plato(esclavo)

    def _ajustar_beatgrid_aqui(plato):
        info = deck_a_info if plato == "A" else deck_b_info
        if not info["ruta"] or info["bpm"] <= 0:
            return
        ahora = time.monotonic()
        rate = info.get("rate", 1.0) or 1.0
        pos_exacta = info["pos_ms"] + ((ahora - info.get("pos_ts", ahora)) * 1000.0 * rate if info["sonando"] else 0.0)
        beat_ms = 60000.0 / info["bpm"]
        nuevo_offset = int(round(pos_exacta % beat_ms))
        info["offset_ms"] = nuevo_offset
        wf = info.get("waveform") or [0.35] * 64
        cache_bpm_dj[info["ruta"]] = (info["bpm"], nuevo_offset, wf)
        _guardar_bpm_disco()
        lbl_estado_autodj.value = f"📍 Beatgrid Plato {plato} fijado en golpe actual"
        page.update()

    def _actualizar_visual_master_dj():
        es_a = (plato_master_dj == "A")
        btn_master_a.icon_color = ft.Colors.AMBER_300 if es_a else ft.Colors.GREY_600
        btn_master_a.bgcolor = ft.Colors.AMBER_900 if es_a else ft.Colors.TRANSPARENT
        btn_master_b.icon_color = ft.Colors.AMBER_300 if not es_a else ft.Colors.GREY_600
        btn_master_b.bgcolor = ft.Colors.AMBER_900 if not es_a else ft.Colors.TRANSPARENT

    def _establecer_master_dj(plato):
        nonlocal plato_master_dj
        plato_master_dj = plato
        _actualizar_visual_master_dj()
        lbl_estado_autodj.value = f"👑 Plato {plato} fijado como Master (fija el tempo)"
        page.update()

    btn_master_a = ft.IconButton(
        icon=ft.Icons.WORKSPACE_PREMIUM_ROUNDED,
        icon_size=18,
        icon_color=ft.Colors.AMBER_300,
        bgcolor=ft.Colors.AMBER_900,
        tooltip="Master Sync (este plato fija el BPM)",
        on_click=lambda _: _establecer_master_dj("A"),
    )

    btn_master_b = ft.IconButton(
        icon=ft.Icons.WORKSPACE_PREMIUM_ROUNDED,
        icon_size=18,
        icon_color=ft.Colors.GREY_600,
        bgcolor=ft.Colors.TRANSPARENT,
        tooltip="Master Sync (este plato fija el BPM)",
        on_click=lambda _: _establecer_master_dj("B"),
    )



    vista_dj = ft.Container(
        padding=ft.Padding.symmetric(horizontal=12, vertical=8),
        expand=True,
        content=ft.Column(
            spacing=8,
            expand=True,
            controls=[
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    wrap=True,
                    controls=[
                        ft.Row(
                            spacing=6,
                            controls=[btn_toggle_autodj, btn_mezclar_ahora],
                        ),
                        ft.Row(
                            spacing=4,
                            controls=[
                                ft.Text("Sync BPM", size=12),
                                ft.Switch(value=True, active_color=ft.Colors.CYAN_300, on_change=on_toggle_sync_bpm),
                            ],
                        ),
                    ],
                ),

                lbl_estado_autodj,
                ft.Row(
                    spacing=8,
                    controls=[
                        ft.Container(
                            expand=True,
                            padding=8,
                            bgcolor=ft.Colors.GREY_900,
                            border_radius=8,
                            border=ft.Border.all(1, ft.Colors.CYAN_700),
                            content=ft.Column([
                                ft.Row([ft.Container(content=lbl_deck_a_titulo, expand=True), btn_play_deck_a], spacing=2),
                                lbl_deck_a_meta,
                                ft.Container(
                                    padding=ft.Padding.symmetric(vertical=2),
                                    content=gesture_onda_a,
                                ),
                                ft.Row(
                                    spacing=1,
                                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                    controls=[
                                        ft.IconButton(icon=ft.Icons.FAST_REWIND_ROUNDED, icon_size=16, tooltip="Atrasar golpe (-30ms)", on_click=lambda _: page.run_task(_nudge_fase_plato, "A", -30)),
                                        ft.IconButton(icon=ft.Icons.REMOVE_CIRCLE_OUTLINE, icon_size=16, tooltip="-0.5 BPM", on_click=lambda _: _ajustar_bpm_plato("A", -0.5)),
                                        ft.OutlinedButton("GRID", tooltip="Fijar primer golpe aquí", style=ft.ButtonStyle(padding=ft.Padding.symmetric(horizontal=4, vertical=0)), on_click=lambda _: _ajustar_beatgrid_aqui("A")),
                                        ft.Row(
                                            spacing=2,
                                            tight=True,
                                            controls=[
                                                ft.OutlinedButton("SYNC", style=ft.ButtonStyle(padding=ft.Padding.symmetric(horizontal=6, vertical=0)), on_click=lambda _: page.run_task(_sync_manual_plato, "A")),
                                                btn_master_a,
                                            ],
                                        ),
                                        ft.IconButton(icon=ft.Icons.ADD_CIRCLE_OUTLINE, icon_size=16, tooltip="+0.5 BPM", on_click=lambda _: _ajustar_bpm_plato("A", 0.5)),
                                        ft.IconButton(icon=ft.Icons.FAST_FORWARD_ROUNDED, icon_size=16, tooltip="Adelantar golpe (+30ms)", on_click=lambda _: page.run_task(_nudge_fase_plato, "A", 30)),
                                    ],
                                ),
                                prog_deck_a,
                            ], spacing=2),
                        ),
                        ft.Container(
                            expand=True,
                            padding=8,
                            bgcolor=ft.Colors.GREY_900,
                            border_radius=8,
                            border=ft.Border.all(1, ft.Colors.AMBER_700),
                            content=ft.Column([
                                ft.Row([ft.Container(content=lbl_deck_b_titulo, expand=True), btn_play_deck_b], spacing=2),
                                lbl_deck_b_meta,
                                ft.Container(
                                    padding=ft.Padding.symmetric(vertical=2),
                                    content=gesture_onda_b,
                                ),
                                ft.Row(
                                    spacing=1,
                                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                    controls=[
                                        ft.IconButton(icon=ft.Icons.FAST_REWIND_ROUNDED, icon_size=16, tooltip="Atrasar golpe (-30ms)", on_click=lambda _: page.run_task(_nudge_fase_plato, "B", -30)),
                                        ft.IconButton(icon=ft.Icons.REMOVE_CIRCLE_OUTLINE, icon_size=16, tooltip="-0.5 BPM", on_click=lambda _: _ajustar_bpm_plato("B", -0.5)),
                                        ft.OutlinedButton("GRID", tooltip="Fijar primer golpe aquí", style=ft.ButtonStyle(padding=ft.Padding.symmetric(horizontal=4, vertical=0)), on_click=lambda _: _ajustar_beatgrid_aqui("B")),
                                        ft.Row(
                                            spacing=2,
                                            tight=True,
                                            controls=[
                                                ft.OutlinedButton("SYNC", style=ft.ButtonStyle(padding=ft.Padding.symmetric(horizontal=6, vertical=0)), on_click=lambda _: page.run_task(_sync_manual_plato, "B")),
                                                btn_master_b,
                                            ],
                                        ),
                                        ft.IconButton(icon=ft.Icons.ADD_CIRCLE_OUTLINE, icon_size=16, tooltip="+0.5 BPM", on_click=lambda _: _ajustar_bpm_plato("B", 0.5)),
                                        ft.IconButton(icon=ft.Icons.FAST_FORWARD_ROUNDED, icon_size=16, tooltip="Adelantar golpe (+30ms)", on_click=lambda _: page.run_task(_nudge_fase_plato, "B", 30)),
                                    ],
                                ),
                                prog_deck_b,
                            ], spacing=2),
                        ),
                    ],
                ),
                ft.Container(
                    alignment=ft.Alignment.CENTER,
                    content=ft.Button(
                        "SINCRONIZAR GOLPES (BEAT SYNC)",
                        icon=ft.Icons.SYNC_ROUNDED,
                        bgcolor=ft.Colors.BLUE_700,
                        color=ft.Colors.WHITE,
                        on_click=lambda e: page.run_task(sincronizar_ambos_platos, e),
                    ),
                ),



                ft.Container(
                    padding=ft.Padding.symmetric(horizontal=10, vertical=4),
                    bgcolor=ft.Colors.GREY_900,
                    border_radius=8,
                    content=ft.Column(
                        spacing=0,
                        controls=[
                            ft.Row(
                                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                controls=[
                                    ft.Text("DECK A", size=10, weight=ft.FontWeight.BOLD, color=ft.Colors.CYAN_300),
                                    ft.Text("CROSSFADER", size=10, color=ft.Colors.GREY_400),
                                    ft.Text("DECK B", size=10, weight=ft.FontWeight.BOLD, color=ft.Colors.AMBER_300),
                                ],
                            ),
                            slider_crossfader,
                        ],
                    ),
                ),
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        lbl_crossfade_sec,
                        ft.Slider(
                            min=5,
                            max=30,
                            divisions=25,
                            value=15,
                            expand=True,
                            active_color=ft.Colors.GREEN_400,
                            on_change=on_cambiar_tiempo_crossfade,
                        ),
                    ],
                ),
                ft.Divider(height=1),
                ft.Text("Cola de sesión AutoDJ (carpeta actual):", size=12, weight=ft.FontWeight.BOLD),
                lista_cola_dj_ui,
            ],
        ),
    )
    # ================= FIN MODO AUTODJ =================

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
        content=ft.Icon(ft.Icons.ALBUM_ROUNDED, size=110, color=ft.Colors.AMBER_300),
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
        active_color=ft.Colors.AMBER_300,
        inactive_color=ft.Colors.GREY_700,
        on_change_start=on_slider_start,
        on_change_end=lambda e: page.run_task(on_slider_end, e),
    )

    btn_play_pause_coche = ft.IconButton(
        icon=ft.Icons.PLAY_CIRCLE_FILLED_ROUNDED,
        icon_size=88,
        icon_color=ft.Colors.AMBER_300,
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

        if ruta_img and os.path.isfile(ruta_img):
            img_caratula_coche.src = ruta_img
            img_caratula_coche.visible = True
            icono_caratula_coche.visible = False
        else:
            img_caratula_coche.visible = False
            icono_caratula_coche.visible = True

    vista_coche = ft.Container(
        padding=ft.Padding.symmetric(horizontal=20, vertical=12),
        expand=True,
        bgcolor=ft.Colors.BLACK,
        content=ft.Column(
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
        ),
    )
    # ================= FIN MODO COCHE =================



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
        barra_reproductor.visible = (idx != 8)
        if idx == 6:
            generar_sugerencias_historial()
        elif idx == 7:
            _actualizar_cola_dj_ui()
        elif idx == 8:
            actualizar_vista_coche()
        page.update()

    tabs = ft.Tabs(
        selected_index=0,
        length=9,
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
                                ft.Tab(label="Mi Música", icon=ft.Icons.LIBRARY_MUSIC),
                                ft.Tab(label="Buscar", icon=ft.Icons.SEARCH),
                                ft.Tab(label="Descargar", icon=ft.Icons.CLOUD_DOWNLOAD),
                                ft.Tab(label="Radio", icon=ft.Icons.RADIO),
                                ft.Tab(label="Spotify", icon=ft.Icons.ALBUM),
                                ft.Tab(label="Historial", icon=ft.Icons.HISTORY),
                                ft.Tab(
                                    label="Para ti",
                                    icon=ft.Container(
                                        width=28,
                                        height=24,
                                        content=ft.Stack(
                                            controls=[
                                                ft.Container(
                                                    right=1,
                                                    top=0,
                                                    content=ft.Icon(
                                                        ft.Icons.WB_SUNNY_ROUNDED,
                                                        size=12,
                                                        color=ft.Colors.AMBER_300,
                                                    ),
                                                ),
                                                ft.Container(
                                                    left=0,
                                                    top=2,
                                                    content=ft.Icon(
                                                        ft.Icons.PARK_ROUNDED,
                                                        size=15,
                                                        color=ft.Colors.GREEN_400,
                                                    ),
                                                ),
                                                ft.Container(
                                                    right=2,
                                                    bottom=0,
                                                    content=ft.Icon(
                                                        ft.Icons.HEADPHONES_ROUNDED,
                                                        size=18,
                                                        color=ft.Colors.CYAN_300,
                                                    ),
                                                ),
                                            ],
                                        ),
                                    ),
                                ),
                                ft.Tab(
                                    label="DJ",
                                    icon=ft.Icon(ft.Icons.EQUALIZER_ROUNDED, color=ft.Colors.CYAN_300),
                                ),
                                ft.Tab(
                                    label="Coche",
                                    icon=ft.Icon(ft.Icons.DIRECTIONS_CAR_ROUNDED, color=ft.Colors.AMBER_300),
                                ),
                            ],
                        ),
                        logo_ar_player,
                    ],
                ),
                ft.TabBarView(
                    expand=True,
                    controls=[
                        vista_biblioteca,
                        vista_buscador,
                        vista_descargador,
                        vista_radio,
                        vista_spotify,
                        vista_historial,
                        vista_sugerencias,
                        vista_dj,
                        vista_coche,
                    ],
                ),
            ],
        ),
    )



    lista_lyrics_ui = ft.ListView(expand=True, spacing=6, auto_scroll=False)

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
                prev_txt = lista_lyrics_ui.controls[indice_linea_lrc]
                prev_txt.color = ft.Colors.GREY_400
                prev_txt.weight = None
                prev_txt.size = 13
            curr_txt = lista_lyrics_ui.controls[nuevo_idx]
            curr_txt.color = ft.Colors.AMBER_300
            curr_txt.weight = ft.FontWeight.BOLD
            curr_txt.size = 15
            indice_linea_lrc = nuevo_idx
            try:
                lista_lyrics_ui.scroll_to(key=f"lyr_{nuevo_idx}", duration=250)
            except Exception:
                pass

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
                            ft.Text(texto, key=f"lyr_{i}", size=13, color=ft.Colors.GREY_400, text_align=ft.TextAlign.CENTER)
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
        if not titulo_buscar or titulo_buscar == "Ninguna canción":
            lista_lyrics_ui.controls.append(ft.Text("Reproduce una canción para ver su letra.", size=12, color=ft.Colors.GREY_400))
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
                    nonlocal lineas_lrc_actuales
                    lineas_lrc_actuales = parsear_lrc(contenido)
                    for i, (_, texto) in enumerate(lineas_lrc_actuales):
                        lista_lyrics_ui.controls.append(
                            ft.Text(texto, key=f"lyr_{i}", size=13, color=ft.Colors.GREY_400, text_align=ft.TextAlign.CENTER)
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
        btn_ver_lyrics.icon_color = ft.Colors.AMBER_300 if panel_lyrics_abierto else None
        if panel_lyrics_abierto:
            cargar_lyrics_cancion_actual()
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
        icon_size=24,
        tooltip="Ver lyrics",
        on_click=toggle_panel_lyrics,
    )
    
    panel_cola_abierto = False
    lista_cola_ui = ft.ListView(expand=True, spacing=2)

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
                            color=ft.Colors.AMBER_300 if es_actual else ft.Colors.GREY_500,
                        ),
                        title=ft.Text(
                            f"{i + 1}. {titulo}",
                            size=12,
                            weight=ft.FontWeight.BOLD if es_actual else None,
                            color=ft.Colors.AMBER_300 if es_actual else ft.Colors.GREY_200,
                            max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS,
                        ),
                        on_click=lambda _, u=v_url, t=titulo, iv=i: page.run_task(
                            reproducir_video_youtube, u, t, iv
                        ),
                    )
                )
        elif not modo_video_yt and canciones_locales:
            for i, archivo in enumerate(canciones_locales):
                es_actual = (i == indice_actual)
                titulo = os.path.splitext(archivo)[0]
                lista_cola_ui.controls.append(
                    ft.ListTile(
                        dense=True,
                        content_padding=ft.Padding.symmetric(horizontal=6, vertical=0),
                        leading=ft.Icon(
                            ft.Icons.GRAPHIC_EQ if es_actual else ft.Icons.MUSIC_NOTE,
                            size=16,
                            color=ft.Colors.AMBER_300 if es_actual else ft.Colors.GREY_500,
                        ),
                        title=ft.Text(
                            f"{i + 1}. {titulo}",
                            size=12,
                            weight=ft.FontWeight.BOLD if es_actual else None,
                            color=ft.Colors.AMBER_300 if es_actual else ft.Colors.GREY_200,
                            max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS,
                        ),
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
        btn_ver_cola.icon_color = ft.Colors.AMBER_300 if panel_cola_abierto else None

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
        content=ft.Icon(ft.Icons.ALBUM_ROUNDED, size=64, color=ft.Colors.AMBER_300),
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
        color=ft.Colors.AMBER_300,
    )

    def _aplicar_pitch_al_motor():
        factor = round(1.0 + (pitch_porcentaje / 100.0), 3)
        try:
            if video_player:
                video_player.playback_rate = factor
                if hasattr(video_player, "pitch"):
                    video_player.pitch = factor
                video_player.update()
            else:
                audio_player.playback_rate = factor
                if hasattr(audio_player, "pitch"):
                    audio_player.pitch = factor
                audio_player.update()
        except Exception:
            pass



    def on_pitch_change(e):
        nonlocal pitch_porcentaje
        val = round(float(e.control.value), 1)
        # Efecto "imán" en el centro (0%) como en las mesas de mezclas reales
        if abs(val) <= 0.4:
            val = 0.0
            e.control.value = 0.0
        pitch_porcentaje = val
        signo = "+" if val > 0 else ""
        lbl_pitch_valor.value = f"PITCH: {signo}{val:.1f}%"
        lbl_pitch_valor.color = ft.Colors.AMBER_300 if val == 0.0 else ft.Colors.CYAN_300
        _aplicar_pitch_al_motor()
        page.update()

    def reset_pitch(e=None):
        nonlocal pitch_porcentaje
        pitch_porcentaje = 0.0
        slider_pitch.value = 0.0
        lbl_pitch_valor.value = "PITCH: 0.0%"
        lbl_pitch_valor.color = ft.Colors.AMBER_300
        _aplicar_pitch_al_motor()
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


    fila_titulo_reproductor = ft.Row([
        ft.Container(
            content=ft.Row([
                ft.Icon(ft.Icons.ALBUM_ROUNDED, size=16, color=ft.Colors.AMBER_300),
                ft.Container(content=lbl_cancion_actual, expand=True),
            ], spacing=6),
            expand=True,
            ink=True,
            on_click=toggle_panel_caratula,
            tooltip="Toca para ver carátula y velocidad",
        ),
        lbl_tiempo,
    ])


    fila_controles_centrales = ft.Row(
        [
            ft.IconButton(icon=ft.Icons.SKIP_PREVIOUS_ROUNDED, icon_size=32, on_click=lambda e: page.run_task(anterior_cancion, e)),
            btn_play_pause,
            ft.IconButton(icon=ft.Icons.SKIP_NEXT_ROUNDED, icon_size=32, on_click=lambda e: page.run_task(siguiente_cancion, e)),
            btn_ver_cola,
        ],
        alignment=ft.MainAxisAlignment.CENTER,
        spacing=8,
    )

    fila_controles_derechos = ft.Row(
        [btn_repetir, btn_ver_lyrics],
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
        padding=ft.Padding.only(left=14, right=14, top=8, bottom=10),
        bgcolor=ft.Colors.GREY_900,
        border=ft.Border.only(top=ft.BorderSide(1, ft.Colors.GREY_800)),
        content=ft.Column([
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
        ], spacing=0),
    )




    async def inicializar_app():
        limpiar_temporales_stream()
        _cargar_historial_disco()        
        _cargar_bpm_disco()
        actualizar_lista_historial_ui() 
        generar_sugerencias_historial()
        for p in (
            fph.Permission.AUDIO,
            fph.Permission.MANAGE_EXTERNAL_STORAGE,
            fph.Permission.STORAGE,
            fph.Permission.IGNORE_BATTERY_OPTIMIZATIONS,
        ):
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
        nonlocal modo_aleatorio, modo_repetir
        rep_guardado = await prefs.get("modo_repetir")
        if rep_guardado in ("all", "one", "none") and rep_guardado != modo_repetir:
            while modo_repetir != rep_guardado:
                toggle_repetir()

        
        carpeta_guardada = await prefs.get("ultima_carpeta")
        carpeta_music = os.path.join(raiz_storage, "Music")

        if carpeta_guardada and os.path.isdir(carpeta_guardada):
            establecer_carpeta(carpeta_guardada)
        elif os.path.isdir(carpeta_music) and os.listdir(carpeta_music):
            establecer_carpeta(carpeta_music)
        else:
            escanear_canciones()
            
        # page.run_task(cargar_radios)
        # if await prefs.get("spotify_sp_dc"):
            # page.run_task(cargar_playlists_spotify)
        page.run_task(cargar_radios)
        if await _leer_sp_dc_guardado():
            lbl_estado_spotify.value = "Reconectando con Spotify..."
            page.update()
            page.run_task(cargar_playlists_spotify)


        ultima_cancion = await prefs.get("ultima_cancion")
        ultima_pos = await prefs.get("ultima_posicion_ms")
        if ultima_cancion and ultima_cancion in canciones_locales and not page.web:
            idx_restaurar = canciones_locales.index(ultima_cancion)
            pos_ms = int(ultima_pos or 0)
            await reproducir_indice(idx_restaurar)
            await asyncio.sleep(0.3)
            if pos_ms > 0:
                destino = ft.Duration(milliseconds=pos_ms)
                if video_player:
                    await video_player.seek(destino)
                else:
                    await audio_player.seek(destino)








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
    ft.run(main, assets_dir=raiz_assets)
finally:
    carpeta_cache_final = os.path.join(raiz_assets, ".stream_cache")
    if os.path.isdir(carpeta_cache_final):
        for f in os.listdir(carpeta_cache_final):
            try:
                os.remove(os.path.join(carpeta_cache_final, f))
            except Exception:
                pass




