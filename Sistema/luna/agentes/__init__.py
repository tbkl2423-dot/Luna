"""Un solo agente por dominio, cada uno con SU tool set (nunca todas las herramientas a la vez: 4096 tokens).

  diagnostico  -> agentes/diagnostico.py (drivers y salud; lo demás del diagnóstico es código)
  optimizacion -> agentes/windows.py con herramientas.DOMINIO["optimizacion"]
  diseno       -> agentes/windows.py con herramientas.DOMINIO["diseno"]
  verificador  -> agentes/verificador.py (juzga, no escribe; mismo modelo: solo una segunda pasada)

Cada agente define:
  atajo(peticion, cfg, confirmar, dominio) -> respuesta con código, o None para usar el modelo
  prompt(peticion, cfg, correccion, dominio) -> texto para el modelo (local o proveedor externo)
  validar(respuesta, cfg) -> None o el motivo del rechazo (código, antes del verificador)
  nota_verificador(cfg) -> datos reales para que el verificador juzgue
  entregar(respuesta, cfg, confirmar) -> aplica, con confirmación s/N
"""
from . import diagnostico, windows

AGENTES = {
    "diagnostico": diagnostico,
    "optimizacion": windows,
    "diseno": windows,
}
