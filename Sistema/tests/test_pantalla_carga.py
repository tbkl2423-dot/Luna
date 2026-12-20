from PIL import Image

from luna.pantalla_carga import FASES, ICONO, fase_lunar, imagen_lunar


def test_las_fases_siguen_el_avance_de_la_instalacion():
    fases = [fase_lunar(pct) for pct in range(101)]
    assert fases == sorted(fases)
    assert fases[0] == 0 and fases[99] == FASES - 1 and fases[100] == FASES


def test_cada_fase_ilumina_mas_de_la_misma_luna():
    with Image.open(ICONO) as icono:
        imagenes = [imagen_lunar(icono, fase) for fase in range(FASES + 1)]
    assert imagenes[0].getbbox() is None
    assert all(imagen.getbbox() == imagenes[-1].getbbox() for imagen in imagenes[1:])
    iluminados = [sum(r > 110 and a > 100 for r, _, _, a in imagen.get_flattened_data())
                  for imagen in imagenes]
    assert all(antes < despues for antes, despues in zip(iluminados, iluminados[1:]))
