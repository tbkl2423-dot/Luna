import copy

from luna import memoria, nucleo

CFG = nucleo.cargar_config()


def test_memoria_recuerda_y_encuentra(tmp_path, monkeypatch):
    # Prueba el respaldo por palabras (sin Mem0): lo que se usa si Mem0 no está disponible.
    monkeypatch.setattr(memoria, "_mem0", lambda cfg: (_ for _ in ()).throw(RuntimeError("sin Mem0 en pruebas")))
    cfg = copy.deepcopy(CFG)
    cfg["memoria"]["carpeta"] = str(tmp_path)
    assert memoria.contexto("lo que sea", cfg) == ""  # sin MEMORY.md no hay memoria
    (tmp_path / "MEMORY.md").write_text("# índice\n", encoding="utf-8")
    archivo = memoria.recordar("Mi perro se llama Chocolate", cfg)
    assert archivo.exists() and "Chocolate" in (tmp_path / "MEMORY.md").read_text(encoding="utf-8")
    assert "updated_by: Luna" in archivo.read_text(encoding="utf-8")
    t = memoria.contexto("¿cómo se llama mi perro Chocolate?", cfg)
    assert "Mi perro se llama Chocolate" in t
    assert len(t) <= cfg["memoria"]["max_caracteres"]


def test_drivers_elegir_solo_numeros_validos():
    from luna.agentes import diagnostico as drivers
    p = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
    assert drivers.elegir(p, "3, 1") == ["a", "c"]
    assert drivers.elegir(p, "0,9,x,;rm") == []  # nada fuera de la lista
    assert drivers.elegir(p, "") == []


def test_drivers_sin_pendientes_no_pregunta(monkeypatch):
    from luna.agentes import diagnostico as drivers
    drivers._escaneo.clear()
    drivers._escaneo.update({"pendientes": []})
    monkeypatch.setattr("builtins.input", lambda *a: (_ for _ in ()).throw(AssertionError("no debe preguntar")))
    assert drivers.entregar("ok", CFG, lambda: True) == "No hay drivers pendientes en Windows Update."


def test_drivers_cancelar_no_instala(monkeypatch):
    from luna.agentes import diagnostico as drivers
    drivers._escaneo.clear()
    drivers._escaneo.update({"pendientes": [{"id": "x", "titulo": "Driver X"}]})
    monkeypatch.setattr("builtins.input", lambda *a: "1")
    monkeypatch.setattr(drivers, "instalar", lambda ids: (_ for _ in ()).throw(AssertionError("no debe instalar")))
    assert drivers.entregar("ok", CFG, lambda: False) == "No se instaló nada de Windows Update."
