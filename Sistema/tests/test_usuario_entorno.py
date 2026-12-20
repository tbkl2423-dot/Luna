from luna import usuario_entorno as ue


def test_el_usuario_solo_le_habla_a_luna():
    vistos = []

    def luna(cfg, historial, texto):
        vistos.append((historial["para"], list(historial["agentes"]), texto))
        if texto == ue.FRASE:
            return "Empecé el test profundo del entorno.", None
        return "Prueba profunda del entorno de Luna 12:00:00–12:01:00.\nFallos: ninguno.", None

    texto = ue.correr({}, espera_s=20, luna=luna, dormir=lambda _s: None)
    assert vistos[0] == ("Luna", ["Luna"], ue.FRASE)
    assert all(para == "Luna" and agentes == ["Luna"] for para, agentes, _ in vistos)
    assert "Prueba profunda del entorno" in texto
    assert "Grok" not in texto and "Codex" not in texto
