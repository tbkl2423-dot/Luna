"""Letra según el género (2026-12-17): "dependiendo el género será el estilo de la letra" y "si se usan programas
como Apple Music, Spotify, el género y la letra lo tienen"."""
import json
import re
from pathlib import Path

from luna import rutas
from luna import genero

RS = rutas.MOON / "apps/shell/src/modules/luna_widgets.rs"


def test_estilo_por_genero():
    assert genero.estilo_por_genero("Hip-Hop/Rap") == "gigante"
    assert genero.estilo_por_genero("Electronic, Dance") == "repetido"
    assert genero.estilo_por_genero("Alternative Rock") == "letras"  # rock gana a alternativa (mismo orden que el .rs)
    assert genero.estilo_por_genero("R&B/Soul") == "diagonal"
    assert genero.estilo_por_genero("Lo-Fi") == "circulo"
    assert genero.estilo_por_genero("Indie") == "espejo"
    assert genero.estilo_por_genero("J-Pop") == "escalera"
    assert genero.estilo_por_genero("") is None and genero.estilo_por_genero("Polka marciana") is None


def test_mismas_palabras_que_norbanner():
    """luna_widgets.rs elige el estilo cuando el reproductor manda el género: las mismas palabras y el mismo orden."""
    rs = RS.read_text(encoding="utf-8")
    cuerpo = rs[rs.index("pub fn estilo_por_genero"):]
    cuerpo = cuerpo[:cuerpo.index("\n}\n")]
    orden = re.findall(r'Some\("(\w+)"\)', cuerpo)
    assert orden == [e for e, _ in genero.PALABRAS]
    for _, palabras in genero.PALABRAS:
        for p in palabras:
            if p != "tranquil":  # solo para la respuesta de la IA ("tranquila")
                assert f'"{p}"' in cuerpo, p


def _lugar(tmp_path, monkeypatch, cancion):
    monkeypatch.setattr(genero, "CANCION", tmp_path / "luna_cancion.txt")
    monkeypatch.setattr(genero, "GENERO", tmp_path / "luna_genero.txt")
    monkeypatch.setattr(genero, "MEMORIA", tmp_path / "generos.json")
    monkeypatch.setattr(genero, "_estado", {"hecha": None, "hilo": None})
    monkeypatch.setattr(genero.nucleo, "turno_ollama", lambda timeout=0: _Nada())
    monkeypatch.setattr(genero.nucleo, "descargar_de_vram", lambda cfg, m: None)
    (tmp_path / "luna_cancion.txt").write_text(cancion, encoding="utf-8")


class _Nada:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


CFG = {"agentes": {"optimizacion": {"modelo": "qwen"}}}


def test_genero_del_reproductor_sin_ia(tmp_path, monkeypatch):
    _lugar(tmp_path, monkeypatch, "Song\nArtista\nAlbum\nHip-Hop/Rap\n")
    preguntas = []
    genero.tick(CFG, chat=lambda *a, **k: preguntas.append(a) or "pop")
    assert (tmp_path / "luna_genero.txt").read_text(encoding="utf-8") == "Song\tArtista\tgigante"
    assert not preguntas  # Apple Music mandó el género: la IA no se usa


def test_sin_genero_pregunta_una_vez_a_la_ia(tmp_path, monkeypatch):
    _lugar(tmp_path, monkeypatch, "Black Catcher\nビッケブランカ\nBlack Catcher - Single\n\n")
    monkeypatch.setattr(genero, "catalogo", lambda *a, **k: {})  # sin internet: el catálogo no la tiene
    preguntas = []

    def chat(cfg, modelo, sistema, usuario, **k):
        preguntas.append(usuario)
        return "Pop"
    genero.tick(CFG, chat=chat)
    genero._estado["hilo"].join(5)
    assert (tmp_path / "luna_genero.txt").read_text(encoding="utf-8") == "Black Catcher\tビッケブランカ\tescalera"
    assert json.loads((tmp_path / "generos.json").read_text(encoding="utf-8")) == {"ビッケブランカ": "escalera"}
    # Otra canción del mismo artista: ya lo sabe, sin IA.
    (tmp_path / "luna_cancion.txt").write_text("Otra\nビッケブランカ\n\n\n", encoding="utf-8")
    genero.tick(CFG, chat=chat)
    assert len(preguntas) == 1
    assert (tmp_path / "luna_genero.txt").read_text(encoding="utf-8") == "Otra\tビッケブランカ\tescalera"


def test_jugando_no_carga_la_ia(tmp_path, monkeypatch):
    _lugar(tmp_path, monkeypatch, "X\nY\n\n\n")
    genero.tick(CFG, juego="Fortnite", chat=lambda *a, **k: 1 / 0)
    assert not (tmp_path / "luna_genero.txt").exists()


def test_marcas_y_parches_de_la_segunda_vuelta():
    from luna.herramientas import norbanner_update as nu
    from luna.herramientas import widgets_luna as wl
    rs = RS.read_text(encoding="utf-8")
    assert wl.MARCAS["lyrics"].decode() in rs
    assert "fn lateral(" in rs and "fn letra_genero(" in rs and "fn volumen(" in rs
    # 2026-12-17 ("acomoda bien esta parte"): el reproductor propio lleva tiempo y controles dentro; sin franja extra.
    assert wl.VOLUMEN_REPRODUCTOR == 0 and "pub fn reproductor(" in rs and "fn boton_volumen(" in rs
    textos = "".join(n for _, _, n in nu.PARCHES_MUSICA2)
    for f in ("con_volumen", "letra_genero", "fijo", "genero_del_reproductor", 'starts_with(\\"luna_\\")'
              .replace("\\", "")):
        assert f in textos, f
