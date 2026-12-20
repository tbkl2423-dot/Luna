# Luna: manual de uso

Escribe `luna <petición>` en cualquier terminal; `luna` sola abre la consola con menú. Todo lo que cambia algo
muestra primero qué va a hacer y cómo revertirlo, y pregunta **s/N** (Enter = no). La bitácora (`luna bitacora`)
guarda cada cambio con su valor anterior.

> Si escribes algo que no es de diagnóstico, optimización o diseño, Luna contesta "no sé" y no hace nada.

## Terminal desde el chat del escritorio

- Escribe **/ps** seguido de un comando de PowerShell. Por ejemplo, **/ps Get-Location** muestra la carpeta actual. El resultado aparece en el chat. Si ocupa varias páginas, usa **/salida 2** para seguir leyendo.
- Escribe **/cd E:\Luna** para cambiar la carpeta de los siguientes comandos. **/cd** muestra la carpeta actual.
- Escribe **/terminal** para abrir PowerShell o **/terminal Grok** para abrir el agente en una terminal interactiva. También puedes indicar Luna, Codex, Claude Code, OpenCode o Gemini según lo que tengas instalado.

En la terminal normal y en el panel, Luna también guarda los turnos en TXT. Mientras la Vigía está activa, los historiales locales de Grok, Claude Code y Codex se actualizan automáticamente.

Escribe **test de juegos** para iniciar el monitoreo continuo. Luna mide FPS reales y latencia de internet de cada juego que abras y guarda los informes en **RegistrosChat/monitoreo-juegos.txt**. Usa **¿sigues corriendo el test?** para consultar el estado y **para el test** para detenerlo. El comando **test de stream** revisa OBS y la transmisión.

El sensor de internet toma una muestra por minuto mientras Windows está iniciado. **Mide latencia** compara el router local con Cloudflare y resume la última hora. **Prueba router bajo carga** mide si la latencia sube durante descarga o subida. Usa **configura mi router** para revisar las recomendaciones sobre SQM o QoS basadas en los resultados. Los diagnósticos de juegos y OBS leen las últimas muestras guardadas. La prueba bajo carga solo está disponible sin juegos abiertos y fuera del directo.

Las órdenes y sus resultados quedan en el historial local del chat. Los comandos y las salidas de PowerShell se excluyen de los registros compartidos.

Cada terminal de un agente que abras con **/terminal** recibe su propio TXT en la carpeta **RegistrosChat** de los datos de Windows de Luna. El TXT **chat-grupal.txt** reúne la conversación del widget. Al cambiar de agente, este puede retomar los mensajes y los registros recientes. Codex, Claude Code y Grok también sincronizan su diálogo visible desde el historial local al volver al chat. Luna guarda su diálogo en su propio TXT. OpenCode y Gemini añaden el diálogo a su TXT desde la terminal. Usa **/registros** para actualizar y localizar los TXT de conversaciones anteriores de Codex, Claude Code y Grok en la subcarpeta Historial.

## 1. Diagnosticar (solo lee, nunca cambia nada)

| Comando | Qué hace |
|---|---|
| `luna diagnostica mi pc` | Revisión completa: errores del Visor de eventos de 7 días (disco, drivers, apagados sin cerrar, servicios caídos), minidumps de pantallazos, SMART de cada disco, temperaturas y su historial, tareas automáticas, Ollama, drivers firmados, espacio |
| `luna sensores` | Ahora mismo: temperatura y uso de CPU/GPU, VRAM, RAM y los procesos que más consumen |
| `luna por qué va lenta` / `luna qué se come la RAM` | Lo de ahora + las últimas 24 h de la Vigía: picos, procesos que más veces estuvieron entre los pesados, eventos (programas abiertos, modo juego, cierres inesperados) |
| `luna revisa mis drivers` | Escanea drivers y Windows Update, busca reportes en internet y dice si conviene instalar cada uno (modelo + verificador). Instala solo lo que elijas por número y confirmes |
| `luna informe` | Informe del día |
| `luna anomalias` | Lo que encontró el centinela y qué arregló solo (solo arreglos seguros) |
| `luna hardware` | Plan de sensores y perfiles para este equipo |
| `luna fabricantes`, `luna perifericos`, `luna escanea-mouse` | Programas de fabricante, periféricos y mouse |
| `luna velocidad de internet` | Latencia, jitter, pérdida y prueba de velocidad |

## 2. Optimizar (siempre pide s/N)

| Comando | Qué hace |
|---|---|
| `luna optimizar` | Mide, propone del catálogo (servicios, inicio, telemetría, ajustes para jugar, plan de energía) y aplica lo que confirmes |
| `luna inicio` / `luna procesos` | Programas que arrancan con Windows / prioridades de procesos |
| `luna limpiar-programas` / `luna limpiar-restos` | Propone desinstalar lo que no usas y borrar restos (a la Papelera cuando se puede) |
| `luna perfil [jugar\|normal\|optimizacion_unica\|escritorio_limpio]` | Aplica un perfil completo de Windows tal cual (sin IA) |
| `luna perfil fortnite\|roblox\|minecraft <perfil>` | Perfil de un juego (respaldo del archivo de configuración antes) |
| `luna calibra fortnite para competitivo` | Ajusta Fortnite (DLSS/FSR, nitidez, baja latencia...) y mide FPS antes y después |
| `luna mide fps` / `luna prueba roblox resultado` | Medición de FPS y resultado de pruebas |
| `luna configura obs` | Elige del **catálogo de perfiles probados** el mejor stream y la mejor grabación para tu subida y disco medidos; respalda el perfil, anota el valor anterior y comprueba que OBS lo cargó |
| `luna obs medir` | Compara la última sesión de OBS con la de antes del último cambio: fotogramas perdidos por codificación, render y red, y uso de GPU/CPU. Si empeoró, lo dice |
| `luna obs revertir` | Restaura los perfiles de OBS del respaldo del último cambio |
| `luna prioridad juegos`, `luna tecla-windows` | Prioridad de juegos y bloqueo de la tecla Windows al jugar |

**OBS nunca se toca mientras transmite o graba.** Si lo pides en vivo, Luna dice que esperes a terminar.

El **modo juego / stream automático** lo hace la Vigía sola: al abrir un juego descarga la IA de la VRAM, pone
Máximo rendimiento y pausa el panel; al cerrarlo restaura tu plan y el panel.

## 3. Diseñar (siempre pide s/N)

| Comando | Qué hace |
|---|---|
| `luna pon la barra de tareas transparente` | Barra (TranslucentTB / Windhawk), solo lo pedido |
| `luna agrega una tarjeta de temperatura al panel` | Panel de tarjetas de Rainmeter |
| `luna los bordes deben ser transparentes`, `luna modo oscuro` | Bordes, tema |
| `luna replicar-diseno <imagen o link>` | La visión (`gemma4:e4b`) mira la imagen y propone un diseño con las piezas del catálogo |
| `luna arregla el diseño` | Reaplica el diseño guardado (también tras reinstalar Windows) |
| `luna panel auditar` | Revisa el panel con clics reales |

## 4. Investigar (solo drivers, hardware o configuración)

`luna investiga <pregunta o URL>` y `luna lee <archivo> [pregunta]` responden con fuentes citadas. Si el tema no
es de hardware, drivers o configuración (Windows, OBS, juegos), no buscan nada.

## 5. Memoria y proveedores

| Comando | Qué hace |
|---|---|
| `luna memoria buscar <tema>` | Lo que Luna sabe de ti y tu PC, con su origen |
| `luna memoria importar` | Lee (solo lectura, local) tus sesiones de Codex, Claude Code y Grok Build; quita llaves, contraseñas, tokens y correos; extrae hechos cortos; el verificador los revisa; guarda los buenos en `E:\Luna\Datos\Memoria` |
| `luna recuerda <hecho>` / `luna olvida <texto>` | Agregar / borrar un recuerdo |
| `luna equipo` | Qué proveedor usa cada dominio |
| `luna equipo usar <diagnostico\|optimizacion\|diseno> <ollama\|codex\|claude\|grok>` | Proveedor de un dominio. Opcional: si falla, se usa el local |
| `luna equipo probar <proveedor>` | Prueba que el proveedor responda |
| `luna modelos` | Cambia el modelo principal o el respaldo en CPU de un dominio |

## 6. Hábitos, pendientes, recordatorios y respaldo (código, sin IA)

```
luna habito gym [hoy|ayer|AAAA-MM-DD]     luna habitos
luna pendiente comprar pasta térmica       luna pendientes        luna hecho 1
luna recordatorio mañana 09:00 pagar luz   luna recordatorio en 30m sacar la ropa
luna recordatorios                         luna cancela-recordatorio 1
luna respaldo [documentos|imagenes|escritorio|disco_d]
```

## 7. Automáticos

`luna automaticos instalar | quitar | estado`: Vigía (al iniciar sesión), Informe, Optimizar, SMART y Sensores CPU,
en el Programador de tareas (carpeta `\MiSistema\`). Ninguna usa IA.

## 8. Si algo sale mal

- `luna bitacora 30`: qué se cambió, cuándo y qué había antes.
- Diseño u optimización: `luna deshaz lo último` (herramienta `deshacer`) o `luna perfil normal`.
- OBS: `luna obs revertir`.
- Archivos de juegos: junto a cada archivo queda una copia `*.antes-ia-<fecha>`.
- Respaldo del código anterior (MiSistema): `E:\Respaldos\MiSistema-viejo-2026-12-14`.
