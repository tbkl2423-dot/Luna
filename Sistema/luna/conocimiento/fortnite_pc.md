# Conocimiento: Fortnite en cualquier PC (lo lee la IA al armar perfiles)

Investigado el 2026-12-09. Fuentes: ayuda y guías de Epic, Tom's Hardware, PC Gamer, PCWorld y foros de Intel.
Cada punto dice de dónde viene. Lo que se mide en la PC manda sobre esta guía. Para actualizarlo, edita este
archivo: no hace falta tocar el código.

## 1. Requisitos de Epic (para clasificar la PC)
- **Mínimo:** Intel HD 4000 o AMD Radeon Vega 8; Core i3-3225 3.3 GHz; 8 GB de RAM; Windows 10 22H2 de 64 bits.
- **Recomendado:** GTX 960, AMD R9 280 o equivalente, con 2 GB de memoria de video; Core i5-7300U o Ryzen 3 3300U;
  16 GB de RAM; SSD NVMe.
- **Para los presets de calidad Épico/Alto:** RTX 3070 o RX 6700 XT, 8 GB o más de memoria de video; i7-8700 o
  Ryzen 7 3700X; 16 GB de RAM.
- Por debajo del mínimo: modo Rendimiento, todo bajo, resolución 3D baja. Hay que avisar que puede no ir bien.

## 2. Modos de renderizado (2026)
- Epic **quitó DirectX 11** del menú (lo confirma en su ayuda). Quedan **DirectX 12** y **Rendimiento**; en
  algunos equipos aparece "Legacy Performance", que es el modo Rendimiento viejo.
- **Rendimiento:** DirectX 12 ligero. En el log aparece como `DX12ES31`; en el .ini, `PreferredFeatureLevel=es31`.
  - Apaga casi todo: sombras, Lumen, Nanite, escaladores y suavizado.
  - Es el que da **más FPS y menos latencia**, y el que **menos carga al procesador**.
  - Epic lo recomienda para competitivo. Es el indicado para gráficos integrados y tarjetas débiles o viejas.
- **DirectX 12:** permite todo lo visual (Lumen, Nanite, sombras virtuales, DLSS, TSR, XeSS).
  - Requiere Shader Model 6. Algunos gráficos Intel viejos (Iris Xe con drivers antiguos) no lo soportan; ahí
    solo queda el modo Rendimiento.
  - Puede tener tirones por compilación de shaders (ver sección 6).

## 3. Escalado y suavizado según la tarjeta (solo en DirectX 12)
FSR no está disponible en Fortnite (ayuda de Epic).

| Tarjeta | Opciones |
|---|---|
| NVIDIA RTX (2000 o más nueva) | DLSS: DLAA 100 %, Calidad 66.7 %, Equilibrado 58 %, Rendimiento 50 %, Ultra rendimiento 33 % |
| NVIDIA GTX, AMD Radeon | No tienen DLSS. Usar TSR (sirve en cualquier tarjeta; Medio/Alto, o Bajo si faltan FPS) o XeSS |
| Intel Arc | XeSS o TSR |
| Gráficos integrados | Mejor el modo Rendimiento, sin escalado |

- Bajar la resolución interna **solo sube los FPS si el límite es la tarjeta**. Si el límite es el procesador,
  no sube nada y el escalador hasta gasta procesador (Tom's Hardware: si los modos Calidad y Rendimiento dan los
  mismos FPS, el límite es el procesador).
- No usar generación de cuadros: inventa cuadros, sube la latencia y engaña la medición.
- La resolución dinámica baja sola hasta el 50 %. Si el límite es el procesador, solo se ve borroso.

## 4. Cómo saber qué limita (con las mediciones)
- **Uso de la tarjeta cerca de 95-100 %:** el límite es la tarjeta. Bajar gráficos y escalar ayuda mucho.
- **Uso de la tarjeta lejos de eso (40-70 %) y FPS que casi no cambian al bajar gráficos:** el límite es el
  procesador.
  - Ayuda: modo Rendimiento, distancia de visión menor, menos efectos en peleas, modo de juego de Windows,
    prioridad alta del juego y cerrar programas de fondo.
  - Con DLAA o TSR al 100 % se gana imagen sin perder FPS.
- **Memoria de video usada cerca del total:** bajar texturas primero. Con 4 GB o menos, nada de Nanite ni Lumen.
- **RAM usada cerca del total** (por ejemplo, 8 GB): cerrar el navegador y otros programas; texturas bajas.
- **Tirones (1 % bajo muy por debajo del promedio):** suelen ser shaders, disco lento o RAM llena, no falta de
  potencia.

## 5. Qué cambia según el tipo de PC
- **Gráficos integrados (Intel UHD o Iris Xe, AMD Vega o Radeon 680M/780M):**
  - Modo Rendimiento, todo en bajo y resolución 3D baja (LaptopMag, foros de Intel).
  - PC Gamer recomienda dejar la distancia de visión algo más alta porque ayuda a ver enemigos.
  - La RAM es la memoria de video: dos módulos (doble canal) hacen una gran diferencia. Con un solo módulo,
    avisarlo.
  - Una Vega 11 ya pasa de 60 FPS a 1080p en bajo (PC Gamer).
- **Laptop con tarjeta dedicada:**
  - Jugar **conectada a la corriente**; con batería el rendimiento cae (varias guías).
  - Revisar que Fortnite use la tarjeta dedicada y no la integrada: Configuración > Sistema > Pantalla >
    Gráficos > Alto rendimiento.
  - La temperatura limita: el perfil Equilibrado suele rendir más estable que Calidad.
- **Tarjeta media (GTX 1650/1060, RX 580/6600, RTX 3050/3060):** DirectX 12 en bajo-medio con TSR o DLSS
  Calidad, o el modo Rendimiento si se busca FPS.
- **Tarjeta alta (RTX 3070+, RX 6700 XT+):** DirectX 12 con Lumen, Nanite y sombras virtuales en Calidad. Si el
  procesador limita, DLAA.
- **Procesador de 4 núcleos o menos:** el procesador va a limitar. Modo Rendimiento, distancia de visión baja,
  cerrar todo lo de fondo.
- **Disco duro mecánico (HDD):** tirones al cargar texturas y personajes. Recomendar instalar Fortnite en un SSD.
- **8 GB de RAM:** el mínimo; habrá tirones si hay más programas abiertos.

## 6. Tirones y estabilidad
- **Shaders en DirectX 12** (ayuda de Epic): la primera partida tras actualizar el juego o el driver da tirones
  mientras compila. Si los tirones siguen siempre, borrar la caché de shaders (DXCache de NVIDIA) puede
  arreglarlo.
- **Driver de la tarjeta viejo o mal instalado:** causa clásica de tirones tras un parche de Fortnite.
- **Reflex (NVIDIA):** Encendido + boost baja la latencia. En AMD, Anti-Lag (2 en las Radeon 7000/9000) hace
  algo parecido desde su panel.

## 6a. Funciones de Unreal Engine 5 y el autoajuste (Epic, Capítulo 4, dic. 2022; pegado por el usuario)
Es de 2022: lo de "DLSS deshabilitado temporalmente" ya no aplica (hoy DLSS funciona, se comprobó en el log).
- **Nanite:** geometría con millones de polígonos. Solo en DirectX 12. Al activarlo, "Sombras" pasa a ser
  **sombras virtuales**. Se activa solo con los preestablecidos Alto o Épico. No se cambia a mitad de partida.
  Mínimo: NVIDIA Maxwell+ o AMD GCN+. **Recomendado: RTX 2080 / RX 5700 o mejor**: por debajo, Nanite sobra.
- **Iluminación global:** **Lumen** en Alta o Épica. Sin Nanite solo hay "Deshabilitado" u "Oclusión ambiental"
  (esquinas oscurecidas, más barata).
- **Reflejos:** Lumen en Alta o Épica. Sin Nanite: "Deshabilitado" o "Espacio de pantalla" (solo refleja lo que
  está en pantalla).
- **Trazado de rayos por hardware:** requiere Nanite + GI y reflejos en Lumen. Hay que reiniciar el juego. Es lo
  más pesado; solo para Calidad en tarjetas altas.
- **Superresolución temporal (TSR):** Recomendado (decide la resolución 3D), Rendimiento, Equilibrado, Calidad,
  Nativo o Personalizado.
- **"Ajustar calidad automáticamente"** (el botón del menú): pone casi todo en Bajo/Medio/Alto/Épico según la
  prueba de CPU/GPU, GI y reflejos incluidos, TSR y "Recomendado". **Nunca activa el desenfoque de movimiento**.
  Lo que eligió en esta PC está en `recomendado_por_fortnite` del contexto: es la base de **Equilibrado**.
- Para mostrar Nanite y Lumen (stream/grabación), Epic dice: DirectX 12 + autoajuste + ajustar TSR al equipo.

## 6c. Cómo se mide (lecciones del 2026-12-09)
- **No cuentan las cargas ni la sala:** solo los tramos en partida según el log de Fortnite, desde que sale el
  autobús (+20 s) hasta que vuelve al menú. Al abrir con una configuración nueva, DirectX 12 compila shaders
  2-3 min: 40-50 FPS y ~1,400 tirones/min que **no son del perfil**.
- **La medición también gasta:** PresentMon, el observador con capturas, el registro y otros programas abiertos
  (la terminal, el asistente) corren en segundo plano. Jugando sin medir, los FPS deberían ser **un poco más
  altos**. `medicion_cpu_pct_prom` dice cuánto procesador gastó la medición; en una PC limitada por el procesador
  eso pesa más.
- **Ventanas y programas en segundo plano** (usuario, 2026-12-10): durante las pruebas hay otras ventanas
  abiertas (terminal, asistente, navegador, antivirus). Cada partida guarda cuánto procesador gastaron
  (`segundo_plano_cpu_pct_prom`) y cuáles (`segundo_plano_programas`), y da `fps_estimado_sin_fondo_techo`: lo
  máximo que subiría el promedio sin ellos. Es un techo: con 16 hilos casi todo el fondo corre en otros núcleos,
  así que lo real suele ser menos. Al comparar perfiles, desconfiar si el fondo cambió mucho entre partidas.
- **Menos de 8 min en partida no es confiable:** un solo golpe (aterrizar, una carga del mapa) mueve mucho los
  números. Mejor 10+ min o varias partidas.
- **No cambiar ajustes con la medición corriendo:** cada cambio recompila y ensucia los datos.

## 6b. Resolución de pantalla (y la "estirada")
- **Nativa del monitor:** la recomienda Epic en su guía competitiva (muchos competitivos usan 1920x1080), y
  ProSettings dice que la mayoría de los profesionales juega así. Es la opción por defecto en todos los perfiles.
- **Estirada (stretched, p. ej. 1680x1050 o 1600x1080 en un monitor de 1920x1080):** algunos competitivos la
  usan; las fuentes no se ponen de acuerdo en cuántos. Los modelos se ven más anchos, pero **recorta el campo de
  visión horizontal**. Requiere:
  - Una resolución personalizada en el panel de NVIDIA o AMD, con el escalado a pantalla completa.
  - El .ini en **solo lectura**: bloquea a la IA, que ya no puede aplicar perfiles, y Epic advierte que causa
    problemas.

  Un blog de junio de 2026 dice que Epic la prohibió (sin confirmar). La IA **no la aplica**; solo la menciona
  como opción que el usuario decide y prueba aparte.
- **Bajar la resolución de pantalla** (no la 3D) solo ayuda si el límite es la tarjeta. Para eso es mejor bajar
  la resolución 3D o usar un escalador, que no tocan el HUD ni la nitidez del texto.

## 7. Para qué sirve cada perfil y cómo se evalúa (definido por el usuario)
- **Máximo rendimiento**: solo importan los FPS; la imagen no cuenta. Todo al mínimo, modo Rendimiento,
  resolución 3D mínima. Se evalúa por el **promedio de FPS**.
- **Competitivo**: para **torneos y competencias**, no para subir FPS. Lo que importa es:
  - Ver enemigos y construcciones con claridad: resolución 3D 100 %, sin pasto ni sombras.
  - Latencia mínima: modo Rendimiento, Reflex + boost, pantalla completa, sin sincronización vertical.
  - FPS parejos, sin tirones.

  Distancia de visión: Epic dice Cerca. Varios profesionales top usan **Media** (Peterbot, Bugha; esports.net) y
  con Cerca las construcciones al borde se ven semitransparentes (hone.gg). Se evalúa por el **1 % bajo y los
  tirones por minuto**, no por el promedio.

  Imagen: los profesionales usan **modo daltónico Protanope con intensidad 5-7** (6 para empezar; no cambia los
  FPS) y el brillo alto (FaZe Sway lo pone al máximo). Fuentes: dotesports, theglobalgaming, progameguides,
  sportskeeda.

  Fuera del .ini: Epic recomienda auriculares 3D, visualizar efectos de sonido, construcción y edición sencilla.
  El modo daltónico vive en la cuenta de Epic: la IA lo revisa y dice qué poner en el menú.
- **Rendimiento**: lo más fluido sin que se vea mal (DirectX 12).
- **Equilibrado** (usuario, 2026-12-09): para **disfrutar** el juego, no para competir. Parte de lo que
  **recomienda Fortnite** para esta PC (su autoajuste) y quita solo lo que exige de más. Se ve bien **sin
  exigirle a la PC**: tarjeta y procesador con margen, temperatura baja. Se evalúa por **estabilidad**: % de FPS
  estables, variación y tirones, no por FPS máximos.
- **Calidad**: lo más bonito que la PC aguanta jugando cómodo (casi nunca bajo ~90 FPS).

## 8. Windows
- **Modo de juego:** ayuda sobre todo cuando el límite es el procesador.
- **Programación de GPU acelerada por hardware (HAGS):** puede bajar la latencia, pero no garantiza FPS. Con
  drivers viejos puede dar problemas (PCWorld). Los gráficos integrados a veces no la soportan.
- **Plan de energía:** "Alto rendimiento" en escritorio; en laptop, conectada a la corriente.
- **Pantalla completa** y sincronización vertical apagada: menos latencia (Epic). FPS sin tope salvo que haya
  desgarro.

## 9. Cómo probar perfiles (lo hace la IA sola; enseñado 2026-12-10)
1. `ia prueba fortnite todos` (o un perfil: `ia prueba fortnite equilibrado`). Con el juego CERRADO aplica el
   perfil, con respaldo, y lo comprueba en el .ini.
2. La vigía detecta el juego y lanza `prueba-auto`: observador + registro + PresentMon, sin ventanas.
3. Cuenta solo el tiempo EN PARTIDA (log del juego). A los **10 min** avisa "puedes salir" y deja de grabar.
4. Mide: FPS, 1 % bajo, mínimo jugable, máximo, % estables, variación, tirones, tarjeta, procesador,
   temperatura, CPU de la medición y del segundo plano → estimado sin fondo (techo).
5. Al cerrar el juego aplica el siguiente perfil y avisa "ábrelo". Al final escribe `campana-<fecha>.md` con la
   tabla y avisa.
Reglas: no cambiar ajustes mientras graba; menos de 8 min = poco confiable; comparar perfiles con el mismo
segundo plano; cada perfil se juzga por SU propósito (Máximo: FPS; Competitivo: 1 % bajo y tirones;
Equilibrado: estabilidad sin exigir a la PC; Calidad: imagen con FPS cómodos).
