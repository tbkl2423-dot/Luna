# Luna

Asistente local para diagnosticar y configurar una PC con Windows 11 de 64 bits.

## Instalar Luna

Acepta la invitación al repositorio e inicia sesión en [GitHub CLI](https://cli.github.com/) con `gh auth login`. Abre PowerShell en la carpeta donde quieres guardar Luna y pega esta única línea:

```powershell
& ([scriptblock]::Create((gh api --hostname github.com -H 'Accept: application/vnd.github.raw+json' repos/tbkl2423-dot/Luna/contents/Instalar/Instalar-Luna.ps1 | Out-String))) -DesdeGitHub
```

El comando descarga Luna y abre su instalador. Acepta el aviso de administrador de Windows. Luna detecta el equipo y la pantalla de carga muestra cómo se instalan Ollama, los modelos locales, Norbanner con Luna System y las dependencias que necesita esa computadora. La primera instalación requiere Internet y al menos 30 GB libres.

Cuando termine, abre una consola nueva y escribe `luna ayuda`.
