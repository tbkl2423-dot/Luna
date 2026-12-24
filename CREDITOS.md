# Créditos y cómo funciona Luna

> ⚠️ **Luna está en desarrollo — no es una versión estable ni beta.** Si la usas, es solo para probarla.

Luna es un asistente local: la IA corre en tu PC y tus conversaciones no se suben
(ver [Mejoras](#mejoras-opcionales-y-anónimas)). Para configurar Windows, Luna **no reinventa** lo que ya existe:
usa programas de otras personas, casi todos libres, con mucho agradecimiento. Aquí están todos, con qué hace Luna con
cada uno y para qué.

## El cerebro

| Programa | Qué es | Cómo lo usa Luna |
| --- | --- | --- |
| **[Ollama](https://ollama.com)** (MIT) | Corre modelos de IA en tu equipo | Es el cerebro de Luna. Luna le habla por su API local (`localhost:11434`) para entender lo que le pides, decidir qué cambiar y redactar las respuestas. Los modelos viven en `Modelos\` y corren solo en tu PC. **Su código no está modificado**: Luna aparta los motores que tu tarjeta no usa (`motor.py`), lo enciende solo cuando le hablas (`ollama_vida.py`) y le da funciones para manejar la PC (`cerebro.py`, `mando.py`, `taller.py`). |
| **Qwen 3.5** (Alibaba), **Gemma 4** (Google), **BGE-M3** (BAAI) | Los modelos de IA | Entender y decidir; respaldo y ver imágenes; buscar en la memoria. Cada uno tiene su propia licencia. |
| **[Qwen Code](https://github.com/QwenLM/qwen-code)** y **[Node.js](https://nodejs.org)** | Lector de código | Para que Luna lea cómo está hecho Moon. |
| **[Mem0](https://github.com/mem0ai/mem0)** y **[Qdrant](https://qdrant.tech)** | Memoria | Guardan y buscan hechos cortos, en tu PC. |
| **[Docling](https://github.com/docling-project/docling)**, **[Crawl4AI](https://github.com/unclecode/crawl4ai)** y **[ddgs](https://pypi.org/project/ddgs/)** | Lectura e investigación | Leer documentos, leer páginas y buscar en la web cuando lo pides. |
| **Python 3.12** (PSF) | El lenguaje de Luna | Todo el código de Luna. El instalador lo pone con winget (o de python.org) y crea los entornos `.venv`. |

## Escritorio y panel (Moon)

| Programa | Qué es | Cómo lo usa Luna |
| --- | --- | --- |
| **[Norbanner](https://github.com/NobodyNot543/Norbanner)** (MIT) | Barra y panel para Windows | Es la base de **Moon**, el escritorio y el chat de Luna: una versión modificada y reescrita cuyo código viene completo en `Moon\`, con su licencia MIT. Luna instala Moon desde este repositorio; no descarga ni instala Norbanner. |
| **[Lively Wallpaper](https://github.com/rocksdanister/lively)** (GPL-3.0) | Fondos animados | Opcional. Los fondos animados ya los pone Moon; Luna todavía sabe manejar Lively si lo usas. Usa su línea de comandos (`Lively-cli`). |
| **[Rainmeter](https://github.com/rainmeter/rainmeter)** (GPL-2.0) | Widgets de escritorio | Widgets de sistema en el escritorio cuando el diseño los pide. |
| **[TranslucentTB](https://github.com/TranslucentTB/TranslucentTB)** (GPL-3.0) | Barra de tareas transparente | Para dejar la barra de tareas transparente o difuminada según el diseño. |
| **[Windhawk](https://github.com/ramensoftware/windhawk)** (GPL-3.0) | Mods de Windows | Ajustes finos de la interfaz (solo mods de una lista permitida en `config.json`). |
| **Tauri · React · Node.js/pnpm · Rust/cargo** | Para construir Moon | Luna compila Moon con ellos cuando aplica sus cambios. |
| **Cascadia Code / Google Fonts** | Tipografías | Las letras del panel y del chat. |

## Música (Luna Musica)

| Programa | Qué es | Cómo lo usa Luna |
| --- | --- | --- |
| **[Sona](https://github.com/icbelle/sona)** (GPL-3.0, Sona Contributors) | Reproductor de YouTube Music para Windows | Es la base de **Luna Musica**, el motor de música del escritorio. El código modificado viene completo en `Musica\`, con su licencia y sus avisos. Es un programa aparte de Moon. No es una versión oficial de Sona. |
| **[Flutter](https://flutter.dev)**, **[media_kit](https://github.com/media-kit/media-kit)**, **[mpv](https://mpv.io)**, **[FFmpeg](https://ffmpeg.org)**, **[SQLite](https://sqlite.org)** | Piezas de Sona | La interfaz, el audio y video, y la biblioteca. Detalle en `Musica\NOTICE.md`. |
| **Apple Music** (Apple) | La aplicación oficial | Opcional, la instalas tú. Con tu cuenta de Apple da el sonido; Luna solo le dice qué tocar. No se copia el audio. El catálogo sale de las consultas públicas de iTunes. |
| **[LRCLIB](https://lrclib.net)** | Letras sincronizadas | Se consulta con título y artista. |
| **Microsoft Edge** | Navegador de Windows | Abre la página oficial de tu servicio para leer tus listas. Tú inicias sesión. |

YouTube, Apple Music, Spotify, Deezer y Amazon Music son marcas de sus dueños; Luna no está afiliada a ellos.

## Sensores, ventiladores y luces

| Programa | Qué es | Cómo lo usa Luna |
| --- | --- | --- |
| **[LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor)** (MPL-2.0) | Lee los sensores del equipo | Temperaturas, uso y velocidades. Es lo que alimenta la vigía y la página **Equipo** del panel. |
| **[FanControl](https://github.com/Rem0o/FanControl.Releases)** (gratuito, de Rem0o) | Controla los ventiladores | Luna crea curvas según tu hardware y las cambia solas (silencio al navegar, más aire al jugar). |
| **[OpenRGB](https://openrgb.org)** (GPL-2.0) | Controla las luces RGB | Efecto de luz ambiental que reacciona a la pantalla, si tienes luces compatibles. |
| **[PawnIO](https://pawnio.eu)** (de namazso) | Driver para leer sensores a bajo nivel | Permite a FanControl/LibreHardwareMonitor leer algunos sensores. Luna lo instala con tu permiso. |

## Juegos, video y directos

| Programa | Qué es | Cómo lo usa Luna |
| --- | --- | --- |
| **[PresentMon](https://github.com/GameTechDev/PresentMon)** (MIT) | Mide cuadros por segundo | FPS y bajones mientras juegas. |
| **[OBS Studio](https://obsproject.com)** (GPL-2.0) | Directos y grabaciones | Perfiles según tu PC y cambios en vivo. Solo si creas contenido. |
| **[yt-dlp](https://github.com/yt-dlp/yt-dlp)** (Unlicense) y **[FFmpeg](https://ffmpeg.org)** | Video y audio | Comprobar si tu directo se ve y se escucha. |

## Drivers

| Fuente | Cómo la usa Luna |
| --- | --- |
| **Windows Update** | Los drivers generales del equipo. |
| **[NVIDIA](https://www.nvidia.com)** | Si tienes tarjeta NVIDIA, consulta la versión más reciente en la API oficial de nvidia.com, descarga el instalador y **comprueba su firma digital** antes de abrirlo. |
| **Intel DSA** | El asistente de drivers de Intel, cuando aplica. |
| **winget** | El gestor de paquetes de Windows, para instalar varios de estos programas (y Python). En Windows LTSC/IoT, que no trae winget, Luna baja los instaladores directo de su sitio oficial. |

## Agentes de IA (opcional)

Si los tienes instalados, Luna puede conversar con ellos desde su chat y leer sus registros LOCALES:
**Claude Code** (Anthropic), **Codex** (OpenAI), **Gemini** (Google), **Grok** (xAI) y **OpenCode**. Nada de esos
historiales se sube; se leen solo para la memoria compartida, con un filtro de credenciales.

## Mejoras (opcionales y anónimas)

Luna puede enviar reportes **anónimos** (errores y un resumen técnico de lo que configuró) para mejorar. Es
**opcional**: el instalador pregunta y nada se envía si no aceptas. **Nunca** se envían tus chats, nombres, correos ni
rutas personales, y lo apagas cuando quieras con `luna mejoras desactivar`.

---

Si eres autor de alguno de estos programas y quieres un cambio en cómo se te menciona o en cómo Luna lo usa, abre un
*issue* en el repositorio. Gracias por hacer posible a Luna.
