# Cambios

## 2.1.0 — 2026-12-15: Norbanner

Norbanner reemplaza a Rainmeter y Windhawk: es la barra, el marco y el escritorio. Rainmeter y Windhawk se desinstalaron, y sus respaldos están en `E:\Respaldos\Rainmeter-2026-12-15` y `E:\Respaldos\Windhawk-2026-12-15`.

### Nuevo
- Herramienta `norbanner`: ajustes generales, iguales en todos los escritorios. Cubre:
  - el lado de la barra, si va centrada y qué se ve en ella (`mostrar`);
  - el marco de la pantalla;
  - los iconos y los widgets del escritorio;
  - la ciudad del clima.
- Herramienta `escritorio`: pone uno de los escritorios guardados en Norbanner (Música, Juego, OBS, Limpio).
- Ambas se anotan en el historial, se pueden deshacer y `reaplicar_todo` las repite.
- Con Norbanner instalado, el diseñador manda a estas herramientas las peticiones sobre la barra, el marco de la pantalla, los iconos y widgets, el clima o un escritorio por su nombre.
- El centinela quita solo el widget `claude` de Norbanner, que hace leer `~/.claude`, si aparece en algún escritorio o tema. Esto incluye el tema "Cyber" que viene de fábrica.
- Ajustes fijos: lo último que pone la herramienta `norbanner` se guarda en `norbanner_fijos.json` (junto a `diseno.json`) y vale en todos los escritorios. Si algo lo cambia (el menú de Norbanner, un preset), el centinela lo vuelve a poner. Los widgets no son fijos: cada escritorio trae los suyos. Deshacer también suelta lo fijado.
- `norbanner` también cubre:
  - `fondo:false`: solo los óvalos. Pone transparencia base 0 y `performance` "max", porque el vidrio pintaba la franja opaca.
  - `menu`: el lado del que sale el menú de apps.
  - `usuario_abre=menu`: el logo lleva tu foto redonda y abre el menú de apps.
  - `tema`: oscuro, claro o sistema.
- `ajustes`: cualquier otro ajuste de `shell.json` por su ruta, con el mismo tipo de valor. Los enums se validan con las opciones de la fuente v0.1.88, porque un valor desconocido hace que Norbanner ignore toda la config. No se tocan rutas de archivos, la versión, `autoUpdate` ni el logo. Los ajustes cambiados también quedan fijos.
- Norbanner parchado: v0.1.88 compilado desde `E:\IA\Norbanner-src`. Con el marco transparente no dibuja la línea ni la sombra del borde. El original está en `E:\Respaldos\Norbanner-original-0.1.88`. El centinela (`norbanner_parche`) vuelve a poner el parchado si se reinstala la misma versión, y avisa si Norbanner se actualizó.
- El router manda "norbanner", "barra", "menú de apps" y "botón de usuario" a diseño.
- Fondo de pantalla de video:
  - Herramienta `fondo_video` (`herramientas/fondo.py`): pone el video con Lively Wallpaper. Norbanner deja ver el fondo real (`desktop.wallpaper=false`, fijo) y toma los colores de la pantalla.
  - Lively se agregó a `instalar_programa`, desde su GitHub oficial, por usuario y sin admin.
  - Atajo sin IA: "pon el wallpaper que está en videos X" busca el video en Videos, Imágenes, Descargas y Escritorio, y arma el plan.
  - Lively de la Microsoft Store: Luna lo reconoce (`Get-AppxPackage`). Como no trae `Livelycu.exe`, lo baja aparte del GitHub oficial a `E:\IA\Lively-cli`.
  - El centinela detecta cuando Lively reproduce un video y Norbanner dibuja su fondo encima (`fondo_tapado`), y lo arregla solo.
  - Pruebas en `tests/test_fondo.py`.
- Novedades de Norbanner: "ve qué tiene de nuevo" responde sin IA. Muestra las notas oficiales en español de cada versión más nueva que la instalada. Además revisa el código fuente: si el parche de la línea se puede volver a poner y qué ajustes nuevos trae. `dashboard.performanceStyle` (0.1.90) queda validado. `dashboard.mascot` (imagen o URL) no se toca sin el usuario. Pruebas en `tests/test_novedades.py`.
- `actualizar_norbanner` ("actualiza norbanner", atajo sin IA): actualiza Norbanner sin perder el parche.
  - Baja el código de la versión nueva junto al viejo, en `E:\IA\Norbanner-src\Norbanner-<versión>`.
  - Le pone el parche. Si el código nuevo cambió donde va el parche, se detiene sin tocar nada.
  - Compila la barra y respalda lo instalado en `E:\Respaldos\Norbanner-<vieja>-antes-de-<nueva>`.
  - Instala la versión oficial (trae los Ajustes nuevos) y encima pone la barra parchada. Al final lo verifica.
  - El parche vigente se guarda en `norbanner_parche.json`, para que el centinela sepa cuál es el bueno.
  - Se puede deshacer. Pruebas en `tests/test_norbanner_update.py`.
- Pantalla completa (`hueco_pantalla`): las ventanas maximizadas dejaban 50 px libres a la izquierda.
  - Causa: la barra de Windows estaba a la izquierda (del diseño viejo de MiSistema) y Windows 11 no lo soporta. El Explorador quitaba "ocultar automáticamente" y le apartaba 48 px. Además, Norbanner tenía guardado ese hueco como "área original".
  - Arreglo: Luna corrige el área original, pone la barra de Windows abajo y oculta (sigue invisible con Norbanner), reinicia el Explorador y vuelve a poner el video.
  - El centinela lo revisa solo.
- Fondo de video perdido (`fondo_perdido`): Luna recuerda el video que puso (`fondo_video.json`) y lo vuelve a poner si Lively deja de reproducirlo.
- Lively de la Store: las órdenes van a su propio `Lively.exe`, porque `Livelycu.exe` v2.2.1 truena con él.
- **Luna System**: el panel de Ajustes de Norbanner, parchado y compilado por Luna (`norbanner_update.PARCHES_PANEL`, fuentes en `luna/norbanner_panel/`).
  - Sin el logo de Norbanner y con el nombre "Luna System". "Acerca de" conserva "Basado en Norbanner (licencia MIT)".
  - Su aviso "Actualizar" se quitó, porque borraría los parches: las actualizaciones las hace Luna.
  - Página **Luna**: escribes lo que quieres, Luna arma el plan (validado y revisado por el verificador) y tú eliges Aplicar o Cancelar. Comando `luna panel-luna plan|aplicar|estado|auto on|off`; la respuesta va en la última línea, que empieza con `@@LUNA@@`.
  - "instala luna system" vuelve a compilar la versión instalada con los parches (`actualizar_norbanner` con `version: "actual"`).
- **Rendimiento automático** (`panel_luna.tick`, en cada vuelta de la vigía), con los sensores de Luna:
  - Juego o stream → Rendimiento máximo. Carga alta sostenida → Rendimiento máximo. Calor → Equilibrado. Si no, tu perfil base.
  - Un cambio se aplica solo si se sostiene 30 s, se anota en la bitácora y Norbanner lo relee sin reiniciarse (`Norbanner.ConfigChanged`). El plan de energía va con el perfil.
  - Lo que eliges a mano en la página Rendimiento pasa a ser tu perfil base. Con el automático apagado, el perfil y el plan de energía se sincronizan en los dos sentidos.
- Parche del vidrio: con el marco transparente tampoco se pinta el vidrio. Así el perfil de rendimiento queda libre sin que vuelva la franja de la barra (`norbanner.vidrio_parchado`).
- Lo que el usuario le pide a Claude se le enseña a Luna en `luna/conocimiento/pedidos_escritorio.json`, con sus palabras. El diseñador le muestra al 9B el pedido real más parecido como ejemplo. Pruebas en `tests/test_pedidos.py`.

### Arreglado
- El verificador ya no rechaza `deshacer`. Antes solo veía "índice 49", adivinaba que no regresaba el estado anterior y lo rechazaba 3 veces. Ahora la nota del código le dice qué acción se deshace, que se guardó una copia completa y qué cambia en Norbanner, por ejemplo `tema: "claro" -> "oscuro"`.
- "Quiero que se oculte la barra de tareas": antes fallaba con el 9B, ahora lo resuelve el código (`norbanner_atajo`, sin IA). Pasa por tu s/N y se puede deshacer. Nuevo argumento `ocultar` en `norbanner`.
- El código quita de los planes de Norbanner lo que ya está así (el 9B lo copiaba y el verificador lo rechazaba). Además, el verificador ahora juzga el plan ya arreglado (`para_verificar`) y ve el cambio calculado (`_resultado_norbanner`).
- Las peticiones de deshacer ya no llevan la lista de ajustes de Norbanner, que no cabía en los 4096 tokens. La lista ahora va compacta.
- Pruebas en `tests/test_norbanner.py`.

## 2.0.0 — 2026-12-14: Luna (reemplaza a MiSistema)

Luna es un proyecto nuevo en `E:\IA\Luna` (paquete `luna`), recortado a tres dominios: diagnosticar, optimizar y diseñar.

- Se trajeron los módulos probados de MiSistema, con sus arreglos de seguridad.
- Se reescribió el núcleo: router, agentes, cadena, consola y comandos.
- El código anterior está completo en `E:\Respaldos\MiSistema-viejo-2026-12-14` (`codigo\` y `codigo.zip`). Los datos de entrenamiento, sin los pesos, están en `entrenamiento-sin-pesos\`.

### Nuevo

- **Router en código** (`dominios.py`) en lugar del orquestador LLM. Un agente por dominio, cada uno con su tool set, y el verificador en todos.
- **"No sé":** lo que no es de los tres dominios no llega al modelo.
- **Respaldo en CPU:** el último intento usa `gemma4:12b-luna-cpu` en el procesador. Los modelos de cada dominio se eligen en `config.json`.
- **OBS:**
  - Catálogo cerrado de perfiles probados, con stream y grabación por separado.
  - No toca nada mientras transmite o graba.
  - Guarda el valor anterior en la bitácora.
  - Nuevos comandos: `luna obs medir` (fotogramas perdidos y GPU/CPU antes y después) y `luna obs revertir`.
- **Vigía reforzada:**
  - Registra los procesos pesados por muestra y eventos: programas abiertos, modo juego/stream y cierres inesperados (Kernel-Power 41).
  - Rotación configurable de `vigia.log` (por tamaño y número de copias) y de `sensores.db` (por días).
  - "¿Por qué va lenta?" responde con las últimas 24 h.
- **Diagnóstico:** ahora incluye los minidumps (`C:\Windows\Minidump`).
- **Memoria compartida:** `luna memoria importar` saca hechos cortos de los historiales locales de Codex, Claude Code y Grok Build.
  - Lectura de solo lectura, con el filtro de credenciales y correos aplicado dos veces.
  - El verificador revisa cada hecho.
  - Nada se sube.
- **Proveedores externos por dominio:** `luna equipo usar <dominio> <proveedor>` y `luna equipo probar <proveedor>`.
  - No reciben la memoria.
  - Pasan por las mismas validaciones y la misma confirmación.
  - Si fallan, se usa el modelo local.
- **Investigación filtrada en código:** solo drivers, hardware y configuración.
- **Pruebas:** 30 pruebas nuevas de reglas de seguridad (`tests/test_reglas.py`). Total: 272.

### Comandos que desaparecieron

| Comando de MiSistema | Motivo / alternativa |
|---|---|
| `ia voz ...`, palabra de activación "Luna", `ia habla` | Voz eliminada (`voz.py`, `voz_multimedia.py`) |
| Bot de Discord, `Luna-Discord.ps1` | Eliminado (`discord_luna.py`, `discord_voz.py`, `discord_registro.py`) |
| `ia clip ...`, `ia video ...`, HyperFrames | Multimedia eliminada (`clips.py`, `video_luna.py`, `hyperframes_luna.py`) |
| `ia entrenamiento ...` (LoRA, Alpaca, LlamaFactory) | Entrenamiento eliminado; los modelos se quedan |
| `ia indice ...` | Índice local eliminado (`indice_local.py`) |
| `ia rss ...` y el RSS del informe | Eliminado (`rss_luna.py`) |
| `ia proyecto ...`, `ia trabajo`, `ia finanzas` | Eliminado (`proyectos.py`, `analisis_local.py`) |
| `ia razona ...` | Sin agente generalista: Luna solo hace sus tres dominios |
| Preguntas generales o de tareas escolares (agente `tutor`) | Eliminado: ahora es "no sé" |
| Scripts libres de PowerShell (agente `programador`) | Eliminado: solo hay herramientas del catálogo |
| Agente `ejecutor` | Los respaldos son el comando fijo `luna respaldo` |
| Frases libres del asistente ("recuérdame...") convertidas por IA | Comandos fijos: `luna recordatorio`, `luna pendiente`, `luna habito`… |
| `ia equipo usar tutor\|programador ...`, `ia equipo evaluar` | Ahora es `luna equipo usar <diagnostico\|optimizacion\|diseno> <proveedor>` |
| `ia investiga guardar\|retomar\|listar\|exportar` | Solo queda `luna investiga <pregunta>` (temas técnicos) |
| `ia panel metricas` | Usa `luna sensores` |
| Comando `ia` | Ahora es `luna`; el lanzador `ia.cmd` apunta al mismo programa |

### Se conserva igual

Perfiles, catálogo de ajustes para jugar, perfiles de Fortnite, Roblox y Minecraft, medición de FPS, modo juego automático, panel y barra (Rainmeter, TranslucentTB, Windhawk), replicar diseño, centinela, informe, SMART, salud, limpieza, inicio, procesos, periféricos, hábitos, pendientes, recordatorios y respaldos ZIP.

Las carpetas de datos no cambian: `E:\IA\Sensores`, `E:\IA\Memoria`, `E:\IA\Asistente` y `E:\Datos\MiSistema\config\windows`. Tampoco cambian los nombres `MiSistema` de skins, tareas y perfiles de OBS, para que nada quede huérfano.
