# Luna: especificación

Versión 2.0.0, del 2026-12-14. Sustituye a MiSistema (ver CHANGELOG.md).

## 0. Versión 3: Luna es Ollama (2026-12-21)

Con `cerebro.activo` en config.json, `cadena.atender` entrega todo a `cerebro.atender`, y esto manda sobre lo de abajo donde se contradigan:

- **R1 (catálogo cerrado):** ya no limita a Ollama a herramientas escritas de antemano; crea las suyas. Lo cerrado es qué comandos puede usar ese código (`taller.LEER`, `taller_py.ATRIBUTOS`, registro, servicios y plan de energía).
- **R4 (verificador y s/N):** los cambios siguen pidiendo s/N con el código a la vista.
- **R5 (no sé):** la plática general la contesta el modelo; ya no hay `NO_SE` por palabras clave.
- La cadena por dominios sigue siendo el sistema que Ollama usa con `pedir_sistema`. Pruebas: `tests/test_cerebro.py`.

## 1. Alcance

Luna atiende tres dominios y nada más: **diagnóstico**, **optimización** y **diseño** de esta PC con Windows 11.

- Equipo: RTX 4060 Ti 8 GB, Ryzen 7 5800X, 16 GB de RAM.
- Fuera de esos dominios responde `dominios.NO_SE` y no actúa.

Funciones de apoyo que se conservan:

- **Investigación web y lectura de documentos:** solo sobre drivers, hardware y configuración.
- **Vigía 24/7:** solo código.
- **Memoria compartida:** local.
- **Proveedores externos:** opcionales.
- **Hábitos, pendientes, recordatorios y respaldos ZIP:** código, sin IA.

## 2. Arquitectura

```
__main__.py   comandos fijos (código) ─┐
                                       ├─> cadena.atender(petición)
consola.py    menú                    ─┘
cadena.atender:
  1. respuesta_directa()      código + sensores: diagnóstico completo, consumo/lentitud, red, OBS (configurar,
                              medir, audio)
  2. dominios.clasificar()    router en CÓDIGO por puntos de palabras clave -> dominio | None ("no sé")
  3. _atender(dominio):
       agente.atajo()         rutas de código del dominio (perfiles, salud, drivers sin IA...)
       memoria.contexto()     solo local; NUNCA se envía a un proveedor externo
       loop max_intentos:
         intento 1: proveedor externo si el dominio lo tiene (sin memoria); si falla -> local
         local: nucleo.chat(modelo principal, GPU); último intento: respaldo en CPU (num_gpu 0)
         agente.validar()     código: JSON, catálogo del dominio (ctx["solo"]), esquema y rangos
         verificador.revisar()  segunda pasada con datos locales; si duda, RECHAZA
       aprobado -> memoria.aprender() (hechos verificados) -> agente.entregar(confirmar)  [s/N por acción]
       no aprobado -> "No se aplicó nada"
```

| Módulo | Papel |
|---|---|
| `dominios.py` | Router, palabras por dominio, filtro de temas técnicos y mensajes "no sé" / fuera de tema |
| `agentes/diagnostico.py` | Agente de diagnóstico: drivers, salud y lentitud |
| `agentes/windows.py` | Agente de optimización y de diseño, con un tool set por dominio |
| `agentes/verificador.py` | Verificador |
| `herramientas/` | Catálogo cerrado: cada herramienta trae `validar`, `aplicar`, `deshacer` y `resumen`. `DOMINIO` dice qué herramientas ve cada dominio |
| `nucleo.py` | Ollama por HTTP: `chat`, `chat_json` con esquema, turno exclusivo, un solo modelo en VRAM |
| `obs.py` | Catálogo de perfiles, plan en código, respaldo, verificación, medición antes/después y reversión. Nunca actúa en vivo |
| `vigia.py` | Rastreo 24/7, modo juego y stream automático, rotación |
| `memoria.py`, `memoria_compartida.py`, `historiales.py` | Memoria local y la importación de historiales |
| `proveedores_codigo.py` | Codex, Claude Code y Grok Build en modo de solo propuesta |

## 3. Reglas

Cada regla tiene pruebas en `tests/test_reglas.py`; también en `test_obs.py` y en las pruebas de herramientas.

| # | Regla | Cómo se cumple | Prueba |
|---|---|---|---|
| R1 | **Catálogo cerrado** | Cada dominio solo ve su tool set: `validar_plan` rechaza cualquier herramienta fuera de `ctx["solo"]` o inexistente. OBS solo elige de `obs.CATALOGO`, o de `config.obs.catalogo` validado con el esquema; una entrada inválida se descarta | `test_catalogo_cerrado_por_dominio`, `test_obs_solo_elige_del_catalogo`, `test_obs_catalogo_de_config_invalido_se_ignora` |
| R2 | **Medir, no opinar** | La Vigía guarda la línea base: muestras, procesos y eventos. `obs medir` compara fotogramas perdidos y GPU/CPU contra la sesión anterior al cambio. Los juegos se miden en FPS antes y después | `test_obs_comparar_detecta_que_empeoro`, `test_obs_metricas_del_log` |
| R3 | **Siempre reversible** | Respaldo previo a cada cambio, con el valor anterior en `bitacora.jsonl`. Hay `deshacer` en ambos tool sets y `obs revertir` | `test_obs_se_revierte_desde_el_respaldo_de_la_bitacora` y las pruebas de deshacer y bitácora |
| R4 | **Verificador estricto** | Primero valida el código (catálogo, esquema JSON/INI y rangos), después el verificador y al final el s/N. Si algo falla, no se aplica nada | `test_verificador_rechaza_y_no_se_aplica_nada`, `test_validacion_en_codigo_antes_del_verificador`, `test_confirmacion_s_n` |
| R5 | **Decir "no sé"** | Si el router no da dominio, responde `NO_SE` sin llamar al modelo. Cada `prompt_sistema` exige decir "no sé" cuando faltan datos | `test_fuera_de_dominio_dice_no_se_y_no_llama_al_modelo`, `test_modelos_por_dominio_y_no_se_en_config` |
| R6 | **OBS no se toca en vivo** | `obs.en_vivo()` lee el último registro de OBS. `configurar`, `aplicar` y `revertir` se niegan si está transmitiendo o grabando | `test_obs_no_se_toca_en_vivo` |
| R7 | **Proveedores externos sin privilegios** | Son opcionales; si fallan, se usa el local. No reciben la memoria. Su plan pasa por los mismos `validar`, verificador y s/N. Corren sin herramientas y en una carpeta temporal | `test_externo_sin_memoria_y_con_las_mismas_validaciones`, `test_externo_que_falla_sigue_con_el_local` |
| R8 | **Investigación acotada** | `dominios.tema_tecnico()` en código: si el tema no es técnico, no se busca | `test_investigacion_solo_temas_tecnicos`, `test_investiga_fuera_de_tema_no_busca` |
| R9 | **Historiales: solo lectura y filtrados** | `historiales.pares_de()` descarta turnos con credenciales detectables (`SECRETOS`) o contenido interno (`INYECCION`) y oculta correos. `historiales.limpio()` se aplica otra vez sobre cada hecho. Después revisa el verificador. Nada sale de la PC | `test_historiales_filtran_credenciales_y_correos`, `test_memoria_compartida_solo_lectura_filtrada_y_verificada` |
| R10 | **Rastreo acotado** | `vigia.log` rota por tamaño (`rastreo.log_max_kb`, `log_copias`); `sensores.db` por días (`rastreo.dias_historial`). Solo código | `test_rastreo_rota_log_por_tamano`, `test_rastreo_borra_historial_viejo_por_dias` |
| R11 | **Un modelo en VRAM** | Principal en GPU y respaldo en CPU (`num_gpu 0`). `solo_un_modelo()` libera la VRAM al terminar. El modo juego descarga la IA | Pruebas de `nucleo` y de la Vigía |

## 4. Modelos (config.json → agentes)

| Dominio | Principal (GPU) | Respaldo (CPU) | Proveedor |
|---|---|---|---|
| diagnostico | qwen3.5:9b | gemma4:12b-luna-cpu | ollama (o codex/claude/grok) |
| optimizacion | qwen3.5:9b | gemma4:12b-luna-cpu | ollama |
| diseno | qwen3.5:9b | gemma4:12b-luna-cpu | ollama |
| verificador | qwen3.5:9b | — | ollama |
| visión (`vision.modelo`) | gemma4:e4b | — | solo para replicar diseños |

El contexto es de 4096 tokens: es lo que cabe entero en 8 GB de VRAM.

## 5. Claves de config.json

- `agentes.<dominio>`: `modelo`, `respaldo`, `proveedor`, `temperatura`, `memoria`, `aprender`, `prompt_sistema`.
- `proveedores`: `timeout_s` y `codex|claude|grok` → `modelo_externo`, `ejecutable_externo`.
- `rastreo`: `dias_historial`, `log_max_kb`, `log_copias`, `procesos_por_muestra`.
- `memoria_compartida`: `activo`, `fuentes`, `max_sesiones`, `max_hechos_por_sesion`, `max_caracteres_extracto`.
- `obs.catalogo` (opcional): mismo formato que `obs.CATALOGO`.
- Sin cambios respecto a MiSistema: `windows`, `perfiles`, `acciones`, `salud`, `sensores`, `vigia`, `memoria`, `internet`, `investigaciones`, `vision`, `asistente` y `drivers`.

## 6. Pruebas

`.\.venv\Scripts\python.exe -m pytest tests -q` corre 272 pruebas sin Ollama y sin tocar la PC (usa carpetas temporales). Las del juego y las de observación en vivo las hace la propia IA (`luna prueba-auto`, `luna observa-sesion`).
