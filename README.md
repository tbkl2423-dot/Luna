# Luna

Asistente local para diagnosticar y configurar una PC con Windows 11 de 64 bits. Su escritorio y su chat se llaman **Moon**.

> ## ⚠️ EN DESARROLLO — no es una versión estable, ni siquiera beta
>
> Luna está **en desarrollo activo**. Esto **no** es una versión final, de producción ni beta: es trabajo en curso que
> puede fallar, cambiar o romperse de una versión a otra. **Si la instalas, es solo para PROBARLA y reportar fallos.**
> Hace cambios en Windows (drivers, servicios, optimización); aunque guarda respaldos para deshacer, **úsala bajo tu
> propio riesgo y de preferencia en un equipo de pruebas, no en tu PC principal**. Sin garantías de ningún tipo.

## Instalar Luna

No necesitas cuenta de GitHub. Abre PowerShell en la carpeta donde quieres guardar Luna (por ejemplo `cd D:\`) y pega esta línea:

```powershell
[Net.ServicePointManager]::SecurityProtocol='Tls12'; $f="$env:TEMP\Instalar-Luna.ps1"; Invoke-WebRequest https://raw.githubusercontent.com/tbkl2423-dot/Luna/main/Instalar/Instalar-Luna.ps1 -OutFile $f -UseBasicParsing; powershell.exe -NoProfile -ExecutionPolicy Bypass -STA -File $f -DesdeGitHub
```

La pantalla de carga de Luna aparece en ese momento y ya no se va: ahí se ve la descarga, la instalación y todas las preguntas, que se contestan en la misma pantalla. Esc la minimiza.

Acepta el aviso de administrador de Windows. Luna detecta el equipo, te pregunta para qué lo usas y la pantalla de carga muestra cómo se instalan Ollama, los modelos locales, los drivers, Moon y las dependencias que necesita esa computadora; al final reinicia y revisa que todo funcione. La primera instalación requiere Internet y al menos 30 GB libres. Sirve también en Windows LTSC (sin winget).

Desde la versión 3.6.0 Luna **se actualiza sola**: baja lo que cambió, quita lo que ya no usa y conserva tus datos, modelos y
configuración. También a mano con `luna actualizar`, y se regresa con `luna actualizar deshacer`. Si tu Luna es anterior, pega la misma
línea una sola vez.

Cuando termine, abre una consola nueva y escribe `luna ayuda`.

Durante la primera semana Luna aprende cómo usas tu PC: qué juegas, si haces streams, si trabajas o programas, y cómo
responde tu equipo. Al cumplirse la semana te muestra esas métricas, te ofrece descargar lo que de verdad usas, la IA
propone cómo configurar tus juegos, tu red y tus componentes, y vuelve a optimizar Windows con ese uso. Puedes ver cómo va con `luna semana`. OBS solo se descarga si marcas que eres creador de
contenido.

## Desinstalar Luna

Abre PowerShell y pega esta línea:

```powershell
[Net.ServicePointManager]::SecurityProtocol='Tls12'; $f="$env:TEMP\Desinstalar-Luna.ps1"; Invoke-WebRequest https://raw.githubusercontent.com/tbkl2423-dot/Luna/main/Instalar/Desinstalar-Luna.ps1 -OutFile $f -UseBasicParsing; powershell.exe -NoProfile -ExecutionPolicy Bypass -File $f
```

Acepta el aviso de administrador. El desinstalador quita las tareas y procesos de Luna, los comandos `luna` e `ia`,
Moon y la carpeta de Luna. Antes te pregunta si también quieres quitar los programas que Luna instaló (Ollama, OBS...)
y si quieres borrar tus datos de Luna o conservarlos. Los ajustes de Windows se regresan con el punto de restauración
que Luna creó al instalarse; al final te ofrece abrirlo. También está en `Instalar\Desinstalar-Luna.ps1`.

## Cómo funciona y créditos

Luna es local: la IA ([Ollama](https://ollama.com)) y todo lo demás corren en tu PC. Para configurar Windows usa
programas de otras personas; en **[CREDITOS.md](CREDITOS.md)** está la lista completa. La explicación detallada, parte por
parte, está en **[COMO-FUNCIONA-LUNA.txt](COMO-FUNCIONA-LUNA.txt)**.

| Parte | Qué hace | Código |
| --- | --- | --- |
| **Ollama** | El cerebro: entiende, decide y contesta | El oficial; Luna lo recorta y lo maneja (abajo) |
| **Luna** | Mide, revisa que sea seguro, pide permiso, aplica y deshace | [`Sistema`](Sistema) (Python) |
| **Moon** | El escritorio, los widgets y el chat. Basado en [Norbanner](https://github.com/NobodyNot543/Norbanner) | [`Moon`](Moon) (Rust, MIT) |
| **Luna Musica** | El motor de música del escritorio. Basado en [Sona](https://github.com/icbelle/sona) | [`Musica`](Musica) (Flutter, GPL-3.0) |

### Qué cambia Luna en Ollama

El código de Ollama no está modificado: se instala el oficial. Luna cambia cómo queda y cómo se usa:

- **Recortado a tu tarjeta:** deja el motor que usa tu NVIDIA y aparta los demás. `luna motor` lo muestra y
  `luna motor restaurar` lo regresa. Sin NVIDIA no aparta ningún motor.
- **Solo cuando le hablas:** se enciende oculto al pedirle algo y se apaga tras 10 minutos sin uso.
- **Con manos:** maneja Moon, luces, ventiladores, tarjeta de video, red y OBS, y escribe sus propias herramientas para tu PC.
- **Con frenos:** cada herramienta se revisa antes de correr, los cambios piden permiso y los datos se miden dos veces.

### Música

El escritorio Música reproduce, busca, muestra letra y video, y guarda favoritos y playlists sin abrir otra ventana. Puedes
usar tu cuenta de YouTube Music o la de Apple Music; con Apple, el sonido lo da su aplicación oficial (Microsoft Store) y
hace falta suscripción. Spotify, Deezer y Amazon Music están hechos pero sin probar con cuentas reales.

## Licencias

`Moon` es MIT y `Musica` es GPL-3.0; cada carpeta trae su licencia. Son programas separados: Moon no contiene código de Sona.

## Privacidad

Tus conversaciones con Luna no salen de tu equipo. Internet se usa para descargas, clima, búsquedas que pides, música y
letras (se consulta título y artista) y las cuentas que conectes; tú inicias sesión en la página oficial. Luna puede enviar reportes **anónimos y opcionales** (errores y un
resumen técnico de lo que configura) para mejorar; el instalador pregunta, y se apaga con `luna mejoras desactivar`.
Nunca se envían tus chats, nombres, correos ni rutas personales.
