# Luna

Asistente local para diagnosticar y configurar una PC con Windows 11 de 64 bits. Su escritorio y su chat se llaman **Moon**.

## Instalar Luna

No necesitas cuenta de GitHub. Abre PowerShell en la carpeta donde quieres guardar Luna (por ejemplo `cd D:\`) y pega esta línea:

```powershell
[Net.ServicePointManager]::SecurityProtocol='Tls12'; $f="$env:TEMP\Instalar-Luna.ps1"; Invoke-WebRequest https://raw.githubusercontent.com/tbkl2423-dot/Luna/main/Instalar/Instalar-Luna.ps1 -OutFile $f -UseBasicParsing; powershell.exe -NoProfile -ExecutionPolicy Bypass -STA -File $f -DesdeGitHub
```

La pantalla de carga de Luna aparece en ese momento y ya no se va: ahí se ve la descarga, la instalación y todas las preguntas, que se contestan en la misma pantalla. Esc la minimiza.

Acepta el aviso de administrador de Windows. Luna detecta el equipo, te pregunta para qué lo usas y la pantalla de carga muestra cómo se instalan Ollama, los modelos locales, los drivers, Moon y las dependencias que necesita esa computadora; al final reinicia y revisa que todo funcione. La primera instalación requiere Internet y al menos 30 GB libres. Sirve también en Windows LTSC (sin winget).

Si ya tienes Luna, la misma línea actualiza el código y conserva tus datos, modelos y configuración.

Cuando termine, abre una consola nueva y escribe `luna ayuda`.

## Créditos

Moon está basado en [Norbanner](https://github.com/NobodyNot543/Norbanner) (licencia MIT).
