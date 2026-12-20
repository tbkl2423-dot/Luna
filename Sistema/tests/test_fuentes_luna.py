from luna import extras, fuentes, memoria
from luna.extras_worker import _publica

import pytest


@pytest.mark.parametrize("texto,numeros,valida", [
    ("Temperatura [1].", [1], True),
    ("Temperatura [99].", [99], False),
    ("Temperatura [1].", [], False),
])
def test_citas_solo_admiten_pasajes_recuperados(texto, numeros, valida):
    respuesta = fuentes.Respuesta(texto=texto, fuentes=numeros)
    assert fuentes.comprobar_citas(respuesta, [("manual, p?gina 2", "El sensor registra 60 grados.")]) is valida


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://[::1]/", "file:///manual.pdf"])
def test_extraccion_rechaza_destinos_no_publicos(url):
    with pytest.raises(ValueError):
        _publica(url)


def test_memoria_por_palabras_muestra_procedencia_sin_indice(tmp_path):
    (tmp_path / "manual.md").write_text("MOONDROP usa este cable.", encoding="utf-8")
    cfg = {"memoria": {"carpeta": str(tmp_path), "max_caracteres": 1000}}
    assert "[manual.md]" in memoria._contexto_palabras("MOONDROP", cfg, con_fuentes=True)

def test_pasaje_incluye_los_datos_de_la_tabla():
    pagina = (
        "# Documentacion de Ollama\n"
        "La API de Ollama permite usar modelos en local.\n"
        "## URL base\n"
        "| API | Servidor local |\n"
        "| --- | --- |\n"
        "| Ejemplo | http://localhost:11434/api |\n"
    )
    assert "11434" in extras._pasajes(pagina, "Que puerto aparece en la URL local de Ollama?")
