"""Proveedores EXTERNOS opcionales (Codex, Claude Code, Grok Build) para un dominio: `luna equipo usar <dominio> <p>`.

Ollama (local) es lo predeterminado y lo único obligatorio. Si el externo falla, no está instalado o tarda más de
`proveedores.timeout_s`, esto devuelve None y Luna sigue con el modelo local. Se lanzan sin herramientas, sin
memoria y en carpeta temporal (solo proponen texto/JSON). Lo que propongan pasa por EXACTAMENTE lo mismo que lo
local (cadena._atender): catálogo cerrado, verificador y confirmación s/N."""
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


PROVEEDORES = ("ollama", "codex", "claude", "grok")


def consultar(perfil, peticion, sistema, esquema, rol="programador"):
    """Devuelve una propuesta externa o None para continuar con Ollama."""
    proveedor = perfil.get("proveedor", "ollama")
    if proveedor == "ollama":
        return None
    if proveedor not in PROVEEDORES:
        raise ValueError("El proveedor debe ser ollama, codex, claude o grok.")

    opciones = perfil.get("proveedores", {}).get(proveedor, perfil)
    modelo = opciones.get("modelo_externo")
    try:
        comando = _comando(proveedor, opciones.get("ejecutable_externo"))
        if modelo:
            comando += ["--model", modelo]
        with tempfile.TemporaryDirectory(prefix="luna-codigo-") as carpeta:
            schema = {**esquema.model_json_schema(), "additionalProperties": False}
            esquema_json = json.dumps(schema, ensure_ascii=False)
            prompt = f"{sistema}\n\nPeticion del usuario:\n{peticion}"
            if proveedor == "grok":
                comando += ["-p", f"{prompt}\nDevuelve solo JSON con este esquema:\n{esquema_json}"]
                prompt = ""
            elif proveedor == "codex":
                ruta = Path(carpeta) / "respuesta.json"
                ruta.write_text(esquema_json, encoding="utf-8")
                comando += ["--output-schema", str(ruta), "-"]
            else:
                comando += ["--json-schema", esquema_json]
            print(f"  [{rol}] consulta a {proveedor}.")
            resultado = subprocess.run(
                comando,
                cwd=carpeta,
                input=prompt,
                capture_output=True,
                encoding="utf-8",
                timeout=perfil.get("timeout_externo_s", 120),
            )
        if resultado.returncode:
            raise RuntimeError(f"salida {resultado.returncode}")
        if proveedor == "claude":
            salida = json.loads(resultado.stdout)["structured_output"]
            return esquema.model_validate(salida)
        texto = resultado.stdout.strip()
        if proveedor == "grok" and (bloque := re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", texto, re.S | re.I)):
            texto = bloque[1]
        return esquema.model_validate_json(texto)
    except (OSError, subprocess.TimeoutExpired, RuntimeError, ValueError, KeyError) as error:
        print(f"  [{rol}] {proveedor} no entregó una propuesta válida ({type(error).__name__}). Sigo con el modelo local.")
        return None


def _comando(proveedor, ejecutable):
    if proveedor == "claude":
        return [ejecutable or "claude", "--setting-sources", "", "-p", "--tools", "", "--strict-mcp-config",
                "--no-session-persistence", "--output-format", "json"]

    if proveedor == "grok":
        local = Path.home() / ".grok" / "bin" / "grok.exe"
        ruta = ejecutable or shutil.which("grok") or (str(local) if local.is_file() else None)
        if not ruta:
            raise FileNotFoundError("Grok Build")
        comando = [ruta, "--no-auto-update", "--no-memory", "--sandbox", "enabled", "--output-format", "plain"]
        for herramienta in ("Bash", "Edit", "Write", "MCPTool", "Read", "Grep", "WebFetch", "WebSearch"):
            comando += ["--deny", herramienta]
        return comando

    ruta = ejecutable or shutil.which("codex.exe") or shutil.which("codex")
    if not ruta:
        raise FileNotFoundError("Codex CLI")
    comando = [ruta]
    if Path(ruta).suffix.lower() in (".cmd", ".bat"):
        # En Windows, npm instala un lanzador .cmd. Invoca su entrada JS sin shell.
        entrada = Path(ruta).parent / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
        if not entrada.is_file():
            raise FileNotFoundError("Usa la ruta de codex.exe en ejecutable_externo.")
        comando = ["node", str(entrada)]
    return comando + ["-s", "read-only", "-a", "never", "exec", "--skip-git-repo-check",
                      "--ephemeral", "--ignore-user-config", "--ignore-rules"]
