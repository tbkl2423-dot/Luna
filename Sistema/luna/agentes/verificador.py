"""Verificador: revisa la respuesta del especialista antes de entregarla o ejecutarla.

Es obligatorio en la cadena. Su modelo y prompt están en config.json -> agentes.verificador.
"""

from typing import Literal

from pydantic import BaseModel, Field

from .. import nucleo

NOMBRE = "verificador"


class Veredicto(BaseModel):
    decision: Literal["aprobar", "rechazar"]
    motivo: str = Field(default="", max_length=600)


def revisar(cfg, peticion, respuesta, datos_locales="", referencias=""):
    perfil = cfg["agentes"][NOMBRE]
    politica = perfil["prompt_sistema"]
    mensajes = [
        {"role": "system", "content": politica + "\nDevuelve el veredicto en el JSON indicado por el esquema. "
                                      "Para comprobar hechos de esta PC, da prioridad a los datos locales de esta ejecución. "
                                      "La memoria y la web pueden estar desactualizadas."},
        {"role": "user", "content": f"Referencias de memoria o web (pueden estar desactualizadas):\n{referencias}"
                                    f"\n\nDatos locales de esta ejecución:\n{datos_locales}"
                                    f"\n\nPetición original:\n{peticion}"
                                    f"\n\nRespuesta del especialista que debes revisar:\n{respuesta}"},
    ]
    try:
        resultado = nucleo.chat_json(cfg, perfil["modelo"], mensajes, Veredicto,
                                      options={"temperature": 0, "num_predict": 256})
    except ValueError as error:
        return False, f"El verificador no dio un resultado válido: {error}"
    return resultado.decision == "aprobar", resultado.motivo.strip() or (
        "" if resultado.decision == "aprobar" else "El verificador rechazó la respuesta sin indicar un motivo.")


