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

Si ya tienes Luna, la misma línea actualiza el código y conserva tus datos, modelos y configuración.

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
programas libres de otras personas — Moon (basado en [Norbanner](https://github.com/NobodyNot543/Norbanner), MIT),
Lively, LibreHardwareMonitor, FanControl, OpenRGB, Windhawk y más. En **[CREDITOS.md](CREDITOS.md)** está la lista
completa, con qué hace Luna con cada uno y para qué.

## Privacidad

Nada sale de tu equipo salvo que lo permitas. Luna puede enviar reportes **anónimos y opcionales** (errores y un
resumen técnico de lo que configura) para mejorar; el instalador pregunta, y se apaga con `luna mejoras desactivar`.
Nunca se envían tus chats, nombres, correos ni rutas personales.
