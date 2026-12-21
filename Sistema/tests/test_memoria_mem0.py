"""Pruebas de la memoria con Mem0 (con un Mem0 de mentira: no toca tu memoria real ni Ollama)."""
import copy
import itertools

import pytest
from pydantic import BaseModel

from luna import cadena, memoria, nucleo

CFG = nucleo.cargar_config()


class Mem0Falso:
    def __init__(self, extraer=()):
        self.datos, self.ids, self.extraer = {}, itertools.count(1), list(extraer)

    def add(self, mensajes, user_id, metadata, infer=True):
        textos = self.extraer if infer else [m["content"] for m in mensajes]
        res = []
        for t in textos:
            i = str(next(self.ids))
            self.datos[i] = {"id": i, "memory": t, "metadata": dict(metadata), "created_at": "2026-12-07"}
            res.append({"id": i, "memory": t, "event": "ADD"})
        return {"results": res}

    def delete(self, i):
        self.datos.pop(i)

    def get_all(self, filters, top_k):
        return {"results": list(self.datos.values())}

    def search(self, q, top_k, filters, threshold=0.1):
        if threshold >= 0.9:  # búsqueda de duplicados: solo el texto idéntico
            return {"results": [x for x in self.datos.values() if x["memory"] == q]}
        return {"results": [dict(x, score=0.9) for x in self.datos.values() if any(p in x["memory"] for p in q.split())][:top_k]}


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    cfg = copy.deepcopy(CFG)
    cfg["memoria"]["carpeta"] = str(tmp_path)
    (tmp_path / "MEMORY.md").write_text("- [Discos](discos.md) — reparto\n", encoding="utf-8")
    (tmp_path / "discos.md").write_text("---\nname: discos\n---\nC: Windows y juegos.\n\nD: IA y modelos.\n", encoding="utf-8")
    falso = Mem0Falso()
    monkeypatch.setattr(memoria, "_mem0", lambda c: falso)
    return cfg, falso, tmp_path


def test_sincronizar_indexa_solo_lo_cambiado(entorno):
    cfg, falso, carpeta = entorno
    memoria.sincronizar(cfg)
    assert any("[discos] C: Windows" in x["memory"] for x in falso.datos.values())
    n = len(falso.datos)
    memoria.sincronizar(cfg)                       # sin cambios: no reindexa
    assert len(falso.datos) == n
    (carpeta / "discos.md").write_text("---\nname: discos\n---\nC: solo Windows.\n", encoding="utf-8")
    memoria.sincronizar(cfg)                       # cambió: reemplaza sus trozos
    assert [x["memory"] for x in falso.datos.values()] == ["[discos] C: solo Windows."]
    (carpeta / "discos.md").unlink()
    memoria.sincronizar(cfg)                       # borrado: se quita de Mem0
    assert falso.datos == {}


def test_interrupcion_conserva_los_vectores_y_el_indice(entorno, monkeypatch):
    cfg, falso, carpeta = entorno
    memoria.sincronizar(cfg)
    indice = carpeta / "vectores" / "indice.json"
    anterior, datos = indice.read_bytes(), dict(falso.datos)
    (carpeta / "discos.md").write_text("Nota nueva.", encoding="utf-8")

    def falla(*args, **kwargs):
        raise OSError("fallo al guardar un vector")

    monkeypatch.setattr(falso, "add", falla)
    with pytest.raises(OSError, match="fallo al guardar"):
        memoria.sincronizar(cfg)
    assert indice.read_bytes() == anterior
    assert falso.datos == datos


def test_contexto_busca_en_mem0(entorno):
    cfg, falso, _ = entorno
    assert "D: IA y modelos" in memoria.contexto("modelos", cfg)


def test_aprender_borra_lo_que_rechaza_el_verificador_y_exporta(entorno, monkeypatch):
    cfg, falso, carpeta = entorno
    falso.add([{"role": "user", "content": "El usuario usa Windows"}], "usuario", {"fuente": "conversacion"}, infer=False)
    extraidos = ["El usuario prefiere barras oscuras", "La contraseña del usuario es 1234", "El usuario usa Windows"]
    respuestas = {"_Hechos": {"hechos": extraidos}, "_Revision": {"rechazar": [2], "motivo": "sensible"}}
    monkeypatch.setattr(nucleo, "chat_json", lambda cfg, modelo, msgs, esquema, **k: esquema(**respuestas[esquema.__name__]))
    assert memoria.aprender("me gustan las barras oscuras", "ok", cfg, "disenador") == ["El usuario prefiere barras oscuras"]
    assert "1234" not in str(falso.datos)
    assert [x["memory"] for x in falso.datos.values()].count("El usuario usa Windows") == 1  # duplicado: no se repite
    exportado = (carpeta / memoria.APRENDIDO).read_text(encoding="utf-8")
    assert "barras oscuras" in exportado and "1234" not in exportado
    assert memoria.APRENDIDO in (carpeta / "MEMORY.md").read_text(encoding="utf-8")
    assert "Olvidado" in memoria.olvidar("barras", cfg)
    assert "barras" not in (carpeta / memoria.APRENDIDO).read_text(encoding="utf-8")


def test_lo_aprendido_no_se_reindexa_como_md(entorno):
    cfg, falso, carpeta = entorno
    (carpeta / memoria.APRENDIDO).write_text("- algo aprendido\n", encoding="utf-8")
    memoria.sincronizar(cfg)
    assert not any("algo aprendido" in x["memory"] for x in falso.datos.values())




def test_chat_json_reintenta_con_el_error(monkeypatch):
    class Ruta(BaseModel):
        agente: str
    respuestas = iter(['{"otro": 1}', '{"agente": "tutor"}'])
    vistos = []
    monkeypatch.setattr(nucleo, "_ollama", lambda cfg, ruta, datos, timeout=None: vistos.append(datos) or {"message": {"content": next(respuestas)}})
    assert nucleo.chat_json(CFG, "m", [{"role": "user", "content": "x"}], Ruta).agente == "tutor"
    assert vistos[0]["format"]["properties"]["agente"] and "no es válido" in vistos[1]["messages"][-1]["content"]
