# 🎵 AR Player

> Reproductor ligero todo en uno para Android con reproducción en segundo plano, integración con Spotify, radio en directo y descarga de música y listas de reproducción, **SIN PUBLICIDAD** :-).

---

## 📲 Descargar para Android
Obtén siempre la última compilación automática desde aquí:

[![Descargar APK](https://shields.io)](https://github.com)

### Cómo instalarla
1. Pulsa el botón verde **Descargar APK** y descarga el archivo `.apk` desde la sección **Assets**.
2. Abre el archivo descargado desde tus notificaciones o desde tu gestor de archivos.
3. Si Android muestra un aviso de seguridad, pulsa **Configuración** y activa **Permitir desde esta fuente**.
4. Toca **Instalar** y listo.

---

## ✨ Características principales

* 🎧 **Audio en segundo plano y pantalla bloqueada:** Sigue escuchando con la pantalla apagada o usando otras apps, con controles multimedia en la barra de notificaciones.
* 🟢 **Integración con Spotify:** Conecta tu cuenta (incluso gratuita) para reproducir tus playlists directamente, descargar listas individuales o bajar **todas tus listas de reproducción** de una vez.
* 🔥 **Pestaña "Para ti" (Sugerencias):** Genera mixes personalizados con canciones sueltas basados en tu historial de escucha, además de acceso directo al **Top 50: Lo más escuchado**.
* 📻 **Radio en directo + Identificador (estilo Shazam):** Escucha cientos de emisoras de radio online e identifica en segundos la canción que está sonando para buscarla o descargarla.
* 📜 **Letras sincronizadas (Lyrics) y carátulas:** Descarga e incrusta automáticamente las portadas de tus canciones y sigue la letra sincronizada en tiempo real.
* 🕒 **Historial y cola de reproducción:** Accede rápidamente a todo lo que has escuchado recientemente y gestiona la lista en curso.
* 📥 **Descargas multihilo:** Descarga canciones sueltas o playlists completas en formato `.m4a` de alta calidad.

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
