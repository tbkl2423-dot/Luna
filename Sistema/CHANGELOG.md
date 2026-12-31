# Cambios

## 1.6 — 2026-12-31: Moon ya no se reinicia al cambiar de escritorio

- El efecto de los iconos al pasar el ratón y su acomodo son de cada escritorio. Si quedaban fijos, el centinela los regresaba al entrar a Limpio o a Juego y reiniciaba Moon.
- Cuando el centinela regresa un ajuste, el registro dice cuál fue.

## 1.5 — 2026-12-31: Moon diseña todo el escritorio según tu fondo

- **Diseño según el fondo**: con un fondo nuevo, Ollama lo mira y Moon diseña widgets, reloj, letras, símbolos, barra de tareas y luces LED, sin tapar el dibujo. Lo que estorba se guarda en una orilla y sale al acercar el ratón.
- **Cuatro propuestas por fondo**, y puedes pedir otras. También varios estilos para cada pieza, que se combinan en Construir.
- **Tus gustos mandan**: lo que acomodas a mano o le dices en el chat se respeta en los diseños siguientes.
- **Widgets sin límite de tamaño.**
- **Luces LED diseñadas por partes** (placa, gráfica, teclado y lo que detecte), con varios juegos de luces para combinar. Al jugar o trabajar usan los efectos propios de cada aparato, para no gastar PC; con videos o música pueden cambiar.
- **Menos carga** con un programa al frente: el video del fondo se detiene y los números se actualizan cada 5 segundos.
- **Luna contesta antes**: Ollama ya no recarga el modelo en cada tarea y se va despertando mientras escribes en el chat.
- Decir «no» a una propuesta la cancela; antes la volvía a proponer.
- El centinela ya no reinicia Moon una y otra vez por el grosor del marco.

## 1.4 — 2026-12-29: Ollama decide las configuraciones y Luna cuida tu internet

- **Decide Ollama, no Python**: Ollama elige qué tarea pediste y qué valores poner en juegos, OBS, escritorios, centinela y router. El código mide, pone límites y aplica. Se quitaron las tablas fijas.
- **Internet**: el centinela detecta conexiones nuevas que se pierden aunque el ping salga bien. Ollama dice si apunta a la compañía, al router o a un solo sitio, y si no está claro dice que no lo sabe.
- **Router**: mide los canales del Wi-Fi, busca qué recomiendan para cada ajuste y propone cambios con vista previa. Probado con un router real (Ubee UBC1310).
- **Etiqueta del router**: con una foto, Luna encuentra los datos para entrar. La foto no sale de tu PC.
- **Ajustes de Windows según tus componentes**, y se puede regresar uno solo. Nuevos: menú Inicio sin recomendaciones, búsqueda sin Bing, sin Widgets, Edge sin segundo plano, menús rápidos y efectos ligeros para PC modestas.
- Luna vuelve a leer cada ajuste antes de decir que quedó puesto.
- La vigía ya no apaga Ollama a media respuesta.
- **Versiones con números nuevos**: de 0.1 en adelante. La 3.6.0 ahora es la 1.3. La actualización automática no depende del número.

## 1.3 (antes 3.6.0) — 2026-12-28: Luna se actualiza sola

- **Sin volver a instalar**: Luna revisa GitHub una vez al día, baja solo los archivos que cambiaron, quita los que ya no usa y pone la versión nueva cuando nadie usa la PC. También a mano: `luna actualizar`, `luna actualizar revisar` y `luna actualizar deshacer`.
- Guarda lo de antes en `Respaldos\Luna`; si la versión nueva no abre, la regresa sola. No toca tus datos, tus modelos ni tus ajustes.
- Lo que cambió en tu PC (por ejemplo, un arreglo de la autorreparación) no se pisa sin preguntarte. Se apaga con `vigia.actualizar_luna` en `config.json`.
- **Repositorio más chico**: fuera las 29 copias de archivos de Moon que había en `Sistema` y lo que Luna no usa de Sona (Android, su servidor de comentarios y su instalador).

## 1.2 (antes 3.5.0) — 2026-12-28: Luna se arregla sola, prueba de verdad los aparatos y cambia los escritorios

- **Autorreparación**: cuando algo suyo falla, Ollama escribe el arreglo y su prueba; el código solo mide y pone límites.
- **Pruebas reales**: Luna no se fía del «OK» de Windows. Mide discos, sensores, Bluetooth, sonido y cámara. Pide permiso para usar el micrófono, la cámara o las bocinas, y no guarda fotos ni direcciones.
- **Aparatos**: detecta los que no responden y propone cómo arreglarlos.
- **Escritorios automáticos**: Home de base, Juego y Música solos, Limpio sin uso y luego suspensión. Cada cambio dice por qué.
- **Apagar desde Moon** apaga por completo.

## 1.1 (antes 3.4.1) — 2026-12-28: fuera la barra de escritorios y el código sin uso

- **Moon ya no tiene la barra de arriba «Juegos | Home | Música»**, ni su sección ni su pieza en Construir. Los escritorios siguen: Luna los cambia sola, y a mano se cambian en Construir.
- En Música, la orilla de arriba saca solo el brillo y los iconos del sistema.
- **Se quitó código que nada ejecutaba**: la maquinaria para ponerle parches a Norbanner (Moon es el código principal desde la 0.7), la pantalla de carga vieja, las investigaciones guardadas, tarjetas viejas del tablero y funciones sueltas.

## 1.0 (antes 3.4.0) — 2026-12-23: motor de música propio y Ollama recortado desde la instalación

### Música
- **Luna Musica**, una copia modificada de Sona 1.1.1 (GPL-3.0), es el motor del escritorio Música. Código en `Musica\`, programa en `Instalar\LunaMusica`. Moon la enciende y habla con ella directo, sin pasar por Luna ni por Ollama.
- Sus partes son piezas del escritorio: buscador, pantalla, reproductor, letra y cola. Tres diseños: disco, sona y vitrina.
- **Cuentas**: YouTube Music y Apple Music (catálogo de Apple; el sonido lo da su aplicación oficial). Spotify, Deezer y Amazon Music leen listas, sin probar con cuentas reales.
- **Favoritos y playlists** desde la barra del reproductor y el menú de cada canción.
- **Perfiles de uso**: completo al ver el escritorio Música; solo audio y una barra musical al trabajar o jugar.
- Reloj, lista y letra se diseñan con Construir. La rueda del ratón mueve la lista de Vitrina.
- Los fallos de la música se miden sin IA; Ollama se despierta solo para elegir un arreglo.

### Ollama
- La revisión después de instalar aparta los motores que la tarjeta no usa (`luna motor restaurar` los regresa). Antes había que pedirlo.
- También funciona si Ollama y Luna están en discos distintos.

### Instalador y documentos
- El instalador pone Luna Musica; el desinstalador quita sus datos y regresa los motores de Ollama.
- `COMO-FUNCIONA-LUNA.txt`: qué es cada parte, qué programas usa y para qué.

## 0.9 — 2026-12-22: semana de uso, NVIDIA y router

- **Semana de uso**: en una PC nueva solo se instalan drivers y Windows; juegos, red y componentes se ajustan después de medir una semana.
- **NVIDIA y router**: Ollama elige los valores según las métricas. Página Botones en Moon.
- **Moon sin Norbanner**: sin su actualizador, sus pantallas ni sus fondos.
- Luna ya no abre terminales al encender Ollama.

## 0.8 (antes 3.3.0) — 2026-12-21: construir sobre el escritorio de verdad

- **Construir es un botón**: abre una tira de herramientas sobre tu escritorio. Las piezas se mueven y estiran ahí mismo, con deshacer, rehacer, cancelar y terminar.
- **Escritorios**: crear, duplicar, renombrar, borrar y ordenar, también los que ya venían. Eliges cuáles salen en el cambiador, que ahora también es una pieza.
- **Cada pieza a detalle**: 12 o 24 horas, clima, fecha, segundos, tamaño, lugar, inclinación, colores, letra, fondo, esquinas, transparencia, cómo entra y cómo se mueve.
- **Cada animación de Moon** tiene su propia duración, y el rebote se puede quitar.
- **Luces**: 18 animaciones con tus colores, velocidad, brillo, dirección y música.
- **Luces espejo**: cada LED refleja su propia parte de la pantalla.
- **Para qué es cada escritorio**: qué debe tener, y qué luces, ventiladores y rendimiento pone Luna al entrar.

## 0.7 (antes 3.2.0) — 2026-12-21: Construir, fondos animados de Moon e instalación más firme

- **Construir** (panel de Moon): arma tu escritorio sobre un plano, con diseños ya hechos. Barra, colores, modo oscuro, fondo, piezas, menús y cada ajuste de Moon; al terminar queda fijo.
- **Fondos animados sin Lively**: Moon reproduce videos y GIF con la tarjeta gráfica y los pausa cuando las ventanas tapan el escritorio. El escritorio se redibuja según tu perfil de rendimiento (20, 30 o 60 cuadros por segundo).
- **Moon es el código principal**: ya no se le ponen parches. En cada versión del autor, Ollama revisa todo el código nuevo y lo escribe en Moon, en una copia; se mide, se compila y se instala con tu sí (`moon_actualizar.py`, `unir.py`).
- `actualizar_norbanner` acepta `github`: baja de este repositorio el Moon ya compilado y pone solo eso, con respaldo y prueba.
- Los programas de Moon ya no llevan dentro rutas de la PC donde se compilaron.

### Arreglos de la instalación (prueba en Windows 11 LTSC)
- El aviso de que la sesión de `gh` vence ya no corta la descarga; sin `gh` se baja igual.
- Si falla la descarga queda registro y no se quedan carpetas a medias.
- Desde una consola de administrador ya no se instala en `System32`: va a tu carpeta de usuario.
- La revisión después de reiniciar ya no truena al empezar, y si algo falla la pantalla lo dice en vez de quedarse en 0 %.
- Ollama: guarda el registro del instalador, reintenta y, si no se puede, pone la versión portátil oficial.
- Las descargas usan carpetas que el usuario normal también puede leer.
- OpenRGB: encuentra el enlace nuevo de su página. Intel DSA: usa los certificados de Windows.
- La tarea del test de una semana sí se crea. El historial de chats y el orden de archivos ya no marcan errores de más.
- FanControl: si no escribe su configuración, el error incluye lo que dijo (la causa sigue sin confirmarse).

## 0.6 (antes 3.1.0) — 2026-12-21: Moon es de Luna

- El repositorio trae Moon (código en `Moon\` y programas en `Instalar\`). El primer arranque ya no descarga ni corre el instalador de Norbanner: Luna copia Moon, pone WebView2 si falta, el arranque con Windows y cómo quitarlo.
- `lectura.py`: lee los textos largos completos, por partes y sin tope.
- `respaldo_ia.py`: cada frase basada en datos necesita una cita que exista; si no, no se dice («no lo sé»).
- `motor.py`, `mando.py`, `codigo_moon.py`: Ollama recortado a lo que usa la PC, y Ollama maneja Moon, luces, ventiladores y OBS.

## 0.5 (antes 3.0.0) — 2026-12-21: Luna es Ollama

Luna es el segundo nombre de Ollama. Antes contestaban expresiones regulares en Python; ahora todo mensaje llega al modelo.

- `cerebro.py`: Ollama entiende, decide y contesta (chat, consola, panel y `luna <frase>`). `cerebro.activo=false` regresa a la cadena anterior.
- `taller.py`, `taller_py.py`, `revisar_ps.ps1`: Ollama escribe sus herramientas para cada PC (Python para leer, PowerShell para cambiar). El código se revisa sin correrlo contra listas de lo permitido; los cambios piden s/N mostrando el código y se deshacen con `luna herramientas deshacer`.
- `verdad.py`: compara discos, GPU, VRAM y RAM con una segunda medición. Lo que no coincide no se guarda ni se contesta.
- `equipo_ia.py`: mide el equipo y Ollama decide su configuración (modelo, contexto, si queda encendida, qué hace mientras juegas).
- `ollama_vida.py`: Ollama se enciende al pedirle algo; la vigía apaga el que encendió Luna tras 10 min sin uso.
- `registros_ia.py`: Ollama lee la bitácora, la vigía, la salud, la memoria, los chats y los pendientes, y puede anotar.
- `aprender.py`: lecciones sacadas de los registros y `luna herramientas examen`.
- Vigías creadas por Luna: un script suyo corre cada cierto tiempo sin Ollama y avisa.

## 0.4 — 2026-12-16 al 21: luces, música, Moon y OBS

- Luces con OpenRGB, ventiladores con FanControl y widgets propios. Todo ordenado en una sola carpeta.
- Escritorio Música con disco, letra animada y efectos.
- Norbanner pasa a llamarse Moon. Repositorio público e instalación con una línea.
- OBS en vivo, revisión de directos, semana de uso y desinstalador.

## 0.3 (antes 2.1.0) — 2026-12-15: Norbanner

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

## 0.2 (antes 2.0.0) — 2026-12-14: Luna (reemplaza a MiSistema)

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

## 0.1 — 2026-12-06 al 14: MiSistema

- Lo que hubo antes de Luna: varios agentes de IA para tareas, drivers, escritorio, voz y juegos.

---

Numeración desde 0.1 (2026-12-29). Entre paréntesis, el número que tenía cada versión.
