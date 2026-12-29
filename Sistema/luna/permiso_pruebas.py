"""Permiso para encender micrófono, cámara o bocinas, y resumen de las pruebas. Lo escribió Luna (Ollama), 2026-12-27."""
PRIVADAS = ("sonido", "microfono", "camara")


def permitidas(piezas, preguntar):
    """Filtra piezas privadas según respuesta de preguntar."""
    unicas = tuple(dict.fromkeys(piezas))
    privadas = [p for p in unicas if p in PRIVADAS]
    
    if not privadas or len(unicas) == len(privadas):
        return unicas
    
    texto = " o ".join(privadas)
    if preguntar(texto):
        return unicas
    else:
        return tuple(p for p in unicas if p not in PRIVADAS)


def resumen(resultados, nombres):
    """Genera un resumen de estado basado en los resultados de pruebas."""
    funciona = []
    fallos = []
    
    for clave, datos in resultados.items():
        nombre = nombres.get(clave, clave)
        estado = datos.get("ok")
        texto = datos.get("texto", "")
        
        if estado is True:
            funciona.append(nombre)
        elif estado is False:
            fallos.append(f"- {nombre}: FALLA. {texto[:160]}")
        elif estado is None:
            fallos.append(f"- {nombre}: NO LO SÉ. {texto[:160]}")
    
    if funciona:
        return "FUNCIONA: " + ", ".join(funciona) + "\n" + "\n".join(fallos)
    else:
        return "\n".join(fallos)
