"""La lista de lo que viene en Apple Music y su estilo de letra (2026-12-17)."""
from luna import fila_musica as f, genero


def test_canciones_de_lista():
    items = [["Black Catcher", "ビッケブランカ", "Black Catcher - Single", "3:15"],
             ["TELL ME", "Explícito", "Cloud Pham", "TELL ME - Single", "3:09"],
             ["Canción", "Artista"]]
    assert f.canciones_de_lista(items)[:2] == [("Black Catcher", "ビッケブランカ", "Black Catcher - Single", "3:15"),
                                               ("TELL ME", "Cloud Pham", "TELL ME - Single", "3:09")]


def test_siguientes():
    lista = [(str(i), "a", "", "") for i in range(12)]
    assert [c[0] for c in f.siguientes(lista, "3", 3)] == ["4", "5", "6"]
    assert [c[0] for c in f.siguientes(lista, "no está", 2)] == ["0", "1"]


def test_tick_escribe_y_pregunta_por_los_nuevos(tmp_path, monkeypatch):
    monkeypatch.setattr(f, "FILA", tmp_path / "fila.txt")
    monkeypatch.setattr(genero, "MEMORIA", tmp_path / "generos.json")
    monkeypatch.setattr(genero, "CATALOGO", tmp_path / "catalogo.json")
    monkeypatch.setattr(genero, "leer_cancion", lambda ruta=None: ("Uno", "A", "", ""))
    genero.recordar("Metallica", "letras")
    lista = [("Uno", "A", "", "1:00"), ("Enter Sandman", "Metallica", "Metallica", "5:32"),
             ("Herbalist", "Alborosie — Soul Pirate", "", "3:11")]
    preguntas = []

    def chat(cfg, modelo, sistema, usuario, **k):
        preguntas.append(usuario)
        return "pop"

    import contextlib
    monkeypatch.setattr(f.nucleo, "turno_ollama", lambda timeout=0: contextlib.nullcontext())
    monkeypatch.setattr(f.nucleo, "descargar_de_vram", lambda *a: None)
    f._estado.update(ultima=0.0, hilo=None, escrito=None)
    cfg = {"agentes": {"optimizacion": {"modelo": "x"}}}
    f.tick(cfg, None, lambda t: None, chat, leer=lambda: lista, ahora=lambda: 1000.0, bajar=None)
    f._estado["hilo"].join(5)
    assert len(preguntas) == 1 and "Alborosie" in preguntas[0]
    assert f.FILA.read_text(encoding="utf-8").split("\n") == ["Enter Sandman\tMetallica\tletras\t",
                                                              "Herbalist\tAlborosie\tescalera\t"]
    f.tick(cfg, None, lambda t: None, chat, leer=lambda: lista, ahora=lambda: 1005.0, bajar=None)  # antes de 20 s: nada
    assert f._estado["hilo"] is None or not f._estado["hilo"].is_alive()


def test_boton_de_lista_en_norbanner():
    from luna.herramientas import widgets_luna as wl
    from pathlib import Path
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "luna_fila.txt" in rs and "Accion::Fila" in rs and wl.MARCAS["lyrics"].decode() in rs


def test_catalogo_da_genero_y_portada(tmp_path):
    """El catálogo de Apple da el género real y la portada; se guarda y no se vuelve a preguntar."""
    import json as _json
    pedidos = []

    def bajar(url):
        pedidos.append(url)
        if "search" in url:
            return _json.dumps({"results": [{"primaryGenreName": "Reggae",
                                             "artworkUrl100": "https://x/100x100bb.jpg"}]}).encode()
        return b"jpg"

    info = genero.catalogo("Herbalist", "Alborosie", bajar=bajar, ruta=tmp_path / "c.json", portadas=tmp_path / "p")
    assert info["genero"] == "Reggae" and info["portada"].endswith(".jpg")
    assert "300x300bb" in pedidos[1] and genero.estilo_por_genero("Reggae") == "circulo"
    genero.catalogo("Herbalist", "Alborosie", bajar=bajar, ruta=tmp_path / "c.json", portadas=tmp_path / "p")
    assert len(pedidos) == 2  # guardado


def test_lista_salta_gira_y_tapa_la_letra():
    from luna.herramientas import widgets_luna as wl
    from pathlib import Path
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "VK_MEDIA_NEXT_TRACK" in rs and "Accion::Girar" in rs and "ui.p.clip(panel)" in rs
    assert "if lista_abierta()" in rs and '"reggae"' in rs


def test_portadas_del_historial(tmp_path, monkeypatch):
    import json
    from luna import fila_musica, genero
    h = tmp_path / "luna_historial_musica.json"
    h.write_text(json.dumps([{"title": "Schakal", "artist": "Lacrimosa", "portada": ""},
                             {"title": "Ya", "artist": "B", "portada": "x.jpg"}]), encoding="utf-8")
    pedidas = []
    monkeypatch.setattr(genero, "catalogo", lambda t, a, bajar=None: pedidas.append((t, a)) or {"portada": "p.jpg"})
    assert fila_musica.portadas_historial(bajar=object(), ruta=h) == 1
    assert pedidas == [("Schakal", "Lacrimosa")]



def test_reproduccion_apple_identifica_sesion_y_grabacion(tmp_path, monkeypatch):
    ruta = tmp_path / "luna_cancion.txt"
    monkeypatch.setattr(genero, "CANCION", ruta)
    ruta.write_text("Tres\nA\nDisco\n\nBrave\n", encoding="utf-8")
    assert genero.leer_reproduccion_apple() is None
    ruta.write_text("Tres\nA\nDisco\n\nAppleInc.AppleMusicWin_nzyj5cx40ttqa!App\n", encoding="utf-8")
    assert genero.leer_reproduccion_apple() == ("Tres", "A", "Disco", "")


def test_luna_reconoce_desfase_de_letra():
    from luna import diagnostico_musica, dominios
    peticion = "Hay desface en las letras de las canciones"
    assert diagnostico_musica.corresponde(peticion)
    assert dominios.clasificar(peticion) == "diseno"
