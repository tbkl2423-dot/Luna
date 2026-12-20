"""`ia optimiza fortnite` (2026-12-09): el código valida lo que propone la IA y aplica sobre el .ini."""
from luna import optimizar_juego as o

INI = """[/Script/FortniteGame.FortGameUserSettings]
FrameRateLimit=0.000000
bUseDynamicResolution=True
[ScalabilityGroups]
sg.ShadowQuality=0
sg.TextureQuality=3
[D3DRHIPreference]
bUseGPUCrashDebugging=True
"""


def _op(*cambios):
    return {"cambios": [{"clave": k, "valor": v, "motivo": "m"} for k, v in cambios]}


def test_valida_claves_valores_y_agrega_crash_debugging(tmp_path):
    f = tmp_path / "g.ini"
    f.write_text(INI, encoding="utf-8")
    act = o.leer_ini(f)
    cambios, descartes = o.validar(_op(("FrameRateLimit", "160"), ("sg.ShadowQuality", "9"), ("Inventada", "1"),
                                       ("sg.TextureQuality", "3")), act)
    assert "FrameRateLimit" not in cambios  # el usuario pidió FPS ilimitados en todos los modos
    assert "sg.TextureQuality" not in cambios  # igual que ahora
    assert len(descartes) == 3
    assert cambios["bUseGPUCrashDebugging"][0] == "False"  # el código lo agrega aunque la IA no lo diga


def test_rendimiento_no_sube_calidad(tmp_path):
    f = tmp_path / "g.ini"
    f.write_text(INI, encoding="utf-8")
    act = o.leer_ini(f)
    cambios, descartes = o.validar(_op(("sg.ShadowQuality", "2"), ("sg.FoliageQuality", "1")), act, "Rendimiento")
    assert "sg.ShadowQuality" not in cambios and "subía" in descartes[0]
    assert "sg.ShadowQuality" in o.validar(_op(("sg.ShadowQuality", "2"),), act, "Calidad")[0]


def test_gi_y_reflejos_tambien_cambian_la_copia_de_fortnite(tmp_path):
    ini = tmp_path / "GameUserSettings.ini"
    ini.write_text("DesiredGlobalIlluminationQuality=0\nDesiredReflectionQuality=0\n"
                   "PreNaniteGlobalIlluminationQuality=0\nPreNaniteReflectionQuality=0\n"
                   "sg.GlobalIlluminationQuality=0\nsg.ReflectionQuality=0\n", encoding="utf-8")
    o.aplicar({"sg.GlobalIlluminationQuality": ("1", "m"), "sg.ReflectionQuality": ("2", "m")}, ini)
    leido = o.leer_ini(ini)
    assert leido["DesiredGlobalIlluminationQuality"] == leido["PreNaniteGlobalIlluminationQuality"] == "1"
    assert leido["DesiredReflectionQuality"] == leido["PreNaniteReflectionQuality"] == "2"


def test_calidad_parte_de_equilibrado_y_no_baja_nada():
    base = {"sg.EffectsQuality": "0", "sg.ShadowQuality": "0", "sg.PostProcessQuality": "0"}
    validos = [("Rendimiento", {}),
               ("Equilibrado", {"sg.EffectsQuality": ("2", "m"), "sg.PostProcessQuality": ("1", "m")}),
               ("Calidad", {"sg.ShadowQuality": ("2", "m"), "sg.PostProcessQuality": ("0", "m")})]
    obj = o.objetivo_plan(base, validos, 2)
    assert obj["sg.EffectsQuality"][0] == "2"  # lo de Equilibrado se queda
    assert obj["sg.ShadowQuality"][0] == "2"  # lo de Calidad se suma
    assert obj["sg.PostProcessQuality"][0] == "1"  # Calidad no lo baja
    assert o.objetivo_plan(base, validos, 1)["sg.ShadowQuality"][0] == "0"


def test_aplica_y_respalda(tmp_path):
    f = tmp_path / "GameUserSettings.ini"
    f.write_text(INI, encoding="utf-8")
    respaldo = o.aplicar({"FrameRateLimit": ("160", ""), "sg.ShadowQuality": ("2", "")}, f)
    nuevo = o.leer_ini(f)
    assert nuevo["FrameRateLimit"] == "160.000000" and nuevo["sg.ShadowQuality"] == "2"
    assert respaldo.read_text(encoding="utf-8") == INI


def test_cinco_perfiles_reglas_y_escalon(monkeypatch):
    punto = {k: "3" for k in o.GRAFICOS_SG} | {"sg.ResolutionQuality": "100", "LatencyTweak2": "1", "bUseNanite": "False"}
    monkeypatch.setattr(o, "partidas_medidas", lambda cfg: {"x-equilibrado_ia": {"medicion": {}, "config": punto}})
    v = lambda **kw: [{"clave": k.replace("_", "."), "valor": x} for k, x in kw.items()]
    ia = {"lectura": "l", "recomendaciones": [], "planes": [
        {"nombre": "R", "valores": v(sg_ShadowQuality="2", bUseNanite="True"), "por_que": "p", "que_esperar": "q", "escalado": "DLAA", "por_que_escalado": "e"},
        {"nombre": "E", "valores": v(sg_ShadowQuality="1"), "por_que": "p", "que_esperar": "q", "escalado": "DLAA", "por_que_escalado": "e"},
        {"nombre": "C", "valores": v(sg_ShadowQuality="0", bUseNanite="True"), "por_que": "p", "que_esperar": "q", "escalado": "DLAA", "por_que_escalado": "e"}]}
    monkeypatch.setattr(o, "_plan_ia_v4", lambda cfg, p, hz, eq=None: ia)
    monkeypatch.setattr(o, "equipo", lambda: {"tipo_tarjeta": "nvidia_rtx"})
    monkeypatch.setattr(o, "guardar_experiencias", lambda *a: None)
    d = o.armar_planes({}, 165, avisar=lambda *_: None)["planes"]
    assert list(d) == list(o.PERFILES)
    assert all(d["Máximo rendimiento"]["config"][k] == "0" for k in o.GRAFICOS_SG)
    assert d["Competitivo"]["config"]["sg.ResolutionQuality"] == "100" and d["Competitivo"]["config"]["LatencyTweak2"] == "2"
    assert d["Rendimiento"]["config"]["sg.ShadowQuality"] == "1"  # no pasa a Equilibrado
    assert d["Rendimiento"]["config"]["bUseNanite"] == "False"  # Nanite solo en Calidad
    assert d["Calidad"]["config"]["sg.ShadowQuality"] == "2" and d["Calidad"]["config"]["bUseNanite"] == "True"
    assert all(p["config"]["FrameRateLimit"] == "0" for p in d.values())
    assert "FortAntiAliasingMethod" not in o.MAXIMO and "FortAntiAliasingMethod" not in o.COMPETITIVO  # sin DLSS
    assert d["Calidad"]["escalado"] == "DLAA" and d["Competitivo"]["escalado"].startswith("ninguno")


def test_modo_rendimiento_de_epic_se_pone_y_se_quita(tmp_path):
    ini = tmp_path / "GameUserSettings.ini"
    ini.write_text("[ScalabilityGroups]\nsg.ShadowQuality=2\n[D3DRHIPreference]\nbUseGPUCrashDebugging=False\n",
                   encoding="utf-8")
    o.aplicar({k: (v, "") for k, v in o.MODO_RENDIMIENTO.items()}, ini)
    assert o.leer_ini(ini)["PreferredFeatureLevel"] == "es31" and o.leer_ini(ini)["PreferredRHI"] == "dx12"
    o.aplicar({k: (v, "") for k, v in o.MODO_NORMAL.items()}, ini)
    assert "PreferredFeatureLevel" not in o.leer_ini(ini) and "bUseGPUCrashDebugging=False" in ini.read_text()


def test_sin_rtx_no_hay_dlss(monkeypatch):
    assert "DLAA" not in o.escalados_posibles("amd") and "TSR" in o.escalados_posibles("integrada")
    assert "XeSS" in o.escalados_posibles("intel_arc") and "DLAA" in o.escalados_posibles("nvidia_rtx")

def test_experiencias_de_otras_pc(tmp_path, monkeypatch):
    monkeypatch.setattr(o.sensores, "carpeta", lambda cfg: tmp_path)
    med = {"fps_promedio": 90, "fps_1pc_bajo": 30, "gpu_uso_pct_prom": 99, "tirones_50ms_por_min": 3}
    o.guardar_experiencias({}, {"x-maximo_ia": {"config": {}, "medicion": med}}, {"cpu": "i3", "tarjetas": ["UHD"]})
    o.guardar_experiencias({}, {"x-maximo_ia": {"config": {}, "medicion": med}}, {"cpu": "i3", "tarjetas": ["UHD"]})
    assert len((tmp_path / "fortnite" / o.EXPERIENCIAS).read_text(encoding="utf-8").splitlines()) == 1  # sin repetir
    assert o.experiencias_de_otras_pc({}, {"cpu": "i3", "tarjetas": ["UHD"]}) == []  # la misma PC no cuenta
    assert o.experiencias_de_otras_pc({}, {"cpu": "Ryzen", "tarjetas": ["RTX"]})[0]["fps"] == 90

def test_aviso_daltonico_por_perfil():
    assert "Protanope" in o.aviso_daltonico("Competitivo", {"modo_daltonico": "Off (normal)"})
    assert o.aviso_daltonico("Competitivo", {"modo_daltonico": "Protanope", "intensidad_daltonico": 7.0}) == ""
    assert "Apagado" in o.aviso_daltonico("Calidad", {"modo_daltonico": "Protanope"})
    assert o.aviso_daltonico("Máximo rendimiento", {"modo_daltonico": "Protanope"}) == ""


def test_dlaa_comprobado_se_aplica_lo_demas_no():
    assert o.escalado_a_ini("DLAA") == {"FortAntiAliasingMethod": "DLSS", "DLSSQuality": "5"}
    assert o.escalado_a_ini("DLSS Calidad") == {}


def test_volumenes_se_leen_y_escriben(tmp_path):
    ini = tmp_path / "g.ini"
    ini.write_text('[x]\nUserMixCurrentValues=(BusName="CB_Slider_Music",Volume=0.250000)\n'
                   'UserMixCurrentValues=(BusName="CB_Slider_SFX",Volume=0.500000)\n', encoding="utf-8")
    o.aplicar({"Vol.Musica": ("0.00", "t"), "Vol.Efectos": ("1.00", "t")}, ini)
    leido = o.leer_ini(ini)
    assert o._normal("Vol.Musica", leido["Vol.Musica"]) == "0.00" and leido["Vol.Efectos"] == "1.000000"


def test_aviso_audio_solo_lo_que_falta():
    ya = dict(o.AUDIO["Competitivo"])
    assert o.aviso_audio("Competitivo", ya) == ""
    ya["CB_Slider_Music"] = 40
    assert o.aviso_audio("Competitivo", ya) == "En Fortnite > Audio pon: Música 0 (tienes 40)."
    assert o.aviso_audio("Máximo rendimiento", {}) == ""


def test_campana_avanza_y_termina_con_informe(tmp_path, monkeypatch):
    import json
    from luna import prueba_fortnite as p
    monkeypatch.setattr(p, "_campana", lambda cfg: tmp_path / "campana.json")
    monkeypatch.setattr(p, "_notificar", lambda *a: None)
    monkeypatch.setattr(p, "preparar", lambda nombre, cfg=None, **kwargs: f"Prueba de {nombre} lista")
    monkeypatch.setattr(p, "informe_campana", lambda cfg, hechos, capturas, objetivo, **kwargs: "# x\n\nlisto " + ",".join(hechos))
    monkeypatch.setattr(o, "_abierto", lambda: False)
    monkeypatch.setattr("time.sleep", lambda s: None)
    archivo = tmp_path / "campana.json"
    archivo.write_text(json.dumps({"inicio": "test", "cola": ["A", "B"], "hechos": [],
                                   "capturas": {}, "objetivo": "competitivo"}), encoding="utf-8")
    p.seguir_campana({}, "A", "anterior", "obsoleta")
    assert json.loads(archivo.read_text())["cola"] == ["A", "B"]
    p.seguir_campana({}, "A", "test", "captura-a")
    siguiente = json.loads(archivo.read_text())
    assert siguiente["cola"] == ["B"] and siguiente["capturas"] == {"A": "captura-a"}
    p.seguir_campana({}, "B", "test", "captura-b")
    assert not (tmp_path / "campana.json").exists()


def test_pendiente_solo_para_su_juego(tmp_path, monkeypatch):
    import json
    from luna import prueba_fortnite as p
    monkeypatch.setattr(p, "_pendiente", lambda cfg: tmp_path / "pend.json")
    (tmp_path / "pend.json").write_text(json.dumps({"perfil": "x", "juego": "roblox"}), encoding="utf-8")
    assert p.lanzar_si_pendiente({}, "FortniteClient-Win64-Shipping.exe") is False



def test_pendiente_se_reclama_solo_una_vez(tmp_path, monkeypatch):
    from luna import prueba_fortnite as p

    monkeypatch.setattr(p, "_pendiente", lambda cfg: tmp_path / "pendiente.json")
    prueba = {"perfil": "Competitivo"}
    p._guardar_pendiente({}, prueba)
    assert p._tomar_pendiente({}) == prueba
    assert p._tomar_pendiente({}) is None
    assert not p.lanzar_si_pendiente({}, "FortniteClient-Win64-Shipping.exe")


def test_recomendacion_segun_el_uso():
    from luna.prueba_fortnite import elegir_recomendacion

    filas = [
        ("Competitivo", {"fps_1pc_bajo": 126, "fps_promedio": 192, "tirones_25ms_por_min": 0}),
        ("Máximo rendimiento", {"fps_1pc_bajo": 110, "fps_promedio": 240, "tirones_25ms_por_min": 3}),
        ("Equilibrado", {"fps_1pc_bajo": 90, "fps_promedio": 139, "tirones_25ms_por_min": 0}),
        ("Calidad", {"fps_1pc_bajo": 64, "fps_promedio": 92, "tirones_25ms_por_min": 1}),
    ]
    assert elegir_recomendacion(filas, "competitivo", 165)[0] == "Competitivo"
    assert elegir_recomendacion(filas, "entretenimiento", 165)[0] == "Calidad"
    filas[-1][1]["fps_1pc_bajo"] = 44
    assert elegir_recomendacion(filas, "entretenimiento", 165)[0] == "Equilibrado"



def test_calibracion_roblox_prepara_y_guarda_ajustes_del_juego(tmp_path, monkeypatch):
    import json
    from luna import optimizar_roblox as rb, prueba_fortnite as p

    cfg = {"sensores": {"carpeta": str(tmp_path)}}
    cambios = []
    monkeypatch.setattr(rb, "abierto", lambda: False)
    monkeypatch.setattr(rb, "leer", lambda: {"MouseSensitivity": "1", "MasterVolume": "0.7"})
    monkeypatch.setattr(rb, "aplicar", lambda ajustes: (cambios.append(ajustes), True))
    monkeypatch.setattr(o, "hz_pantalla", lambda: 165)
    mensaje = p.preparar_campana(cfg, objetivo="entretenimiento", juego="roblox")
    assert "Roblox" in mensaje
    pendiente = p._tomar_pendiente(cfg)
    assert pendiente["juego"] == "roblox" and pendiente["perfil"] == "Equilibrado"
    assert cambios == [{"SavedQualityLevel": 6, "GraphicsQualityLevel": 6, "FramerateCap": 0,
                        "MouseSensitivity": "1", "MasterVolume": "0.7"}]
    carpeta = tmp_path / "partidas"
    carpeta.mkdir()
    (carpeta / "captura-a-calibracion.json").write_text(json.dumps({
        "medicion": {"fps_promedio": 116, "fps_1pc_bajo": 74, "minutos_al_frente": 10},
        "config": cambios[0],
    }), encoding="utf-8")
    informe = p.informe_campana(cfg, ["Equilibrado"], {"Equilibrado": "captura-a"}, "entretenimiento", juego="roblox")
    assert "Para entretenimiento: Equilibrado" in informe
    recomendacion = tmp_path / "fortnite" / "recomendacion-calibrada-roblox.json"
    assert json.loads(recomendacion.read_text(encoding="utf-8"))["recomendaciones"]["entretenimiento"]["config"] == cambios[0]


def test_calibracion_roblox_reintenta_el_mismo_perfil_sin_captura(tmp_path, monkeypatch):
    import json
    from luna import optimizar_roblox as rb, prueba_fortnite as p

    cfg = {"sensores": {"carpeta": str(tmp_path)}}
    archivo = p._campana(cfg)
    archivo.parent.mkdir()
    estado = {"cola": ["Competitivo", "Rendimiento"], "hechos": [], "capturas": {},
              "inicio": "ronda", "juego": "roblox"}
    archivo.write_text(json.dumps(estado), encoding="utf-8")
    monkeypatch.setattr(rb, "abierto", lambda: False)
    monkeypatch.setattr(p, "_notificar", lambda *args: None)
    monkeypatch.setattr("time.sleep", lambda _: None)
    perfiles = []

    def preparar(perfil, cfg, *, campana):
        perfiles.append((perfil, campana))
        return "Prueba de Roblox lista"

    monkeypatch.setattr(p, "_preparar_perfil_roblox", preparar)
    p.seguir_campana(cfg, "Competitivo", "ronda", None)
    assert perfiles == [("Competitivo", "ronda")]
    assert json.loads(archivo.read_text(encoding="utf-8")) == estado


def test_resumen_muestra_resultados_y_errores_sin_llamar_al_modelo(monkeypatch):
    from luna import nucleo, optimizar

    def no_llamar(*args, **kwargs):
        raise AssertionError("El resumen debe salir de los resultados de cada paso")

    monkeypatch.setattr(nucleo, "chat_json", no_llamar)
    resultados = ["Ajustes de juego: NO se aplicaron", "Archivos: No borré nada.",
                  "Programas: falló: RuntimeError: modelo ocupado"]
    salida = optimizar.resumen({}, resultados)
    assert all(resultado in salida for resultado in resultados)
