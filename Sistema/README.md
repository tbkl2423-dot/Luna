# Luna

Luna hace tres cosas en una PC con Windows 11:

| Dominio | Qué hace | Ejemplos |
|---|---|---|
| **DIAGNOSTICAR** | Sensores en vivo, por qué va lenta, uso de RAM/GPU, Visor de eventos, minidumps, SMART, drivers y riesgo de actualizar | `luna diagnostica mi pc`, `luna sensores`, `luna revisa mis drivers`, `luna por qué va lenta` |
| **OPTIMIZAR** | Catálogo cerrado de ajustes de Windows, servicios e inicio, prioridades, perfiles, juegos (FPS, perfiles por juego, DLSS/FSR, nitidez, baja latencia, modo juego automático) y OBS | `luna optimizar`, `luna perfil jugar`, `luna calibra fortnite para competitivo`, `luna configura obs` |
| **DISEÑAR** | Escritorio, barra de tareas, panel de tarjetas, temas, widgets, replicar un diseño | `luna pon la barra de tareas transparente`, `luna replicar-diseno <imagen>` |

La explicación completa está en [COMO-FUNCIONA-LUNA.txt](../COMO-FUNCIONA-LUNA.txt). La lista completa de comandos sale con `luna ayuda` y está en [MANUAL.md](MANUAL.md).

## Las cinco reglas

1. **Todo se revisa antes de correr.** Los mandos solo aceptan valores del catálogo. Lo que escribe el modelo (`taller.py`) se analiza sin ejecutarlo contra una lista de lo permitido.
2. **Medir, no opinar.** Cada cambio tiene un antes y un después medidos: sensores de la Vigía, FPS, fotogramas perdidos de OBS. Si empeora, se dice y se revierte.
3. **Siempre reversible.** Antes de cada cambio hay un respaldo, y el valor anterior queda en la bitácora (`luna bitacora`). Ejemplos: `luna obs revertir`, `luna perfil normal` y la herramienta `deshacer`.
4. **Verificador estricto.** Primero el código valida el plan: catálogo, esquema JSON/INI y rangos. Después lo revisa el verificador. Al final confirmas tú con s/N, acción por acción. Si algo falla, no se aplica nada.
5. **Decir "no sé".** Cuando los datos no alcanzan, Luna lo dice y no inventa.

## Cómo funciona

```
petición → cerebro.py (Ollama decide) → controlar (mando.py) | leer_registros | crear_herramienta (taller.py) | pedir_sistema
         → revisión en código → tú: s/N si cambia algo → aplicar → comprobar (verdad.py) → respuesta
```

Con `cerebro.activo=false` en `config.json` vuelve la cadena anterior (router `dominios.py` → agente del dominio → verificador).

- **Ollama recortado y al pedir:** `motor.py` aparta los motores que la tarjeta no usa; `ollama_vida.py` lo enciende al hablarle y lo apaga tras 10 minutos.
- **Música:** `sona_video.py` acompaña a Luna Musica (perfil y portadas), `musica_web.py` lee las listas de otras cuentas, `perfil_musica.py` decide cuánto gasta y `sona_salud.py` corrige fallos. Moon y Luna Musica hablan directo.
- **Modelos locales (Ollama), configurables en `config.json → agentes`:**
  - Principal: `qwen3.5:9b` en la GPU.
  - Respaldo fuerte: `gemma4:12b-luna-cpu` en el procesador, para el último intento. No compite por los 8 GB de VRAM.
  - Visión: `gemma4:e4b`, solo para replicar diseños.
  - Nunca hay dos modelos en la VRAM a la vez.
- **Proveedores externos opcionales:** Codex, Claude Code y Grok Build (`luna equipo usar <dominio> <proveedor>`).
  - Si fallan, Luna sigue con el modelo local.
  - Nunca reciben la memoria.
  - Lo que propongan pasa por el mismo catálogo, el mismo verificador y la misma confirmación s/N.
- **Vigía 24/7:** solo código, prioridad mínima.
  - Activa el modo juego o stream automático.
  - Guarda muestras de sensores, los procesos más pesados y eventos: programas abiertos, modo juego, cierres inesperados.
  - Esas muestras son la línea base para medir antes y después.
  - Rotación: `rastreo.dias_historial` para la base de datos y `rastreo.log_max_kb`/`log_copias` para el log.
- **Memoria compartida:** Mem0 + Qdrant en `Datos\Memoria`, todo local.
  - `luna memoria importar` lee en modo solo lectura los historiales locales de Codex, Claude Code y Grok Build.
  - Quita credenciales, correos y contenido interno.
  - Extrae hechos cortos y el verificador revisa cada uno antes de guardarlo.

## Instalación y desarrollo

Para instalar Luna en otra PC, usa el [comando del README principal](../README.md#instalar-luna).

Para preparar el entorno de desarrollo, abre PowerShell en esta carpeta:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest tests -q        # más de 1000 pruebas, sin Ollama
```

- El lanzador `%USERPROFILE%\.local\bin\luna.cmd` ejecuta `.venv\Scripts\python.exe -m luna`.
- `luna lee` y `luna investiga` usan un entorno aparte, `.venv-extras`, con Docling y Crawl4AI.
- `luna automaticos instalar` registra las tareas: Vigía, Informe, Optimizar, SMART y Sensores CPU.

## Extender Luna sin tocar código (catálogos)

Todo lo que Luna puede hacer está en datos. Para agregar algo, se agrega una entrada con el mismo formato que las existentes. Las pruebas validan esquema y rangos.

| Catálogo | Dónde | Qué contiene |
|---|---|---|
| Herramientas por dominio | `luna/herramientas/__init__.py → DOMINIO` | Optimización: telemetria, servicios, ajustes_juego, quitar_inicio, quitar_apps, plan_energia, modo_juego, deshacer. Diseño: editar_panel, bordes, barra, diseno, tema, reparar, instalar_programa, instalar_skin, deshacer, reaplicar_todo |
| Ajustes de Windows para jugar | `config.json → windows.ajustes_juego.catalogo` | modo_juego_windows, sin_grabacion_xbox, gpu_hags, prioridad_juegos, raton_sin_aceleracion, sin_apps_segundo_plano, sin_sugerencias, inicio_sin_recomendaciones, edge_sin_segundo_plano, sin_widgets, busqueda_sin_bing, efectos_ligeros (solo PCs modestas), menus_rapidos, inicio_sin_retraso, sin_limite_energia, telemetria, servicios_innecesarios, agrupar_svchost. Excluidos a propósito: Defender, mitigaciones Spectre/Meltdown, UAC, Windows Update, VBS/HVCI y firewall |
| Perfiles de Windows | `config.json → perfiles` | jugar, normal, optimizacion_unica, escritorio_limpio |
| Perfiles de OBS | `luna/obs.py → CATALOGO`, o `config.json → obs.catalogo` para reemplazarlo | Stream: 1080p60 a 9000/8000/6000, 936p60 a 6000, 720p60 a 4500, 720p30 a 3000/2000. Grabación: AV1 CQ18, AV1 CQ20, H.264 CQ20, H.264 CQ23 ligero. Se elige el mejor que cabe en la subida y el disco medidos |
| Widgets y tarjetas del panel | `luna/herramientas/diseno.py → TIPOS, TARJETAS, DATOS, FORMAS` | Tipos: reloj, cpu, ram, disco, clima, texto, pendientes, habitos, dock, panel. Tarjetas hechas: hora, ajustes, sistema. Formas: numero, barra… |
| Perfiles por juego | `luna/optimizar_juego.py`, `optimizar_roblox.py`, `optimizar_minecraft.py` | Valores probados por juego (Fortnite, Roblox, Minecraft Java) |
| Acciones de un clic | `config.json → acciones` | respaldo, perfil_juego |
| Palabras del router | `luna/dominios.py → PALABRAS` | Una expresión regular por palabra que manda a cada dominio |
| Temas de investigación | `luna/dominios.py → TEMA_TECNICO` | Solo drivers, hardware y configuración |

## Carpetas de datos

| Carpeta | Contenido |
|---|---|
| `Datos\Sensores` | `sensores.db` (muestras, procesos pesados, eventos), `vigia.log` y archivos del panel |
| `Datos\Memoria` | Memoria compartida (`.md`) y `vectores\` (Qdrant y el estado de importación) |
| `config\windows` | Bitácora (`bitacora.jsonl`), historial de lo aplicado y diseño actual |
| `%APPDATA%\obs-studio\misistema-respaldo-*` | Respaldos de los perfiles de OBS antes de cada cambio |

Los nombres `MiSistema` en las skins de Rainmeter (`MiSistema\<id>`), en la carpeta de tareas `\MiSistema\` y en los perfiles de OBS (`MiSistema_Stream`/`MiSistema_Grabar`) se conservaron a propósito. Así lo ya instalado no queda huérfano.

Más detalle: [MANUAL.md](MANUAL.md) (uso), [ESPECIFICACION.md](ESPECIFICACION.md) (diseño y reglas) y [CHANGELOG.md](CHANGELOG.md) (qué cambió respecto a MiSistema).
