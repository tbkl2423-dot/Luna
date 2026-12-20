import json

from luna import letra_oido as lo


def test_clave_igual_que_rust():
    assert lo.clave_cancion("Tengo Que Colgar ", "Banda MS — Album") == "tengo que colgar\tbanda ms"


def test_mejor_entrada_prefiere_fuerte_y_cercana():
    entradas = [(9.0, 5.0), (10.25, 3.0), (10.9, 2.0), (12.0, 9.0)]
    assert lo.mejor_entrada(10.0, entradas) == 10.25
    assert lo.mejor_entrada(20.0, entradas) is None


def test_aprende_poco_a_poco_y_descarta_ruido():
    c = {"global": 0, "lineas": {}}
    assert lo.aprender(c, 10000, 300)
    assert c["lineas"]["10000"] == [300, 1]
    lo.aprender(c, 10000, 200)
    assert c["lineas"]["10000"] == [250, 2]
    assert not lo.aprender(c, 10000, 1200)  # a 950 ms de lo aprendido: ruido
    assert c["global"] == 250


def test_publica_todos_los_renglones(tmp_path, monkeypatch):
    monkeypatch.setattr(lo, "PANTALLA", tmp_path / "pantalla.json")
    memoria = {"canciones": {"a\tb": {"global": 200, "inicios": [1000, 5000], "lineas": {"1000": [300, 1]}}}}
    datos = lo.publicar(memoria, tmp_path / "x.json")
    assert datos["canciones"]["a\tb"]["lineas"] == [[1000, 300], [5000, 200]]
    assert json.loads((tmp_path / "x.json").read_text(encoding="utf-8"))["base"] == 200


def test_la_pantalla_corrida_se_suma(tmp_path, monkeypatch):
    for n in ("PANTALLA", "MEMORIA", "APRENDIDA"):
        monkeypatch.setattr(lo, n, tmp_path / f"{n}.json")
    lo.MEMORIA.write_text(json.dumps({"canciones": {"a\tb": {"global": 0, "inicios": [1000],
                                                             "lineas": {"1000": [100, 1]}}}}), encoding="utf-8")
    assert lo.registrar_pantalla(120, 10) == 60      # primera medida: a medias
    assert lo.registrar_pantalla(120, 40) > 60        # se acerca con más renglones
    datos = json.loads(lo.APRENDIDA.read_text(encoding="utf-8"))
    p = lo.pantalla_ms()
    assert datos["canciones"]["a\tb"]["lineas"] == [[1000, 100 + p]] and datos["base"] == p


def test_un_paso_aprende_del_audio(tmp_path, monkeypatch):
    voz, actual, pos = tmp_path / "voz.txt", tmp_path / "actual.json", tmp_path / "pos.json"
    monkeypatch.setattr(lo, "VOZ", voz)
    monkeypatch.setattr(lo, "ACTUAL", actual)
    monkeypatch.setattr(lo, "POSICION", pos)
    monkeypatch.setattr(lo, "APRENDIDA", tmp_path / "aprendida.json")
    monkeypatch.setattr(lo, "MEMORIA", tmp_path / "memoria.json")
    monkeypatch.setattr(lo, "PANTALLA", tmp_path / "pantalla.json")
    ancla = 1_000_000
    # la canción va en el segundo 0 en `ancla`; renglones a los 5 y 10 s; la voz entra 0.3 s tarde
    actual.write_text(json.dumps({"clave": "x\ty", "inicios": [5000, 10000], "textos": ["uno", "dos"]}),
                      encoding="utf-8")
    voz.write_text(f"{ancla + 1000} 3.0\n{ancla + 5300} 4.0\n{ancla + 10300} 4.0\n", encoding="utf-8")

    def muestra(ms):
        pos.write_text(json.dumps({"escrita": ms, "ancla": ms, "segundos": (ms - ancla) / 1000, "duracion": 200,
                                   "suena": True, "pista": ["X", "Y", "Z"]}), encoding="utf-8")
    oido = lo.Oido()
    muestra(ancla)
    oido.paso(ancla)
    muestra(ancla + 12000)
    assert oido.paso(ancla + 12000) == 2
    datos = json.loads((tmp_path / "aprendida.json").read_text(encoding="utf-8"))
    assert datos["canciones"]["x\ty"]["lineas"] == [[5000, 300], [10000, 300]]
