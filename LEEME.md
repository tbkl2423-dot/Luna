# Luna

> ⚠️ **EN DESARROLLO — no es estable ni beta.** Trabajo en curso; si la usas, es solo para **probarla**. Hace cambios
> en Windows (guarda respaldos para deshacer); úsala bajo tu propio riesgo, de preferencia en un equipo de pruebas.

Para llevar Luna a otra computadora, usa el [comando de instalación del README](README.md#instalar-luna). No hace falta cuenta de GitHub.

| Carpeta | Qué hay |
| --- | --- |
| `Sistema` | El código de Luna, sus entornos de Python (`.venv`, `.venv-extras`) y `config.json` |
| `Programas` | Los programas que usa Luna: LunaMusica, FanControl, OpenRGB, LibreHardwareMonitor, Lively-cli; `Instaladores` (driver PawnIO) |
| `Modelos` | Los modelos de IA de Ollama (`OLLAMA_MODELS`) |
| `Datos` | Asistente (hábitos y pendientes), Memoria, Sensores y Windows (diseño, bitácora, estado del panel) |
| `Musica` | El código de Luna Musica, el motor de música (Sona modificado, licencia GPL-3.0) |
| `Moon` | El código de Moon, el escritorio de Luna (Norbanner modificado y reescrito, licencia MIT) |
| `Fuentes` | La copia de Moon que Luna compila en tu PC |
| `Respaldos` | Lo que Luna guarda antes de cambiar algo, para deshacerlo |
| `Instalar` | El instalador, Moon y Luna Musica ya compilados, el fondo de pantalla de Moon y los escritorios de Luna |

## Qué hace el instalador

Todo se ve y se contesta en la pantalla de carga (la luna que se llena cuadrito por cuadrito):

1. Python 3.12 (con winget, o de python.org si no hay winget) y los entornos de Luna.
2. Escanea el equipo y pregunta para qué lo usas (juegos, stream, oficina, creación, programación, general): con
   eso decide qué instalar y cómo optimizar.
3. Ollama y los modelos locales, el motor de música, Moon con sus escritorios y el fondo de pantalla.
4. Los drivers de Windows Update y, con tarjeta NVIDIA, el driver de nvidia.com.
5. Las tareas de Luna (vigía, informe diario, salud de discos, sensores), FanControl con perfiles según tu equipo y
   las luces RGB con OpenRGB (si juegas y hay luces).
6. Optimiza Windows: configuración, programas, procesos y discos, según tu uso.
   Es lo único que configura al instalar. Durante una semana mide cómo usas la PC (FPS, red, latencia, programas, bajones y temperaturas; Ollama decide qué sensores aguanta tu equipo; `luna semana comprobar` dice si todo está registrando) y, con esos registros, la IA te
   propone cómo configurar tus juegos, tu red y tus componentes; solo se aplica lo que dejes marcado.
7. Reinicia y, al volver, revisa que todo funcione y arregla lo que falte. Con el driver definitivo ya puesto, aparta de
   Ollama los motores que tu tarjeta no usa (`luna motor restaurar` los regresa).

Explicación completa: [COMO-FUNCIONA-LUNA.txt](COMO-FUNCIONA-LUNA.txt).

Las rutas de `config.json` se escriben con `{luna}` (esta carpeta), así que funciona desde cualquier letra de disco.
