# Luna

Todo lo de Luna vive en esta carpeta. Para llevarla a otra computadora, copia la carpeta `Luna` completa (a cualquier
disco) y corre `Instalar\Instalar-Luna.ps1` (clic derecho → *Ejecutar con PowerShell*). Pide permiso de administrador
una sola vez.

| Carpeta | Qué hay |
| --- | --- |
| `Sistema` | El código de Luna, sus entornos de Python (`.venv`, `.venv-extras`) y `config.json` |
| `Programas` | Los programas que usa Luna: Ollama, FanControl, OpenRGB, LibreHardwareMonitor, Lively-cli; `Instaladores` (driver PawnIO) |
| `Modelos` | Los modelos de IA de Ollama (`OLLAMA_MODELS`) |
| `Datos` | Asistente (hábitos y pendientes), Memoria, Sensores y Windows (diseño, bitácora, estado del panel) |
| `Fuentes` | El código de Norbanner que Luna parcha y compila |
| `Respaldos` | Lo que Luna guarda antes de cambiar algo, para deshacerlo |
| `Instalar` | El instalador para otra PC |

## Qué hace el instalador

1. Python 3.12 (lo instala con winget si falta) y los entornos de Luna (los rehace si no sirven en esa PC).
2. Los comandos `luna` e `ia` en la consola.
3. Ollama con los modelos de esta carpeta.
4. Las tareas de Luna: vigía, informe diario, salud de discos, sensores, ventiladores.
5. El driver PawnIO, FanControl al iniciar Windows y el enlace con Norbanner (panel Luna System).

## Lo que se hace a mano en cada PC

- **Norbanner:** instálalo y pide a Luna `actualiza norbanner` (le pone los parches de Luna).
- **Ventiladores:** en otra PC los ventiladores son distintos. Abre `Programas\FanControl\FanControl.exe`, haz la
  configuración asistida, guarda, y pide a Luna "que luna maneje los ventiladores".
- **Luces:** abre `Programas\OpenRGB` una vez, ajusta las zonas (*Save and close*) y pide "efecto vivo en las luces".

Las rutas de `config.json` se escriben con `{luna}` (esta carpeta), así que funciona desde cualquier letra de disco.
