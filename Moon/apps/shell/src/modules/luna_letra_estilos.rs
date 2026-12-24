//! Composiciones de letra para el vinilo. Solo dibuja palabras cuyo tiempo ya llegó.
use super::{brillante, ease, LineaCantada, PerfilMusical};
use crate::{render::paint::{Painter, TextStyle}, ui::Ui};
use moon_core::geom::Rect;
use moon_theme::Color;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Disposicion { Renglones, Bloque, Escalera, Arco, Orbita, PrimerPlano, Cinta, Columnas }

#[derive(Clone, Copy)]
enum Acabado {
    Papel, Marca, Luz, Relieve, Contorno, Eco, Tinta, Prisma, Terminal, Espejo, Surco, Bisel,
    Cartel, Pliegue, Tunel, Fanzine, Pegatina, Revista,
}

#[derive(Clone, Copy)]
enum Entrada { Elevar, Lateral, Golpe, Expandir, Caer, Inclinar, Flotar }

#[derive(Clone, Copy)]
struct Estilo {
    nombre: &'static str,
    disposicion: Disposicion,
    acabado: Acabado,
    entrada: Entrada,
    fuente: &'static str,
    peso: f32,
    altas: bool,
}

use Acabado::*;
use Disposicion::*;
use Entrada::*;

const fn estilo(nombre: &'static str, disposicion: Disposicion, acabado: Acabado, entrada: Entrada,
    fuente: &'static str, peso: f32, altas: bool) -> Estilo {
    Estilo { nombre, disposicion, acabado, entrada, fuente, peso, altas }
}

const ESTILOS: [Estilo; 30] = [
    estilo("Editorial", Renglones, Papel, Elevar, "Georgia", 700.0, false),
    estilo("Cinta", Cinta, Marca, Lateral, "Segoe UI", 750.0, false),
    estilo("Neón", Bloque, Luz, Golpe, "Bahnschrift", 760.0, true),
    estilo("Capitular", PrimerPlano, Papel, Expandir, "Georgia", 700.0, false),
    estilo("Arco", Arco, Surco, Flotar, "Georgia", 650.0, false),
    estilo("Órbita", Orbita, Contorno, Inclinar, "Segoe UI", 750.0, true),
    estilo("Estrofa", Renglones, Surco, Flotar, "Cambria", 550.0, false),
    estilo("Tinta", Columnas, Tinta, Elevar, "Segoe Script", 700.0, false),
    estilo("Aparador", Bloque, Relieve, Inclinar, "Impact", 700.0, true),
    estilo("Eco", PrimerPlano, Eco, Golpe, "Bahnschrift", 800.0, true),
    estilo("Bloques", Bloque, Marca, Caer, "Impact", 750.0, true),
    estilo("Contratiempo", PrimerPlano, Bisel, Golpe, "Impact", 800.0, true),
    estilo("Persiana", Cinta, Surco, Expandir, "Bahnschrift", 700.0, true),
    estilo("Terminal", Columnas, Terminal, Lateral, "Consolas", 700.0, false),
    estilo("Rótulo", Escalera, Relieve, Caer, "Bahnschrift", 850.0, true),
    estilo("Recorte", Escalera, Tinta, Inclinar, "Georgia", 750.0, false),
    estilo("Contorno", Bloque, Contorno, Expandir, "Bahnschrift", 850.0, true),
    estilo("Reflejo", Renglones, Espejo, Flotar, "Cambria", 700.0, false),
    estilo("Cristal", Escalera, Prisma, Expandir, "Trebuchet MS", 700.0, false),
    estilo("Vértice", Arco, Relieve, Golpe, "Bahnschrift", 850.0, true),
    estilo("Cascada", Columnas, Marca, Caer, "Trebuchet MS", 750.0, false),
    estilo("Prisma", Orbita, Prisma, Lateral, "Bahnschrift", 700.0, false),
    estilo("Multipista", Renglones, Terminal, Lateral, "Consolas", 700.0, true),
    estilo("Cinemático", Cinta, Espejo, Flotar, "Cambria", 700.0, false),
    estilo("Cartel partido", Bloque, Cartel, Caer, "Impact", 800.0, true),
    estilo("Pliegue isométrico", Columnas, Pliegue, Inclinar, "Bahnschrift", 800.0, true),
    estilo("Túnel elástico", PrimerPlano, Tunel, Expandir, "Impact", 800.0, true),
    estilo("Fanzine", Escalera, Fanzine, Inclinar, "Impact", 750.0, true),
    estilo("Pegatina luminosa", Bloque, Pegatina, Golpe, "Segoe UI", 900.0, true),
    estilo("Revista mixta", Columnas, Revista, Lateral, "Georgia", 650.0, false),
];

/// Los nombres, para elegir uno a mano (2026-12-23).
pub(super) fn nombres() -> impl Iterator<Item = &'static str> {
    ESTILOS.iter().map(|e| e.nombre)
}

pub(super) fn indice(nombre: &str) -> Option<usize> {
    ESTILOS.iter().position(|e| e.nombre == nombre)
}

const RAP: [usize; 12] = [10, 13, 12, 11, 14, 2, 20, 8, 22, 24, 27, 29];
const ELECTRONICA: [usize; 12] = [2, 5, 9, 11, 12, 16, 19, 21, 13, 25, 26, 28];
const ROCK: [usize; 12] = [8, 10, 11, 14, 15, 16, 19, 9, 23, 24, 26, 27];
const SUAVE: [usize; 12] = [0, 3, 4, 6, 7, 17, 18, 23, 5, 25, 28, 29];
const INDIE: [usize; 12] = [15, 17, 18, 21, 3, 20, 0, 4, 7, 25, 27, 29];
const POP: [usize; 12] = [1, 2, 9, 12, 16, 18, 20, 21, 23, 24, 28, 29];

fn seleccionar(genero: &str, semilla: u32, linea: usize, energia: f32, brillo: f32) -> usize {
    let seccion = linea / 2;
    let grupo = match genero {
        "gigante" => &RAP,
        "repetido" => &ELECTRONICA,
        "letras" => &ROCK,
        "circulo" | "diagonal" => &SUAVE,
        "espejo" => &INDIE,
        "escalera" => &POP,
        _ if energia >= 0.54 => &ELECTRONICA,
        _ if brillo < 0.38 => &SUAVE,
        _ => &INDIE,
    };
    // Cinco y doce son coprimos: recorre el grupo completo sin repetir cortes seguidos.
    grupo[(semilla as usize % grupo.len() + 5 * (seccion % grupo.len())) % grupo.len()]
}

#[derive(Clone, Copy)]
enum Cadencia { Directa, Doble, Contratiempo, Quebrada, Sostenida }

#[derive(Clone, Copy)]
struct MovimientoLetra {
    entrada: f32,
    acento: f32,
    vaiven: f32,
}

fn cadencia_para(genero: &str, perfil: PerfilMusical, seccion: usize, acabado: Acabado) -> Cadencia {
    use Cadencia::*;
    let variacion = (seccion + perfil.semilla as usize % 3) % 3;
    match (genero, acabado) {
        ("diagonal" | "circulo", _) => [Sostenida, Contratiempo, Sostenida][variacion],
        (_, Tunel) => [Doble, Quebrada, Doble][variacion],
        (_, Pliegue | Revista) => [Contratiempo, Quebrada, Sostenida][variacion],
        (_, Fanzine | Cartel) => [Directa, Quebrada, Directa][variacion],
        ("letras" | "gigante", _) => [Directa, Doble, Quebrada][variacion],
        ("repetido", _) => [Doble, Contratiempo, Quebrada][variacion],
        _ if perfil.energia < 0.20 => [Sostenida, Contratiempo, Sostenida][variacion],
        _ => [Directa, Contratiempo, Doble][variacion],
    }
}

fn pulso_visual(cadencia: Cadencia, golpe: f32, compas: Option<super::Subdivision>) -> MovimientoLetra {
    let periodo = compas.map_or(0.55, |c| c.segundos);
    let fase = compas.map(|c| c.desde_golpe / c.segundos);
    let eco = |centro: f32, ancho: f32| fase.map_or(0.0, |f| (-((f - centro) / ancho).powi(2)).exp());
    let (duracion, acento, vaiven) = match cadencia {
        Cadencia::Directa => (0.27, golpe, 0.0),
        Cadencia::Doble => (0.40, golpe.max(0.74 * eco(0.50, 0.12)), eco(0.50, 0.16) - golpe * 0.22),
        Cadencia::Contratiempo => (0.53, 0.91 * eco(0.58, 0.15) + golpe * 0.16, eco(0.58, 0.18)),
        Cadencia::Quebrada => (0.33, golpe.max(0.67 * eco(0.33, 0.11)).max(0.49 * eco(0.74, 0.12)),
            eco(0.33, 0.12) - eco(0.74, 0.15)),
        Cadencia::Sostenida => (0.88, 0.26 * golpe + 0.32 * eco(0.62, 0.32), eco(0.62, 0.38) * 0.35),
    };
    MovimientoLetra { entrada: (duracion * periodo).clamp(0.08, 0.62), acento: acento.clamp(0.0, 1.0), vaiven }
}

pub(super) fn dibujar(ui: &mut Ui, caja: Rect, linea: &LineaCantada, genero: &str,
    perfil: PerfilMusical, acento: Color, elegido: Option<usize>) -> bool {
    use std::sync::Mutex;
    static ELEGIDO: Mutex<Option<(u32, usize, usize, Cadencia)>> = Mutex::new(None);
    if caja.w < 62.0 || caja.h < 39.0 {
        return false;
    }
    std::hint::black_box("musica_30_estilos_y_cadencias_v4");
    std::hint::black_box("musica_24_estilos_cineticos_v3"); // diagnóstico musical de versiones anteriores
    let seccion = linea.indice / 2;
    let (indice, cadencia) = {
        let mut e = ELEGIDO.lock().unwrap_or_else(|p| p.into_inner());
        let clave = (perfil.semilla, seccion);
        if e.is_none_or(|(pista, parte, _, _)| (pista, parte) != clave) {
            let seleccion = seleccionar(genero, perfil.semilla, linea.indice, perfil.energia, perfil.brillo);
            let cadencia = cadencia_para(genero, perfil, seccion, ESTILOS[seleccion].acabado);
            *e = Some((clave.0, clave.1, seleccion, cadencia));
        }
        let (_, _, indice, cadencia) = e.unwrap();
        match elegido {
            Some(i) => (i, cadencia_para(genero, perfil, seccion, ESTILOS[i].acabado)),
            None => (indice, cadencia),
        }
    };
    let Some(ultima) = linea.edades.iter().rposition(Option::is_some) else { return true };
    let estilo = &ESTILOS[indice];
    std::hint::black_box(estilo.nombre);
    let maximo = if caja.w < 170.0 || caja.h < 120.0 { 7 } else { 12 };
    let hasta = linea.palabras.len().min(linea.edades.len());
    let inicio = if linea.por_palabra { ultima / maximo * maximo } else { 0 };
    let fin = if linea.por_palabra { hasta.min(inicio + maximo) } else { hasta };
    let disposicion = if !linea.por_palabra && matches!(estilo.disposicion, PrimerPlano) { Renglones }
        else { estilo.disposicion };
    let area = caja.inset(6.0);
    let tinta = brillante(acento, 0.68);
    let ritmo = pulso_visual(cadencia, perfil.pulso, perfil.compas);
    ui.p.clip(caja);
    if matches!(estilo.acabado, Cartel | Pegatina) && area.w > 165.0 && area.h > 75.0 {
        let respaldo = if matches!(estilo.acabado, Cartel) {
            brillante(acento, 0.45).with_alpha(0.85)
        } else {
            brillante(acento, 0.75).with_alpha(0.16 + ritmo.acento * 0.06)
        };
        let panel = area.inset(4.0);
        ui.p.rect(panel, if matches!(estilo.acabado, Cartel) { 1.0 } else { 12.0 }, respaldo);
        if matches!(estilo.acabado, Cartel) {
            ui.p.rect(Rect::new(panel.x, panel.y, panel.w * 0.43, panel.h), 0.0,
                respaldo.mix(Color::rgba(0.06, 0.07, 0.12, 1.0), 0.49));
        }
    }
    if matches!(disposicion, PrimerPlano) {
        let (grande, contexto) = primer_plano(area);
        let edad = linea.edades[ultima].unwrap_or(0.0);
        let contexto_txt = linea.palabras[inicio..ultima].iter().zip(&linea.edades[inicio..ultima])
            .filter_map(|(p, e)| e.map(|_| p.as_str())).collect::<Vec<_>>().join(" ");
        letra(ui.p, &linea.palabras[ultima], grande, estilo, tinta, edad, ritmo, ultima, true);
        if !contexto_txt.is_empty() {
            texto_auxiliar(ui.p, &contexto_txt, contexto);
        }
    } else {
        let celdas = distribuir(area, fin - inicio, disposicion);
        for (i, area) in (inicio..fin).zip(celdas) {
            let Some(edad) = linea.edades[i] else { continue };
            letra(ui.p, &linea.palabras[i], area, estilo, tinta, edad, ritmo, i, i == ultima);
        }
    }
    ui.p.unclip();
    true
}

fn primer_plano(r: Rect) -> (Rect, Rect) {
    (Rect::new(r.x, r.y + r.h * 0.13, r.w, r.h * 0.60),
     Rect::new(r.x + r.w * 0.05, r.y + r.h * 0.79, r.w * 0.90, r.h * 0.16))
}

fn centro(x: f32, y: f32, w: f32, h: f32) -> Rect {
    Rect::new(x - w * 0.5, y - h * 0.5, w, h)
}

fn distribuir(r: Rect, palabras: usize, orden: Disposicion) -> Vec<Rect> {
    if palabras == 0 {
        return Vec::new();
    }
    let (cx, cy) = r.center();
    let n = palabras as f32;
    let aspecto = r.w / r.h.max(1.0);
    let dentro = |x: f32, y: f32, w: f32, h: f32| {
        centro(x.clamp(r.x + w * 0.5, r.right() - w * 0.5),
            y.clamp(r.y + h * 0.5, r.bottom() - h * 0.5), w, h)
    };
    if matches!(orden, Arco | Orbita) && (3..=10).contains(&palabras) && aspecto > 0.72 && aspecto < 3.5 {
        let ovalo = orden == Orbita;
        let ancho = r.w * if ovalo { 0.27 } else { 0.85 / n + 0.045 };
        let alto = r.h * (0.90 / n + 0.07).min(0.25);
        return (0..palabras).map(|i| {
            let f = i as f32 / (n - 1.0);
            if ovalo {
                let a = std::f32::consts::TAU * i as f32 / n - std::f32::consts::FRAC_PI_2;
                dentro(cx + a.cos() * r.w * 0.32, cy + a.sin() * r.h * 0.34, ancho, alto)
            } else {
                dentro(cx + (f - 0.5) * r.w * 0.77, cy + r.h * (0.20 - (f * std::f32::consts::PI).sin() * 0.43),
                    ancho, alto)
            }
        }).collect();
    }
    let cols = match orden {
        Columnas if aspecto < 1.05 => 1,
        Columnas => 2,
        Renglones if aspecto > 2.8 => 5,
        Cinta => (aspecto * 1.4).round().clamp(2.0, 7.0) as usize,
        Escalera if aspecto < 1.2 => 1,
        _ => (aspecto.sqrt() * n.sqrt() * 0.95).round().clamp(1.0, 7.0) as usize,
    }.min(palabras);
    let filas = palabras.div_ceil(cols);
    let h = (r.h / filas as f32).min((r.w * 0.38).max(16.0));
    let w = r.w / cols as f32;
    let top = cy - h * filas as f32 * 0.5;
    (0..palabras).map(|i| {
        let fila = i / cols;
        let col = i % cols;
        let en_fila = (palabras - fila * cols).min(cols);
        let escalon = if orden == Escalera { (fila % 3) as f32 * 0.075 - 0.075 } else { 0.0 };
        let x = cx + (col as f32 + 0.5 - en_fila as f32 * 0.5) * w + escalon * r.w;
        dentro(x, top + (fila as f32 + 0.5) * h, w * if orden == Escalera { 0.78 } else { 0.94 }, h * 0.90)
    }).collect()
}

fn texto_auxiliar(p: &mut Painter, texto: &str, r: Rect) {
    let fuente = TextStyle::new(26.0).face("Segoe UI").weight(650.0).center();
    let mida = p.measure(texto, fuente).0.max(1.0);
    let tam = (26.0 * r.w / mida).min(r.h * 0.65).min(25.0);
    if tam >= 11.0 {
        p.text(texto, r, TextStyle::new(tam).face("Segoe UI").weight(650.0).center(),
            Color::rgba(0.95, 0.96, 1.0, 0.86));
    }
}

#[allow(clippy::too_many_arguments)]
fn letra(p: &mut Painter, texto: &str, r: Rect, e: &Estilo, tinta: Color, edad: f32,
    ritmo: MovimientoLetra, palabra_indice: usize, actual: bool) {
    let revista = matches!(e.acabado, Revista);
    let mayuscula = e.altas || (revista && palabra_indice % 3 == 0);
    let texto = if mayuscula { texto.to_uppercase() } else { texto.to_string() };
    let fuentes = ["Impact", "Georgia", "Bahnschrift", "Segoe Script"];
    let fuente = if revista { fuentes[palabra_indice % fuentes.len()] }
        else if matches!(e.acabado, Fanzine) && palabra_indice % 3 == 1 { "Arial Black" } else { e.fuente };
    let base = TextStyle::new(100.0).face(fuente).weight(e.peso).center();
    let ancho = p.measure(&texto, base).0.max(1.0);
    let mut tam = (100.0 * r.w * 0.83 / ancho).min(r.h * 0.59).min(150.0);
    let impulso = 1.0 - ease(edad / ritmo.entrada);
    let (dx, dy, giro, escala) = match e.entrada {
        Elevar => (0.0, impulso * r.h * 0.10, 0.0, 1.0),
        Lateral => (-impulso * r.w * 0.08, 0.0, 0.0, 1.0),
        Golpe => (0.0, 0.0, 0.0, 1.0 + 0.17 * impulso),
        Expandir => (0.0, 0.0, 0.0, 0.85 + 0.15 * (1.0 - impulso)),
        Caer => (0.0, -impulso * r.h * 0.13, 0.0, 1.0),
        Inclinar => (0.0, 0.0, -7.0 * impulso, 1.0),
        Flotar => (impulso * r.w * 0.04, impulso * r.h * 0.07, 3.0 * impulso, 1.0),
    };
    tam *= escala * if actual { 1.0 + 0.085 * ritmo.acento } else { 1.0 };
    let signo = if palabra_indice % 2 == 0 { -1.0 } else { 1.0 };
    let gesto = match e.acabado {
        Pliegue => signo * (10.0 + 7.0 * impulso),
        Fanzine => signo * (3.0 + 5.0 * ritmo.acento),
        Revista => signo * 2.5,
        _ => 0.0,
    };
    let giro = giro + gesto;
    if tam < 7.0 {
        return;
    }
    let (cx, cy) = r.center();
    let (x, y) = (cx + dx + if actual { r.w * ritmo.vaiven * 0.028 } else { 0.0 },
        cy + dy);
    let palabra = centro(x, y, (tam / 100.0 * ancho + tam * 0.28).min(r.w), tam * 1.45);
    let style = TextStyle::new(tam).face(fuente).weight(e.peso).center();
    let blanco = Color::rgba(0.98, 0.98, 1.0, 1.0);
    let oscuro = Color::rgba(0.024, 0.029, 0.042, 1.0);
    let brillo = blanco.mix(tinta, if actual { 0.32 } else { 0.13 });
    let resalte = if actual { 0.88 } else { 0.75 };
    p.rotated(giro, x, y, |p| {
        let mover = |dx, dy| Rect::new(palabra.x + dx, palabra.y + dy, palabra.w, palabra.h);
        let paso = (tam * 0.08).clamp(1.0, 9.0);
        let fuerte = tinta.with_alpha(resalte);
        match e.acabado {
            Cartel => {
                let claro = (palabra_indice % 2 == 0) == actual;
                let placa = if claro { blanco } else { oscuro };
                p.rect(palabra.inset(-2.0), 1.0, placa.with_alpha(0.94));
                p.text(&texto, palabra, style, if claro { oscuro } else { blanco });
                if actual {
                    let borde = palabra.y + palabra.h * 0.85;
                    p.line((palabra.x, borde), (palabra.right(), borde), paso.min(3.2), tinta);
                }
            }
            Pliegue => {
                let fondo = if signo < 0.0 { oscuro.mix(tinta, 0.25) } else { oscuro.mix(tinta, 0.55) };
                p.rect(palabra, 1.0, fondo.with_alpha(0.94));
                for capa in [3.0_f32, 2.0, 1.0] {
                    p.text(&texto, mover(signo * paso * capa * 0.46, paso * capa * 0.45), style,
                        oscuro.mix(tinta, 0.42 - capa * 0.09));
                }
                p.text(&texto, palabra, style, blanco);
            }
            Tunel => {
                let abre = 0.9 + ritmo.acento * 1.1;
                for (capa, alfa) in [(3.0_f32, 0.22), (2.0, 0.40), (1.0, 0.64)] {
                    let distancia = paso * capa * abre;
                    let sombra = tinta.mix(blanco, capa * 0.13).with_alpha(alfa);
                    p.text(&texto, mover(0.0, -distancia), style, sombra);
                    p.text(&texto, mover(0.0, distancia), style, sombra);
                }
                p.text(&texto, mover(1.0, 2.0), style, oscuro);
                p.text(&texto, palabra, style, blanco);
            }
            Fanzine => {
                p.text(&texto, mover(-paso * signo, paso * 0.35), style, tinta.with_alpha(0.82));
                p.text(&texto, mover(1.4, 2.0), style, oscuro);
                p.text(&texto, palabra, style, blanco);
                if actual {
                    let y = palabra.bottom() - 3.0;
                    p.line((palabra.x - 2.0, y), (palabra.x + palabra.w * 0.7, y - 4.0), paso.min(3.0), tinta);
                }
            }
            Pegatina => {
                let borde = (tam * 0.04).clamp(1.2, 3.3);
                p.text(&texto, mover(2.0, 3.0), style, oscuro);
                p.text(&texto, palabra, style, blanco);
                if actual {
                    p.text_outline(&texto, palabra, style, borde, tinta, false);
                    p.text(&texto, palabra, style, blanco.with_alpha(0.78));
                }
            }
            Revista => {
                let color = if palabra_indice % 3 == 0 { tinta.mix(blanco, 0.25) } else { blanco };
                p.text(&texto, mover(1.2, 2.1), style, oscuro);
                p.text(&texto, palabra, style, color);
                if actual {
                    let y = palabra.bottom() - 2.0;
                    p.line((palabra.x + palabra.w * 0.18, y), (palabra.right(), y), paso.min(2.6), tinta);
                }
            }
            Papel => {
                p.rect(palabra.inset(-3.0), 2.0, blanco.mix(tinta, 0.14).with_alpha(0.97));
                if actual { p.line((palabra.x, palabra.bottom() - 1.0), (palabra.right(), palabra.bottom() - 1.0), 2.5, tinta); }
                p.text(&texto, palabra, style, oscuro);
            }
            Marca => {
                p.rect(palabra.inset(-2.0), tam * 0.15, oscuro.mix(tinta, 0.43).with_alpha(0.93));
                p.line((palabra.x + 4.0, palabra.bottom()), (palabra.right() - 4.0, palabra.bottom()), paso.min(4.0), fuerte);
                p.text(&texto, palabra, style, blanco);
            }
            Contorno | Luz => {
                p.text(&texto, mover(1.0, 2.0), style, oscuro);
                p.text(&texto, palabra, style, if matches!(e.acabado, Luz) { brillo } else { oscuro.mix(blanco, 0.84) });
                if actual {
                    p.text_outline(&texto, palabra, style, (tam * 0.04).clamp(1.0, 3.2), fuerte, false);
                    p.text(&texto, palabra, style, blanco.with_alpha(0.69));
                }
            }
            Relieve | Bisel => {
                p.text(&texto, mover(-paso, paso * 0.22), style, tinta.with_alpha(0.79));
                p.text(&texto, mover(paso * 0.58, paso * 0.65), style, oscuro);
                p.text(&texto, palabra, style, brillo);
            }
            Eco | Espejo => {
                p.text(&texto, mover(0.0, -paso * 2.1), style, fuerte.with_alpha(0.35));
                p.text(&texto, mover(0.0, paso * 1.8), style, fuerte.with_alpha(0.43));
                p.text(&texto, mover(1.0, 1.5), style, oscuro);
                p.text(&texto, palabra, style, brillo);
            }
            Prisma => {
                p.text(&texto, mover(1.5, 2.0), style, oscuro);
                p.text_gradient(&texto, palabra, style, blanco, tinta.mix(blanco, 0.54));
            }
            Terminal | Surco => {
                p.rect(palabra.inset(-2.0), 2.0, oscuro.with_alpha(0.79));
                let y = palabra.bottom() - 1.0;
                p.line((palabra.x, y), (palabra.right(), y), paso.min(2.6), fuerte);
                if actual && matches!(e.acabado, Terminal) {
                    p.rect(Rect::new(palabra.right() - 2.0, y - 7.0, 3.0, 8.0), 0.0, fuerte);
                }
                p.text(&texto, palabra, style, blanco);
            }
            Tinta => {
                p.text(&texto, mover(paso * 0.26, paso * 0.51), style, oscuro);
                p.text(&texto, palabra, style, brillo);
                if actual { p.line((palabra.x, palabra.bottom() - 2.0), (palabra.right(), palabra.bottom() - 6.0),
                    paso.min(3.0), fuerte); }
            }
        }
    });
}

#[cfg(test)]
mod pruebas_catalogo_letras {
    use super::*;
    use std::collections::HashSet;

    #[test]
    fn los_generos_recorren_el_catalogo_completo() {
        assert_eq!(ESTILOS.iter().map(|s| s.nombre).collect::<HashSet<_>>().len(), 30);
        let usados: HashSet<_> = ["gigante", "repetido", "letras", "diagonal", "espejo", "escalera"]
            .into_iter().flat_map(|g| (0..120).map(move |i| seleccionar(g, 19, i, 0.3, 0.5))).collect();
        assert_eq!(usados.len(), 30);
        for i in (0..60).step_by(2) {
            assert_ne!(seleccionar("letras", 2, i, 0.6, 0.5), seleccionar("letras", 2, i + 2, 0.6, 0.5));
        }
    }

    #[test]
    fn caben_palabras_en_cajas_anchas_y_estrechas() {
        for ext in [(110.0, 520.0), (900.0, 92.0), (440.0, 260.0)] {
            let r = Rect::new(25.0, 17.0, ext.0, ext.1);
            for estilo in ESTILOS {
                for n in [1, 5, 12, 25] {
                    let celdas = distribuir(r, n, estilo.disposicion);
                    assert_eq!(celdas.len(), n);
                    for c in celdas {
                        assert!(c.x >= r.x - 0.01 && c.right() <= r.right() + 0.01 &&
                            c.y >= r.y - 0.01 && c.bottom() <= r.bottom() + 0.01,
                            "{} salió de su zona", estilo.nombre);
                    }
                }
            }
        }
    }
}


#[cfg(test)]
mod pruebas_cadencias {
    use super::*;
    use crate::modules::luna_widgets::Subdivision;

    #[test]
    fn el_contratiempo_y_el_doble_aparecen_despues_del_golpe() {
        let fase = |desde_golpe| Some(Subdivision { segundos: 0.5, desde_golpe });
        let golpe = pulso_visual(Cadencia::Directa, 1.0, fase(0.0));
        let medio = pulso_visual(Cadencia::Doble, 0.0, fase(0.25));
        let sincopa = pulso_visual(Cadencia::Contratiempo, 0.0, fase(0.29));
        assert!(golpe.acento > 0.9 && medio.acento > 0.6 && sincopa.acento > 0.8);
        assert_eq!(pulso_visual(Cadencia::Contratiempo, 0.0, None).acento, 0.0);
        assert!(pulso_visual(Cadencia::Sostenida, 0.0, fase(0.2)).entrada > golpe.entrada);
    }
}
