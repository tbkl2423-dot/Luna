

def test_decir_no_cancela_el_plan_sin_preguntarle_al_modelo():
    from luna import chat_agentes

    def nadie(*a, **k):
        raise AssertionError("no debía preguntarle al modelo")
    h = {"pendiente": {"peticion": "x", "firma": []}, "mensajes": []}
    for texto in ("no", "No.", "cancela", "mejor no", "no gracias"):
        assert chat_agentes.responder_luna({}, h, texto, atender=nadie, charlar=nadie) == ("Está bien, no hice nada.", None)
    assert not chat_agentes.NO.match("no me gusta el reloj, ponlo más grande")
