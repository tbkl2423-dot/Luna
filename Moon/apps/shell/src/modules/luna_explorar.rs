//! Buscar, playlists y la barra musical (2026-12-23). Usuario: "si quiero buscar una canción, escoger una playlist, ponerle
//! play o continuar debe ser desde el escritorio, no la app", "agrega la opción de cambiar de plataforma de streaming" y "si es
//! solo sonar, que sea un widget donde se pueda escoger música, saltar, configurar, como una barra de tareas pero musical".
//!
//! Aquí se dibuja y se anota lo que pides en luna_explorar_orden.json; Luna (luna/explorar_musica.py) lo hace en la ventana
//! escondida de la plataforma y contesta en luna_explorar.json. El perfil (completo o solo audio) lo pone
//! luna/perfil_musica.py. No pasa por aquí ninguna cuenta ni contraseña.
use super::{
    boton_volumen, correr, datos, es_motor, es_sona, guardar_estado_musica, luna_motor, luna_sona_video, luna_vitrina, portada_actual, portada_de,
    suena_vinilo, tiempo_barra, titulo_real, Accion,
};
use crate::{actions::Action, icons, media::{Control, Track}, render::paint::TextStyle, ui::Ui};
use luna_vitrina::{ajustes, centrado, colores, con_acento, corto, cristal, portada, vivo, BLANCO};
use moon_core::geom::Rect;
use moon_theme::Color;
use serde_json::Value;
use std::{
    sync::Mutex,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const BARRA: (f32, f32) = (760.0, 58.0);
const ALTO_PANEL: f32 = 560.0;
const FILA: f32 = 58.0;
const USOS: [(&str, &str); 3] = [("auto", "Automático"), ("completo", "Completo"), ("audio", "Solo audio")];
const LUGARES: [(&str, &str); 5] = [("abajo", "Abajo"), ("izquierda", "Izquierda"), ("derecha", "Derecha"), ("arriba", "Arriba"), ("no", "Nunca")];

struct Estado {
    abierto: bool,
    escribiendo: bool,
    ajustes: bool,
    chica: bool,
    /// Se escribe el nombre de una playlist nueva, no una búsqueda.
    nombre: bool,
    texto: String,
    /// En la página de un artista: solo lo de este tipo («» = todo).
    tipo: String,
    desde: i32,
    pedido: Option<(u64, Instant)>,
}

static ESTADO: Mutex<Estado> = Mutex::new(Estado {
    abierto: false, escribiendo: false, ajustes: false, chica: false, nombre: false, texto: String::new(), tipo: String::new(), desde: 0, pedido: None,
});

fn con<R>(f: impl FnOnce(&mut Estado) -> R) -> R {
    f(&mut ESTADO.lock().unwrap_or_else(std::sync::PoisonError::into_inner))
}

// ---------------------------------------------------------------- el perfil de uso

/// (solo audio, con video, milisegundos entre cuadros) según luna_musica_perfil.json.
fn leer_perfil(v: &Value) -> (bool, bool, u32) {
    let ms = match v["cuadros"].as_u64() { Some(20) => 50, Some(30) => 33, _ => 15 };
    (v["perfil"] == "audio", v["video"].as_bool() != Some(false), ms)
}

/// Solo se escucha (trabajando o jugando): Moon no anima ni analiza el sonido.
pub fn solo_audio() -> bool {
    leer_perfil(&datos("luna_musica_perfil.json")).0
}

pub(super) fn sin_video() -> bool {
    let (audio, video, _) = leer_perfil(&datos("luna_musica_perfil.json"));
    audio || !video
}

pub fn ms_por_cuadro() -> u32 {
    leer_perfil(&datos("luna_musica_perfil.json")).2
}

// ---------------------------------------------------------------- lo que hace un clic

fn pedir(orden: &str, dato: &str) {
    let n = SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_millis() as u64);
    let texto = serde_json::json!({"n": n, "orden": orden, "dato": dato}).to_string();
    guardar_estado_musica("luna_explorar_orden.json", texto.as_bytes());
    if orden != "cerrar" {
        con(|e| e.pedido = Some((n, Instant::now())));
        if !luna_sona_video::atendido() {
            correr(&["abrir_musica".to_string()]); // nadie atiende: Luna abre la plataforma y se queda al pendiente
        }
    }
}

pub(super) fn hacer(orden: &str, dato: &str) {
    if luna_motor::propio() {
        // Buscar y elegir es de Sona, con sus propios botones: de aquí solo quedan los ajustes de la barra y la plataforma.
        match orden {
            "abrir" if con(|e| std::mem::take(&mut e.abierto)) => return con(|e| e.ajustes = false),
            "abrir" | "escribir" | "buscar_ya" => return luna_motor::buscar(!super::en_musica()),
            "continuar" => return luna_motor::pedir("seguir", &[]),
            "cuentas" => {
                con(|e| (e.abierto, e.ajustes) = (false, false));
                return luna_motor::cuentas(!super::en_musica());
            }
            "ajustes" => return con(|e| {
                e.ajustes = !(e.ajustes && e.abierto);
                e.abierto = e.ajustes;
            }),
            "plataforma" | "cuenta" => return pedir(orden, dato), // Luna copia sus listas; Sona las enseña en su Biblioteca
            _ => {}
        }
    }
    match orden {
        "abrir" => {
            let abierto = con(|e| {
                e.abierto = !e.abierto;
                (e.escribiendo, e.ajustes, e.chica) = (false, false, false);
                if std::mem::take(&mut e.nombre) { e.texto.clear(); }
                e.abierto
            });
            if !abierto {
                pedir("cerrar", "");
            } else if datos("luna_explorar.json")["items"].as_array().is_none_or(Vec::is_empty) || !luna_sona_video::atendido() {
                pedir("inicio", "");
            }
        }
        "escribir" => con(|e| (e.escribiendo, e.ajustes) = (true, false)),
        "rueda" => con(|e| e.desde = (e.desde + dato.parse::<i32>().unwrap_or(0) * 2).max(0)),
        "ajustes" => con(|e| {
            e.ajustes = !(e.ajustes && e.abierto);
            (e.abierto, e.escribiendo) = (true, false);
        }),
        "chica" => con(|e| (e.chica, e.abierto) = (!e.chica, false)),
        "nada" => {}
        "tipo" => con(|e| (e.tipo, e.desde) = (dato.to_string(), 0)),
        "nueva" => con(|e| {
            (e.nombre, e.escribiendo, e.ajustes) = (true, true, false);
            e.texto.clear();
        }),
        "buscar_ya" => {
            let (texto, nombre) = con(|e| (e.texto.trim().to_string(), e.nombre));
            if texto.is_empty() { hacer("escribir", "") } else { hacer(if nombre { "crear" } else { "buscar" }, &texto) }
        }
        _ => {
            con(|e| {
                if !matches!(orden, "item" | "mas") { e.desde = 0; }
                if !matches!(orden, "item" | "mas" | "menu" | "opcion") { e.tipo.clear(); }
                if std::mem::take(&mut e.nombre) { e.texto.clear(); }
                (e.escribiendo, e.ajustes) = (false, false);
            });
            pedir(orden, dato);
        }
    }
}

pub fn escribiendo() -> bool {
    con(|e| e.escribiendo)
}

pub fn dejar_de_escribir() {
    con(|e| e.escribiendo = false);
}

/// Una tecla mientras se escribe en el buscador; true si era para él.
pub fn tecla(vk: u16, ctrl: bool, pegar: impl FnOnce() -> Option<String>) -> bool {
    if !escribiendo() {
        return false;
    }
    match vk {
        0x1B => dejar_de_escribir(),
        0x08 if ctrl => con(|e| {
            let corte = e.texto.trim_end().rfind(char::is_whitespace).map_or(0, |i| i + 1);
            e.texto.truncate(corte);
        }),
        0x08 => con(|e| { e.texto.pop(); }),
        0x0D => {
            if con(|e| !e.texto.trim().is_empty()) {
                hacer("buscar_ya", "");
            }
        }
        0x56 if ctrl => if let Some(p) = pegar() {
            con(|e| e.texto = (e.texto.clone() + &p.replace(['\r', '\n', '\t'], " ")).chars().take(120).collect());
        },
        _ => {}
    }
    true
}

pub fn caracter(c: char) -> bool {
    if !escribiendo() {
        return false;
    }
    con(|e| if !c.is_control() && e.texto.chars().count() < 120 { e.texto.push(c) });
    true
}

// ---------------------------------------------------------------- la barra musical

/// ¿Toca enseñar la barra? Suena algo (o se pausó hace poco) y no se está viendo el escritorio Música completo.
pub fn barra_visible(track: Option<&Track>, en_musica: bool) -> bool {
    static SONO: Mutex<Option<Instant>> = Mutex::new(None);
    let mia = track.is_some_and(|t| es_motor(&t.app) && titulo_real(&t.title));
    let Ok(mut sono) = SONO.lock() else { return false };
    if mia && suena_vinilo(track) {
        *sono = Some(Instant::now());
    }
    if let Some(t) = track.filter(|_| mia) {
        luna_sona_video::listo(&t.title); // también en pausa: que Luna siga al pendiente para lo que se pida
    }
    let hace_poco = sono.is_some_and(|t| t.elapsed() < Duration::from_secs(600));
    ajustes().barra != "no" && (!en_musica || solo_audio()) && ((mia && hace_poco) || con(|e| e.abierto && !en_musica))
}

/// Dónde va, dentro de `area` (lo que dejan libre la barra de Moon y la de Windows).
pub fn lugar_barra(area: Rect) -> Rect {
    let (chica, abierto) = con(|e| (e.chica, e.abierto));
    let w = if chica { BARRA.1 } else { BARRA.0.min(area.w - 20.0) };
    let h = if abierto { (BARRA.1 + 8.0 + ALTO_PANEL).min(area.h - 20.0) } else { BARRA.1 };
    let lugar = ajustes().barra;
    let x = match lugar.as_str() {
        "izquierda" => area.x + 10.0,
        "derecha" => area.right() - w - 10.0,
        _ => area.center().0 - w / 2.0,
    };
    let y = if lugar == "arriba" { area.y + 10.0 } else { area.bottom() - h - 10.0 };
    Rect::new(x, y, w, h)
}

fn clic(ui: &mut Ui, r: Rect, orden: &str, dato: &str) {
    ui.click(r, Action::LunaWidget(Accion::Explorar(orden.into(), dato.into())));
}

fn boton(ui: &mut Ui, x: f32, cy: f32, tam: f32, icono: char, accion: Action) {
    let r = Rect::new(x - 18.0, cy - 18.0, 36.0, 36.0);
    let sobre = ui.hovered(r);
    ui.p.icon(icono, x, cy, if sobre { tam + 2.0 } else { tam }, 1.0, BLANCO.with_alpha(if sobre { 1.0 } else { 0.85 }));
    ui.click(r, accion);
}

fn explorar(orden: &str) -> Action {
    Action::LunaWidget(Accion::Explorar(orden.into(), String::new()))
}

/// La barra musical como pieza del escritorio, con los colores y el trazo del diseño (2026-12-30, usuario: "la barra
/// musical debe ser diseñada"). Sirve con lo que esté sonando, sea de Luna Música o no.
pub(super) fn barra_pieza(ui: &mut Ui, r: Rect) {
    let pal = *ui.pal;
    let cy = r.center().1;
    let track = ui.state.media.clone().filter(|t| titulo_real(&t.title));
    let lado = r.h.min(76.0);
    let foto = Rect::new(r.x, cy - lado / 2.0, lado, lado);
    if let Some(t) = &track {
        let img = portada_actual(t);
        let ancho = img.as_ref().map_or(0, |i| i.width);
        portada(ui, img.as_ref(), &format!("luna_pieza:{}:{}:{ancho}", t.title, t.artist), foto, 8.0);
    } else {
        ui.p.icon(icons::MUSIC_NOTE, foto.center().0, cy, lado * 0.5, 1.0, pal.primary);
    }
    let suena = suena_vinilo(track.as_ref());
    let volumen = Rect::new(r.right() - 34.0, cy - 15.0, 30.0, 30.0);
    let mut x = volumen.x - 150.0;
    let texto = Rect::new(foto.right() + 16.0, r.y, (x - 34.0 - foto.right() - 16.0).max(60.0), r.h);
    for (icono, tam, control) in [(icons::SKIP_PREVIOUS, 26.0, Control::Previous),
        (if suena { icons::PAUSE } else { icons::PLAY_ARROW }, 38.0, Control::PlayPause), (icons::SKIP_NEXT, 26.0, Control::Next)] {
        let zona = Rect::new(x - 22.0, cy - 22.0, 44.0, 44.0);
        let sobre = ui.hovered(zona);
        let c = if control == Control::PlayPause || sobre { pal.primary } else { pal.on_surface };
        ui.p.icon(icono, x, cy, if sobre { tam + 3.0 } else { tam }, 1.0, c);
        let accion = if track.is_none() && control == Control::PlayPause { explorar("continuar") } else { Action::Media(control) };
        ui.click(zona, accion);
        x += 48.0;
    }
    if let Some(t) = &track {
        let (grande, chica) = (TextStyle::new(17.0).weight(750.0), TextStyle::new(13.5).weight(500.0));
        let titulo = corto(ui, &t.title, grande, texto.w);
        let artista = corto(ui, t.artist.split(" — ").next().unwrap_or("").trim(), chica, texto.w);
        ui.p.text(&titulo, Rect::new(texto.x, cy - 36.0, texto.w, 24.0), grande, pal.on_surface);
        ui.p.text(&artista, Rect::new(texto.x, cy - 12.0, texto.w, 20.0), chica, pal.on_surface_variant);
        tiempo_barra(ui, Rect::new(texto.x, cy + 13.0, texto.w, 20.0));
    } else {
        let estilo = TextStyle::new(15.0).weight(600.0);
        ui.p.text("No hay música sonando", texto, estilo, pal.on_surface_variant);
    }
    boton_volumen(ui, volumen);
}

/// La ventana de la barra: los controles y, abierto, el buscador encima (o debajo, si va arriba).
pub fn dibujar_barra(ui: &mut Ui, r: Rect) {
    let arriba = ajustes().barra == "arriba";
    let (chica, abierto) = con(|e| (e.chica, e.abierto));
    let fila = Rect::new(r.x, if arriba { r.y } else { r.bottom() - BARRA.1 }, r.w, BARRA.1);
    if abierto {
        let y = if arriba { fila.bottom() + 8.0 } else { r.y };
        panel(ui, Rect::new(r.x, y, r.w, r.h - BARRA.1 - 8.0));
    }
    let track = ui.state.media.clone().filter(|t| es_motor(&t.app) && titulo_real(&t.title));
    let foto = |ui: &mut Ui, zona: Rect, t: &Track| {
        let img = portada_actual(t);
        let ancho = img.as_ref().map_or(0, |i| i.width);
        portada(ui, img.as_ref(), &format!("luna_barra:{}:{}:{ancho}", t.title, t.artist), zona, 9.0);
    };
    if ui.config.bar.look == "obra" {
        // La flotante lleva el mismo panel que la barra de tareas.
        let o = |k: &str| ui.config.bar.options.get(k).cloned().unwrap_or_default();
        let (trazo, motivos) = (super::super::acabado::Acabado::de(&o("acabado")), super::super::motivos::Motivos {
            titulo: o("motivo_titulo"), barra: o("motivo_barra"), marca: o("motivo_marca") });
        (ui.p.acabado, ui.p.motivos) = (trazo, motivos);
        super::super::acabado::panel(ui, fila.inset(4.0), 17.0, false);
        (ui.p.acabado, ui.p.motivos) = Default::default();
    } else {
        cristal(ui, fila, 17.0, 0.94);
    }
    let cy = fila.center().1;
    if chica {
        let zona = fila.inset(7.0);
        match &track {
            Some(t) => foto(ui, zona, t),
            None => ui.p.icon(icons::MUSIC_NOTE, zona.center().0, cy, 24.0, 1.0, BLANCO),
        }
        return ui.click(fila, explorar("chica"));
    }
    let acento = vivo(colores(ui, &ajustes())[0], 0.70);
    let suena = suena_vinilo(track.as_ref());
    let mut x = fila.x + 28.0;
    for (icono, tam, control) in [(icons::SKIP_PREVIOUS, 24.0, Control::Previous),
        (if suena { icons::PAUSE } else { icons::PLAY_ARROW }, 32.0, Control::PlayPause), (icons::SKIP_NEXT, 24.0, Control::Next)] {
        // Sin nada cargado, play continúa donde te quedaste.
        let accion = if track.is_none() && control == Control::PlayPause { explorar("continuar") } else { Action::Media(control) };
        boton(ui, x, cy, tam, icono, accion);
        x += 40.0;
    }
    let derecha = fila.right() - 262.0;
    let texto_x = x + 34.0;
    let ancho = derecha - texto_x - 10.0;
    let estilo = TextStyle::new(13.5).weight(650.0);
    if let Some(t) = &track {
        foto(ui, Rect::new(x - 14.0, cy - 20.0, 40.0, 40.0), t);
        let nombre = corto(ui, &format!("{} · {}", t.title, t.artist.split(" — ").next().unwrap_or("").trim()), estilo, ancho);
        ui.p.text(&nombre, Rect::new(texto_x, fila.y + 9.0, ancho, 20.0), estilo, BLANCO);
        con_acento(ui, acento, |ui| tiempo_barra(ui, Rect::new(texto_x, fila.y + 31.0, ancho, 18.0)));
    } else {
        centrado(ui, "Elige qué escuchar", Rect::new(texto_x, fila.y, ancho, fila.h), estilo, BLANCO.with_alpha(0.8));
        ui.click(Rect::new(texto_x, fila.y, ancho, fila.h), explorar("abrir"));
    }
    con_acento(ui, acento, |ui| boton_volumen(ui, Rect::new(derecha, cy - 14.0, 124.0, 28.0)));
    for (i, (icono, orden)) in [(icons::SEARCH, "abrir"), (icons::SETTINGS, "ajustes"), (icons::CHEVRON_RIGHT, "chica")].into_iter().enumerate() {
        boton(ui, fila.right() - 104.0 + i as f32 * 38.0, cy, 21.0, icono, explorar(orden));
    }
}

/// El buscador encima del escritorio Música (con cualquiera de los tres diseños).
pub(super) fn sobre_escritorio(ui: &mut Ui, r: Rect) {
    if (solo_audio() && ajustes().barra != "no") || !con(|e| e.abierto) {
        return;
    }
    let (w, h) = if luna_motor::propio() { (560.0, 420.0) } else { (860.0_f32.min(r.w - 40.0), 660.0_f32.min(r.h - 200.0)) };
    panel(ui, Rect::new(r.center().0 - w / 2.0, r.center().1 - h / 2.0 - 30.0, w, h));
}

// ---------------------------------------------------------------- el panel

fn pastilla(ui: &mut Ui, r: Rect, texto: &str, elegida: bool, acento: Color, accion: Action) {
    let sobre = ui.hovered(r);
    ui.p.rect(r, r.h / 2.0, if elegida { acento } else { BLANCO.with_alpha(if sobre { 0.20 } else { 0.09 }) });
    let estilo = TextStyle::new(12.5).weight(650.0).center();
    let texto = corto(ui, texto, estilo, r.w - 14.0);
    centrado(ui, &texto, r, estilo, if elegida { Color::rgba(0.06, 0.06, 0.08, 1.0) } else { BLANCO });
    ui.click(r, accion);
}

/// Pastillas en una fila, cada una del ancho de su texto. Devuelve dónde terminó.
fn pastillas(ui: &mut Ui, mut x: f32, y: f32, tope: f32, acento: Color, lista: &[(String, bool, Action)]) -> f32 {
    for (texto, elegida, accion) in lista {
        let w = ui.p.measure(texto, TextStyle::new(12.5).weight(650.0)).0 + 28.0;
        if x + w > tope {
            break;
        }
        pastilla(ui, Rect::new(x, y, w, 32.0), texto, *elegida, acento, accion.clone());
        x += w + 7.0;
    }
    x
}

fn accion(orden: &str, dato: &str) -> Action {
    Action::LunaWidget(Accion::Explorar(orden.into(), dato.into()))
}

fn panel(ui: &mut Ui, r: Rect) {
    let v = datos("luna_explorar.json");
    let (escribe, en_ajustes, texto, pedido) = con(|e| (e.escribiendo, e.ajustes, e.texto.clone(), e.pedido));
    let nombra = con(|e| e.nombre);
    let acento = vivo(colores(ui, &ajustes())[0], 0.74);
    ui.p.rect(r, 22.0, Color::rgba(0.055, 0.055, 0.072, 0.985));
    ui.p.outline(r, 22.0, 1.0, BLANCO.with_alpha(0.14));
    clic(ui, r, "nada", ""); // un clic en un hueco no toca lo que hay debajo
    let (x, w) = (r.x + 18.0, r.w - 36.0);
    if luna_motor::propio() {
        ui.p.text("Ajustes de la barra", Rect::new(x, r.y + 18.0, w - 40.0, 28.0), TextStyle::new(17.0).weight(700.0), BLANCO);
        boton(ui, r.right() - 34.0, r.y + 32.0, 21.0, icons::CLOSE, explorar("abrir"));
        let resto = Rect::new(x, r.y + 62.0, w, r.h - 76.0);
        ajustar(ui, resto, acento);
        return pastilla(ui, Rect::new(x, r.bottom() - 52.0, w, 38.0), "Cuentas de música", false, acento, accion("cuentas", ""));
    }

    let campo = Rect::new(x, r.y + 16.0, w - 44.0, 42.0);
    ui.p.rect(campo, 21.0, BLANCO.with_alpha(if escribe { 0.15 } else { 0.09 }));
    if escribe {
        ui.p.outline(campo, 21.0, 1.5, acento);
    }
    ui.p.icon(if nombra { icons::ADD } else { icons::SEARCH }, campo.x + 24.0, campo.center().1, 21.0, 1.0, BLANCO.with_alpha(0.7));
    let dentro = Rect::new(campo.x + 44.0, campo.y, campo.w - 150.0, campo.h);
    let estilo = TextStyle::new(15.0).weight(550.0);
    if texto.is_empty() && (nombra || !escribe) {
        centrado(ui, if nombra { "Escribe el nombre de tu playlist" } else { "Busca canciones, artistas o playlists" }, dentro, estilo, BLANCO.with_alpha(0.5));
    } else {
        // Lo último que se escribió siempre se ve.
        let mut visto: String = texto.clone() + if escribe { "|" } else { "" };
        while ui.p.measure(&visto, estilo).0 > dentro.w && visto.chars().count() > 1 {
            visto.remove(0);
        }
        centrado(ui, &visto, dentro, estilo, BLANCO);
    }
    clic(ui, campo, "escribir", "");
    clic(ui, Rect::new(campo.x, campo.y, 44.0, campo.h), "buscar_ya", ""); // la lupa también busca
    pastilla(ui, Rect::new(campo.right() - 92.0, campo.y + 5.0, 87.0, 32.0), if nombra { "Crear" } else { "Buscar" }, !texto.trim().is_empty(), acento, accion("buscar_ya", ""));
    boton(ui, r.right() - 34.0, campo.center().1, 21.0, icons::CLOSE, explorar("abrir"));

    let vista = v["vista"].as_str().unwrap_or("");
    let y = campo.bottom() + 12.0;
    let arriba = [
        ("‹ Volver".into(), false, accion("atras", "")),
        ("Inicio".into(), vista == "inicio" && !en_ajustes, accion("inicio", "")),
        ("Biblioteca".into(), vista == "biblioteca" && !en_ajustes, accion("biblioteca", "")),
        ("+ Playlist".into(), nombra, accion("nueva", "")),
        ("Ajustes".into(), en_ajustes, accion("ajustes", "")),
    ];
    pastillas(ui, x, y, r.right() - 18.0, acento, &arriba);
    let resto = Rect::new(x, y + 44.0, w, r.bottom() - y - 44.0 - 14.0);
    if en_ajustes {
        return ajustar(ui, resto, acento);
    }
    resultados(ui, resto, &v, pedido, acento);
}

fn ajustar(ui: &mut Ui, r: Rect, acento: Color) {
    let a = ajustes();
    let mut y = r.y + 4.0;
    for (titulo, clave, actual, lista) in [("Cuánto gasta", "uso", &a.uso, &USOS[..]), ("La barra musical", "barra", &a.barra, &LUGARES[..]),
                                           ("Luces de la PC", "luces", &a.luces, &[("musica", "Música"), ("pantalla", "Pantalla")][..])] {
        ui.p.text(titulo, Rect::new(r.x, y, r.w, 22.0), TextStyle::new(13.5).weight(650.0), BLANCO.with_alpha(0.8));
        let filas: Vec<_> = lista.iter().map(|(k, n)| ((*n).to_string(), *k == actual.as_str(),
            Action::LunaWidget(Accion::AjusteMusica(clave.into(), (*k).into())))).collect();
        pastillas(ui, r.x, y + 26.0, r.right(), acento, &filas);
        y += 74.0;
    }
    let perfil = datos("luna_musica_perfil.json");
    let ahora = if perfil["perfil"] == "audio" { "Ahora: solo audio, sin video ni efectos.".to_string() } else {
        format!("Ahora: completo, {} y {} cuadros por segundo.", if perfil["video"] == false { "sin video" } else { "con video" },
                perfil["cuadros"].as_u64().unwrap_or(60))
    };
    let estilo = TextStyle::new(12.5);
    for linea in [ahora, "Automático: completo al ver este escritorio; solo audio al trabajar o jugar.".into()].into_iter()
        .chain(luna_vitrina::partir(ui, perfil["motivo"].as_str().unwrap_or(""), estilo, r.w)) {
        ui.p.text(&linea, Rect::new(r.x, y, r.w, 20.0), estilo, BLANCO.with_alpha(0.62));
        y += 21.0;
    }
}

/// Las opciones que Sona da para una canción (o lo que pregunte después), tal cual; tocar una la hace Sona.
fn opciones(ui: &mut Ui, r: Rect, v: &Value, espera: bool, acento: Color) {
    let estilo = TextStyle::new(16.0).weight(700.0);
    let nota = v["nota"].as_str().unwrap_or("");
    let titulo = [nota, v["titulo"].as_str().unwrap_or("")].into_iter().filter(|t| !t.is_empty()).collect::<Vec<_>>().join(" · ");
    let titulo = corto(ui, &titulo, estilo, r.w);
    ui.p.text(&titulo, Rect::new(r.x, r.y, r.w, 26.0), estilo, BLANCO);
    let aviso = if espera { "Un momento…" } else { v["mensaje"].as_str().unwrap_or("") };
    centrado(ui, aviso, Rect::new(r.x, r.y + 26.0, r.w, 22.0), TextStyle::new(12.5).weight(600.0), acento);
    let ancho = (r.w - 10.0) / 2.0;
    for (i, o) in v["items"].as_array().into_iter().flatten().enumerate() {
        let f = Rect::new(r.x + (i % 2) as f32 * (ancho + 10.0), r.y + 56.0 + (i / 2) as f32 * 50.0, ancho, 42.0);
        if f.bottom() > r.bottom() {
            break;
        }
        // Una playlist nueva necesita su nombre: se escribe arriba.
        let id = o["id"].as_str().unwrap_or("");
        let que = if id == "New playlist" { accion("nueva", "") } else { accion("opcion", id) };
        pastilla(ui, f, o["titulo"].as_str().unwrap_or(id), false, acento, que);
    }
}

fn resultados(ui: &mut Ui, r: Rect, v: &Value, pedido: Option<(u64, Instant)>, acento: Color) {
    let mut y = r.y;
    let espera = pedido.is_some_and(|(n, t)| (v["n"].as_u64() != Some(n) || v["estado"] == "cargando") && t.elapsed() < Duration::from_secs(40));
    if v["vista"] == "menu" {
        return opciones(ui, r, v, espera, acento);
    }
    let filtros: Vec<_> = v["filtros"].as_array().into_iter().flatten().filter_map(|f| f.as_str()).map(|f| {
        let nombre = match f { "todo" => "Todo", "canciones" => "Canciones", "albumes" => "Álbumes", "artistas" => "Artistas", "videos" => "Videos", _ => "Playlists" };
        (nombre.to_string(), v["filtro"].as_str().unwrap_or("todo") == f, accion("filtro", f))
    }).collect();
    let perfil = &v["perfil"];
    let de = |k: &str| perfil[k].as_str().unwrap_or("");
    if !de("titulo").is_empty() {
        // El perfil: su foto, su nombre y qué es; debajo, su música.
        let foto = Rect::new(r.x, y, 76.0, 76.0);
        let radio = if de("tipo") == "Artista" { 38.0 } else { 10.0 };
        portada(ui, portada_de(de("portada")).as_ref(), &format!("luna_perfil:{}", de("portada")), foto, radio);
        let (e1, e2) = (TextStyle::new(22.0).weight(750.0), TextStyle::new(12.5));
        let botones = v["todo"] == true;
        let ancho = r.right() - foto.right() - 16.0 - if botones { 250.0 } else { 0.0 };
        let (titulo, detalle) = (corto(ui, de("titulo"), e1, ancho), [de("tipo"), de("detalle")].into_iter().filter(|t| !t.is_empty()).collect::<Vec<_>>().join(" · "));
        let detalle = corto(ui, &detalle, e2, ancho);
        ui.p.text(&titulo, Rect::new(foto.right() + 16.0, y + 14.0, ancho, 30.0), e1, BLANCO);
        ui.p.text(&detalle, Rect::new(foto.right() + 16.0, y + 45.0, ancho, 18.0), e2, BLANCO.with_alpha(0.6));
        if botones {
            pastillas(ui, r.right() - 236.0, y + 22.0, r.right() + 1.0, acento, &[("Reproducir todo".into(), true, accion("todo", "")),
                                                                                ("Mezclar".into(), false, accion("mezclar", ""))]);
        }
        y += 88.0;
        // De un artista: sus canciones, álbumes, videos… cada cosa por su lado.
        let mut tipos: Vec<&str> = Vec::new();
        for t in v["items"].as_array().into_iter().flatten().filter_map(|i| i["tipo"].as_str()) {
            if !tipos.contains(&t) { tipos.push(t); }
        }
        if de("tipo") == "Artista" && tipos.len() > 1 {
            let elegido = con(|e| e.tipo.clone());
            let mut filas = vec![("Todo".to_string(), elegido.is_empty(), accion("tipo", ""))];
            filas.extend(tipos.iter().map(|t| (plural(t), elegido == *t, accion("tipo", t))));
            pastillas(ui, r.x, y, r.right(), acento, &filas);
            y += 42.0;
        }
    } else if !filtros.is_empty() {
        pastillas(ui, r.x, y, r.right(), acento, &filtros);
        y += 42.0;
    } else if v["todo"] == true {
        let fin = pastillas(ui, r.x, y, r.right(), acento, &[("Reproducir todo".into(), true, accion("todo", "")),
                                                          ("Mezclar".into(), false, accion("mezclar", ""))]);
        let estilo = TextStyle::new(14.5).weight(700.0);
        let titulo = corto(ui, v["titulo"].as_str().unwrap_or(""), estilo, r.right() - fin - 14.0);
        centrado(ui, &titulo, Rect::new(fin + 10.0, y, r.right() - fin - 10.0, 32.0), estilo, BLANCO);
        y += 42.0;
    }
    // Lo que se pidió y todavía no contesta (o el error que haya dado).
    let aviso = if espera { Some("Buscando…") } else { v["mensaje"].as_str().filter(|t| !t.is_empty()) };
    if let Some(aviso) = aviso {
        centrado(ui, aviso, Rect::new(r.x, y, r.w, 30.0), TextStyle::new(13.5).weight(600.0).center(), acento);
        y += 34.0;
    }
    if v["entrar"] == true {
        pastilla(ui, Rect::new(r.x, y, r.w, 40.0), "Inicia sesión para escuchar completo", true, acento, accion("entrar", ""));
        y += 48.0;
    }
    if let Some(ultima) = v["ultima"].as_str().filter(|t| !t.is_empty()) && !suena_vinilo(ui.state.media.as_ref()) {
        pastilla(ui, Rect::new(r.x, y, r.w, 40.0), &format!("Continuar: {ultima}"), false, acento, accion("continuar", ""));
        y += 48.0;
    }
    let tipo = con(|e| e.tipo.clone());
    let items: Vec<&Value> = v["items"].as_array().into_iter().flatten().filter(|i| tipo.is_empty() || i["tipo"] == tipo.as_str()).collect();
    if items.is_empty() && aviso.is_none() {
        let nada = if v["vista"] == "biblioteca" { "Tu biblioteca no tiene playlists todavía" } else { "Sin resultados: busca algo arriba" };
        centrado(ui, nada, Rect::new(r.x, y + 20.0, r.w, 30.0), TextStyle::new(14.0).center(), BLANCO.with_alpha(0.6));
        return;
    }
    let caben = (((r.bottom() - y) / FILA).floor() as usize).max(1);
    let total = items.len() + usize::from(v["mas"] == true);
    let desde = con(|e| {
        e.desde = e.desde.min(total.saturating_sub(caben) as i32);
        e.desde as usize
    });
    let zona = Rect::new(r.x, y, r.w, r.bottom() - y);
    // Antes que las filas: Moon le da el clic a lo último que se puso, y encima de ellas la ruedita se los quedaba todos.
    ui.scroll(zona, accion("rueda", "0"));
    let en_sona = v["plataforma"] == "sona";
    for (i, fila) in (desde..total.min(desde + caben)).enumerate() {
        let f = Rect::new(r.x, y + i as f32 * FILA, r.w - 8.0, FILA - 4.0);
        let sobre = ui.hovered(f);
        if sobre {
            ui.p.rect(f, 12.0, BLANCO.with_alpha(0.09));
        }
        let Some(item) = items.get(fila) else {
            pastilla(ui, Rect::new(f.x, f.y + 7.0, f.w, 38.0), "Ver las siguientes", false, acento, accion("mas", ""));
            continue;
        };
        let dato = |k: &str| item[k].as_str().unwrap_or("");
        let foto = Rect::new(f.x + 6.0, f.y + 5.0, 44.0, 44.0);
        portada(ui, portada_de(dato("portada")).as_ref(), &format!("luna_explorar:{}", dato("portada")), foto,
                if dato("tipo") == "Artista" { 22.0 } else { 8.0 });
        if sobre && matches!(dato("tipo"), "Canción" | "Video" | "Episodio") {
            ui.p.rect(foto, 8.0, Color::rgba(0.0, 0.0, 0.0, 0.5));
            ui.p.icon(icons::PLAY_ARROW, foto.center().0, foto.center().1, 28.0, 1.0, BLANCO);
        }
        let (tx, ancho) = (foto.right() + 12.0, f.right() - foto.right() - 110.0);
        let (e1, e2) = (TextStyle::new(14.0).weight(650.0), TextStyle::new(12.0));
        let titulo = corto(ui, dato("titulo"), e1, ancho);
        ui.p.text(&titulo, Rect::new(tx, f.y + 7.0, ancho, 20.0), e1, BLANCO);
        let detalle = [dato("tipo"), dato("detalle")].into_iter().filter(|t| !t.is_empty()).collect::<Vec<_>>().join(" · ");
        let detalle = corto(ui, &detalle, e2, ancho);
        ui.p.text(&detalle, Rect::new(tx, f.y + 28.0, ancho, 18.0), e2, BLANCO.with_alpha(0.6));
        centrado(ui, dato("dura"), Rect::new(f.right() - 84.0, f.y, 44.0, f.h), e2, BLANCO.with_alpha(0.6));
        clic(ui, f, "item", dato("id"));
        if en_sona {
            // Los tres puntos: lo que Sona deja hacer con ella.
            let b = Rect::new(f.right() - 38.0, f.center().1 - 18.0, 36.0, 36.0);
            let color = BLANCO.with_alpha(if ui.hovered(b) { 1.0 } else { 0.7 });
            for d in [-6.0, 0.0, 6.0] {
                ui.p.rect(Rect::new(b.center().0 - 1.75, b.center().1 + d - 1.75, 3.5, 3.5), 1.75, color);
            }
            clic(ui, b, "menu", dato("id"));
        }
    }
    if total > caben {
        let alto = zona.h * caben as f32 / total as f32;
        let baja = (zona.h - alto) * desde as f32 / (total - caben) as f32;
        ui.p.rect(Rect::new(zona.right() - 3.0, zona.y + baja, 3.0, alto), 1.5, BLANCO.with_alpha(0.28));
    }
}

fn plural(tipo: &str) -> String {
    match tipo { "Canción" => "Canciones".into(), "EP" => "EP".into(), "Radio" => "Radios".into(), t => format!("{t}s") }
}

/// ¿Se puede adelantar aunque Windows diga que no? (solo Sona: lo hace Luna).
pub(super) fn adelanta(track: &Track) -> bool {
    track.can_seek || es_sona(&track.app)
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn el_perfil_decide_cuadros_y_video() {
        let p = |t: &str| leer_perfil(&serde_json::from_str(t).unwrap());
        assert_eq!(p(r#"{"perfil":"completo","video":true,"cuadros":60}"#), (false, true, 15));
        assert_eq!(p(r#"{"perfil":"audio","video":false,"cuadros":20}"#), (true, false, 50));
        assert_eq!(p("{}"), (false, true, 15)); // sin perfil todavía: como siempre
    }

    #[test]
    fn la_lupa_sin_texto_deja_escribir() {
        con(|e| (e.texto, e.escribiendo) = ("  ".into(), false));
        hacer("buscar_ya", "");
        assert!(escribiendo());
        con(|e| (e.texto, e.escribiendo) = (String::new(), false));
    }

    #[test]
    fn se_escribe_solo_cuando_toca_y_la_barra_cabe() {
        assert!(!tecla(0x41, false, || None) && !caracter('a'));
        con(|e| e.escribiendo = true);
        "ñandú de mar".chars().for_each(|c| assert!(caracter(c)));
        assert!(tecla(0x08, true, || None));
        assert_eq!(con(|e| e.texto.clone()), "ñandú de ");
        assert!(tecla(0x56, true, || Some("la\r\nluna".into())) && tecla(0x08, false, || None));
        assert_eq!(con(|e| e.texto.clone()), "ñandú de la  lun");
        assert!(tecla(0x1B, false, || None) && !escribiendo());
        for (w, h) in [(1366.0, 720.0), (1920.0, 1040.0), (700.0, 500.0)] {
            for abierto in [false, true] {
                con(|e| e.abierto = abierto);
                let (area, b) = (Rect::new(0.0, 0.0, w, h), lugar_barra(Rect::new(0.0, 0.0, w, h)));
                assert!(b.x >= 0.0 && b.y >= 0.0 && b.right() <= area.right() && b.bottom() <= area.bottom(), "{w}x{h}");
            }
        }
        con(|e| (e.abierto, e.texto) = (false, String::new()));
    }

    /// MOON_FOTOS=<carpeta>: la barra y el buscador, para verlos sin tocar el escritorio.
    #[test]
    #[ignore = "cambia LOCALAPPDATA: córrela sola"]
    fn fotos_barra() {
        let Some(salida) = std::env::var_os("MOON_FOTOS").map(std::path::PathBuf::from) else { return };
        let datos_en = salida.join("datos").join("Norbanner");
        std::fs::create_dir_all(&datos_en).unwrap();
        // SAFETY: esta prueba corre sola, en un solo hilo.
        unsafe { std::env::set_var("LOCALAPPDATA", salida.join("datos")) };
        if let Some(real) = std::env::var_os("MOON_EXPLORAR") {
            std::fs::copy(real, datos_en.join("luna_explorar.json")).unwrap();
        }
        std::fs::write(datos_en.join("luna_musica_perfil.json"),
            r#"{"perfil":"audio","video":true,"cuadros":60,"motivo":"La tarjeta dedicada y el procesador tienen de sobra para el video y 60 cuadros."}"#).unwrap();
        let gpu = crate::render::Gpu::new().unwrap();
        let mut track = Track::de_muestra(None);
        (track.app, track.title) = ("Sona.exe".into(), "Canción de prueba con un nombre bastante largo".into());
        let state = crate::state::SystemState { media: Some(track), ..Default::default() };
        let config = moon_config::Config::default();
        let pal = moon_theme::Theme::from_source(0x6a_2cf5, true, moon_theme::Variant::Vibrant).palette;
        let tokens = crate::tokens::Tokens::for_scale(&config, 1.0);
        let casos: [(&str, fn(&mut Estado)); 4] = [("barra", |_| {}), ("barra-chica", |e| e.chica = true), ("barra-buscar", |e| e.abierto = true),
            ("barra-ajustes", |e| (e.abierto, e.ajustes) = (true, true))];
        for (nombre, pon) in casos {
            con(|e| { (e.abierto, e.ajustes, e.chica) = (false, false, false); pon(e); });
            let b = lugar_barra(Rect::new(0.0, 0.0, 1920.0, 1040.0));
            let (w, h) = (b.w as u32, b.h as u32);
            let mut hits = Vec::new();
            let pixeles = gpu.picture(w, h, 96.0, |p| {
                let mut ui = Ui { p, pal: &pal, t: &tokens, config: &config, state: &state, hits: &mut hits, pointer: None, pressed: false,
                    now: Instant::now(), layer: pal.surface_container };
                dibujar_barra(&mut ui, Rect::new(0.0, 0.0, b.w, b.h));
            }).unwrap();
            if nombre == "barra-buscar" && !luna_motor::propio() {
                // 2026-12-23: la zona de la ruedita tapaba las filas y ningún resultado se podía tocar.
                let clics: Vec<_> = hits.iter().filter(|h| matches!(&h.kind, crate::ui::HitKind::Click(Action::LunaWidget(Accion::Explorar(o, _))) if o == "item" || o == "opcion")).collect();
                assert!(!clics.is_empty());
                for fila in clics {
                    let (x, y) = (fila.rect.x + 200.0, fila.rect.center().1);
                    let arriba = hits.iter().rev().find(|h| h.rect.contains(x, y)).unwrap();
                    assert!(matches!(arriba.kind, crate::ui::HitKind::Click(_)) && arriba.rect.y == fila.rect.y, "una fila no recibe su clic");
                }
            }
            let mut bmp = b"BM".to_vec();
            for n in [54 + pixeles.len() as u32, 0, 54, 40, w, (h as i32).wrapping_neg() as u32, 1 | (32 << 16), 0, pixeles.len() as u32, 0, 0, 0, 0] {
                bmp.extend(n.to_le_bytes());
            }
            bmp.extend(pixeles);
            std::fs::write(salida.join(format!("{nombre}.bmp")), bmp).unwrap();
        }
    }
}
