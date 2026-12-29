# Luna Musica

Motor de música de [Luna](../README.md). Es una **versión modificada de [Sona](https://github.com/icbelle/sona) 1.1.1**
(Copyright (C) 2026 Sona Contributors), hecha en diciembre de 2026. **No es una versión oficial de Sona** ni la respaldan sus
autores: los fallos de esta copia se reportan en el repositorio de Luna. Gracias a ellos por el programa original.

Licencia: **GPL-3.0-only**, la misma de Sona. Ver [LICENSE](LICENSE) y [NOTICE.md](NOTICE.md). El LÉEME original está en
[README-SONA.md](README-SONA.md). Este es el código del programa que viene compilado en `Instalar/LunaMusica`.

## Qué se cambió (diciembre de 2026)

- `--escritorio`: una ventana transparente cuyas partes son piezas del escritorio de Moon (`lib/ui/escritorio.dart`).
- Puente local con Moon, solo en 127.0.0.1 y con clave (`lib/platform/puente_moon.dart`).
- Interfaz en español (`app_strings_es.dart`).
- Listas de otras cuentas (`cuentas_luna.dart`) y catálogo público de Apple (`lib/core/apple/`, `apple_state.dart`).
- `LunaApple.exe` (`windows/runner/luna_apple_main.cpp`): le da órdenes a la aplicación oficial Apple Music, que es la que suena.
- Corazón y «+» en la barra del reproductor.
- Registro de estado y fallos para Luna (`registro_luna.dart`).
- Nombre, carpetas de datos y perfil propios; sin actualizador, para no chocar con un Sona instalado.
- Se compila sin ATL ni modo de desarrollador (`windows/compat/`).

No se incluyen `.github`, `.agent`, las imágenes de `docs/media`, `android`, `workers` (su servidor de comentarios) ni lo que usa su
autor para publicar Sona (`installer`, `scripts`, winget). Están en el repositorio original.

## Compilar

Con git, Flutter 3.50.4, Rust y Visual Studio Build Tools 2022 (C++):

```powershell
powershell -ExecutionPolicy Bypass -File compilar.ps1
```
