# 🎵 AR Player

> Reproductor ligero todo en uno para Android con reproducción en segundo plano, integración con Spotify, radio en directo con buffer anti-cortes, descarga de música y listas de reproducción, **SIN PUBLICIDAD** :-).

---

## 📲 Descargar para Android
Obtén siempre la última compilación automática desde aquí:

[![Descargar APK](https://shields.io)](https://github.com/aRedondoH/mi-reproductor-yt/releases/download/v1.0.0/ar-playerVersionEstableV4.apk)

### Cómo instalarla
1. Pulsa el botón verde **Descargar APK** y descarga el archivo `.apk` desde la sección **Assets**.
2. Abre el archivo descargado desde tus notificaciones o desde tu gestor de archivos.
3. Si Android muestra un aviso de seguridad, pulsa **Configuración** y activa **Permitir desde esta fuente**.
4. Toca **Instalar** y listo.

---

## ✨ Características principales

* 🔥 **Pestaña "Para ti" inteligente:**
  * **Crea tu sesión a medida (Prompt libre):** Escribe cualquier estado de ánimo o estilo (ej. *"Techno oscuro para conducir de noche"*) o elige un chip rápido para generar al instante una sesión de 25 temas lista para reproducir o descargar.
  * **Daily Mixes y Radar:** Mixes automáticos basados en tus artistas escuchados, **Radar de Novedades**, **Sesiones largas / DJ Sets recientes**, **Top 50: España**, **En bucle** y **Qué escucha tu artista o famoso**.
* 📂 **Mi Música (Biblioteca local):** Explora carpetas y subcarpetas, filtra canciones al instante, descarga carátulas y letras en lote y retoma automáticamente la última canción y posición donde la dejaste.
* 🔎 **Buscador dual (YouTube + Spotify):** Alterna con un toque entre buscar vídeos/playlists en YouTube o canciones/listas en Spotify para reproducir en streaming o descargar.
* 📻 **Radio en directo + Shazam:**
  * **Buffer circular anti-cortes:** Mantiene un colchón de audio en memoria y reconecta automáticamente si pierdes cobertura en el metro o túneles.
  * **Identificador de canciones:** Reconoce en segundos lo que suena en la radio para buscarlo o descargarlo en `.m4a`.
  * **Emisoras favoritas** y filtro por países y géneros musicales.
* 🎚️ **Herramientas DJ**
  * **Transición automática (Crossfade):** Fundido suave configurable entre 2 y 20 segundos al cambiar de canción.
* 🚗 **Modo Coche:** Interfaz simplificada con carátula grande y botones de gran tamaño para controlar la música de forma segura mientras conduces.
* 📜 **Letras sincronizadas (Karaoke):** Sigue la letra centrada automáticamente en la frase que está sonando tanto en canciones locales como en streaming.
* 🎧 **Segundo plano, notificaciones y Bluetooth:** Controles multimedia persistentes en la barra de notificaciones, reproducción con pantalla bloqueada y pausa automática al desconectar o guardar los auriculares Bluetooth.
* 📥 **Descargas multihilo:** Descarga canciones sueltas, mixes generados o todas tus playlists de Spotify organizadas por carpetas en formato `.m4a`.

---

## 🔑 Cómo conectar tu cuenta de Spotify (Cookie `sp_dc`)

Para acceder a tus listas de reproducción de Spotify, necesitas copiar la cookie de sesión `sp_dc` una sola vez:

1. Abre un navegador web en tu PC o móvil (en modo escritorio) e inicia sesión en **[https://spotify.com](https://spotify.com)**.
2. Abre las herramientas de desarrollador pulsando **`F12`** (o clic derecho → **Inspeccionar**).
3. Ve a la pestaña **Aplicación** (*Application* en Chrome/Edge) o **Almacenamiento** (*Storage* en Firefox).
4. En el menú lateral izquierdo, despliega **Cookies** y selecciona **`https://spotify.com`**.
5. Busca en la tabla la fila llamada **`sp_dc`**, haz doble clic sobre su **Valor** (empieza por `AQ...`) y cópialo completo.
6. Abre **AR Player**, ve a la pestaña **Spotify**, pulsa **Conectar Spotify**, pega el valor y guarda.

---

## 🛠️ Tecnologías utilizadas

* **[Flet](https://flet.dev):** Interfaz de usuario multiplataforma desarrollada en Python.
* **yt-dlp & Mutagen:** Extracción de audio y etiquetado automático de metadatos y carátulas.
* **Flutter & Android SDK:** Empaquetado nativo para Android mediante GitHub Actions.

---

## 📄 Licencia

Este proyecto está bajo la licencia MIT. Consulta el archivo `LICENSE` para más detalles.
