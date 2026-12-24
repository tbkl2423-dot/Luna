//! Construir (2026-12-21, usuario: "construir es un botón y me debe dejar construir en el escritorio, no en el
//! sistema de Moon"): una tira sobre el escritorio de verdad. Moon (el shell) pone el escritorio en edición y ahí se
//! mueven las piezas; esta ventana solo lleva las herramientas. Mientras está abierta deja `en_obra.json` con su
//! proceso, para que Luna no cambie el escritorio.

use std::{
    env, fs,
    path::PathBuf,
    sync::Mutex,
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

use moon_shell::shell_link;
use tauri::{
    AppHandle, Emitter, LogicalPosition, LogicalSize, Manager, WebviewUrl, WebviewWindowBuilder,
    WindowEvent,
};

pub const ABRIR: &str = "--construir";
pub const TERMINAR: &str = "--construir-fin";
const VENTANA: &str = "construir";
/// El shell busca este título: si la tira se cierra de golpe, él sale de la obra.
const TITULO: &str = "Moon Construir";
const ANCHO: f64 = 1240.0;
const ALTO: f64 = 372.0;
/// Lo que queda libre entre la tira y la orilla de la pantalla.
const ORILLA: f64 = 14.0;

fn archivo(nombre: &str) -> PathBuf {
    PathBuf::from(env::var_os("LOCALAPPDATA").unwrap_or_default())
        .join("Norbanner")
        .join(nombre)
}

/// Abre la tira (o la trae al frente). Se ve cuando su página está lista (`construir_listo`).
pub fn abrir(app: &AppHandle) {
    if let Some(ventana) = app.get_webview_window(VENTANA) {
        let _ = ventana.set_focus();
        return;
    }
    let mut obra = WebviewWindowBuilder::new(app, VENTANA, WebviewUrl::App("index.html".into()))
        .title(TITULO)
        .decorations(false)
        .transparent(true)
        .shadow(false)
        .always_on_top(true)
        .skip_taskbar(true)
        .min_inner_size(560.0, 44.0)
        .visible(false);
    if let Ok(Some(monitor)) = app.primary_monitor() {
        let escala = monitor.scale_factor();
        let area = monitor.work_area();
        let sitio: LogicalPosition<f64> = area.position.to_logical(escala);
        let mide: LogicalSize<f64> = area.size.to_logical(escala);
        let ancho = ANCHO.min(mide.width - 40.0);
        obra = obra.inner_size(ancho, ALTO).position(
            sitio.x + (mide.width - ancho) / 2.0,
            sitio.y + mide.height - ALTO - ORILLA,
        );
    }
    match obra.build() {
        Ok(ventana) => {
            ventana.on_window_event(|evento| {
                if matches!(evento, WindowEvent::Destroyed) {
                    let _ = fs::remove_file(archivo("en_obra.json"));
                    let _ = shell_link::send("desktop edit off");
                }
            });
            if let Some(panel) = app.get_webview_window("main") {
                let _ = panel.close();
            }
        }
        Err(error) => eprintln!("moon-settings: Construir: {error}"),
    }
}

/// «Terminar» pedido desde el escritorio: la tira guarda y se cierra. `false` si no está abierta.
pub fn terminar(app: &AppHandle) -> bool {
    app.get_webview_window(VENTANA).is_some() && app.emit_to(VENTANA, "construir-terminar", ()).is_ok()
}

/// El botón Construir del panel. Asíncrono: en Windows, crear una ventana desde un comando directo se traba.
#[tauri::command]
pub async fn construir_abrir(app: AppHandle) {
    abrir(&app);
}

/// La página ya cargó: empieza la obra y se enseña la tira.
#[tauri::command]
pub async fn construir_listo(app: AppHandle) -> Result<(), String> {
    let ventana = app.get_webview_window(VENTANA).ok_or("Construir ya se cerró")?;
    // Lo que se eligió la vez pasada ya no cuenta.
    let _ = fs::remove_file(archivo("luna_construir.json"));
    let marca = format!("{{\"pid\": {}}}", std::process::id());
    fs::write(archivo("en_obra.json"), marca).map_err(|error| error.to_string())?;
    let puesto = shell_link::send("desktop edit panel") == Some(1);
    let _ = ventana.show();
    let _ = ventana.set_focus();
    if puesto { Ok(()) } else { Err("Moon no está abierto: ábrelo y vuelve a entrar a Construir.".into()) }
}

/// Lo que se eligió en el escritorio (lo escribe el shell): la pieza (`foco`) o una de las barras (`zona`, con un
/// número que sube en cada clic). `None`: todavía nada, o se está escribiendo.
#[tauri::command]
pub fn construir_foco() -> Option<serde_json::Value> {
    serde_json::from_str(&fs::read_to_string(archivo("luna_construir.json")).ok()?).ok()
}

/// Lo de Música (`luna_musica.json`, el mismo que cambia el engrane del escritorio). Sin `cambios`, solo lo lee; con ellos los
/// junta con lo que hay, o los deja en su lugar si van `entero`s. Moon lo revisa varias veces por segundo.
#[tauri::command]
pub async fn construir_musica(cambios: Option<serde_json::Value>, entero: bool) -> Result<serde_json::Value, String> {
    static UNO_A_LA_VEZ: Mutex<()> = Mutex::new(());
    let _turno = UNO_A_LA_VEZ.lock().map_err(|error| error.to_string())?;
    let ruta = archivo("luna_musica.json");
    let hay = match fs::read_to_string(&ruta) {
        Ok(texto) => serde_json::from_str(texto.trim_start_matches('\u{feff}')).map_err(|error| error.to_string())?,
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => serde_json::json!({}),
        Err(error) => return Err(error.to_string()),
    };
    let Some(cambios) = cambios.filter(serde_json::Value::is_object) else { return Ok(hay) };
    let queda = if entero { cambios } else { juntar(hay, cambios) };
    let nuevo = ruta.with_extension("construir.tmp");
    let texto = serde_json::to_string_pretty(&queda).map_err(|error| error.to_string())?;
    fs::write(&nuevo, texto).and_then(|()| fs::rename(&nuevo, &ruta)).map_err(|error| error.to_string())?;
    Ok(queda)
}

/// `b` sobre `a`; los grupos se juntan por dentro.
fn juntar(a: serde_json::Value, b: serde_json::Value) -> serde_json::Value {
    use serde_json::Value::Object;
    match (a, b) {
        (Object(mut a), Object(b)) => {
            for (k, v) in b {
                let antes = a.remove(&k).unwrap_or(serde_json::Value::Null);
                a.insert(k, juntar(antes, v));
            }
            Object(a)
        }
        (_, b) => b,
    }
}

/// La barra que se está cambiando: Moon la deja a la vista mientras tanto ("none" = ninguna).
#[tauri::command]
pub async fn construir_zona(zona: String) {
    if matches!(zona.as_str(), "barra" | "cambiador" | "none") {
        let _ = shell_link::send(&format!("desktop zone {zona}"));
    }
}

/// Fotos de diseños o de letras, dibujadas por Moon tal como quedan en el escritorio (`app/estudio.rs` del shell). Cada una
/// llega como imagen, o `None` si no se pudo.
#[tauri::command]
pub async fn construir_disenos(fotos: Vec<serde_json::Value>) -> Result<Vec<Option<String>>, String> {
    static UNO_A_LA_VEZ: Mutex<()> = Mutex::new(());
    tauri::async_runtime::spawn_blocking(move || {
        let _turno = UNO_A_LA_VEZ.lock().map_err(|error| error.to_string())?;
        let id = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map_or(0, |t| t.as_millis() as u32);
        let pedido = serde_json::json!({ "id": id, "fotos": fotos });
        fs::write(archivo("disenos.json"), pedido.to_string()).map_err(|error| error.to_string())?;
        if shell_link::send("desktop designs") != Some(1) {
            return Err("Moon no contestó".to_string());
        }
        // El shell lo hace en su turno: se espera su respuesta, la que lleva este número.
        let limite = Instant::now() + Duration::from_secs(6);
        while Instant::now() < limite {
            if let Ok(datos) = fs::read(archivo("disenos.bin"))
                && datos.get(..4) == Some(&id.to_le_bytes()[..])
            {
                return leer_fotos(&datos).ok_or_else(|| "la respuesta de Moon llegó incompleta".to_string());
            }
            thread::sleep(Duration::from_millis(25));
        }
        Err("Moon tardó demasiado en dibujar".to_string())
    })
    .await
    .map_err(|error| error.to_string())?
}

fn leer_fotos(datos: &[u8]) -> Option<Vec<Option<String>>> {
    let numero = |en: usize| Some(u32::from_le_bytes(datos.get(en..en + 4)?.try_into().ok()?));
    let mut en = 8;
    let mut fotos = Vec::new();
    for _ in 0..numero(4)? {
        let (ancho, alto) = (numero(en)?, numero(en + 4)?);
        en += 8;
        let largo = (ancho as usize).checked_mul(alto as usize)?.checked_mul(4)?;
        let bgra = datos.get(en..en.checked_add(largo)?)?;
        en += largo;
        fotos.push(if largo == 0 { None } else { imagen(ancho, alto, bgra) });
    }
    Some(fotos)
}

fn imagen(ancho: u32, alto: u32, bgra: &[u8]) -> Option<String> {
    use base64::Engine;
    let rgb: Vec<u8> = bgra.chunks_exact(4).flat_map(|p| [p[2], p[1], p[0]]).collect();
    let mut bytes = Vec::new();
    {
        let mut encoder = png::Encoder::new(&mut bytes, ancho, alto);
        encoder.set_color(png::ColorType::Rgb);
        encoder.set_depth(png::BitDepth::Eight);
        encoder.set_compression(png::Compression::Fast);
        encoder.write_header().ok()?.write_image_data(&rgb).ok()?;
    }
    Some(format!("data:image/png;base64,{}", base64::engine::general_purpose::STANDARD.encode(bytes)))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn un_cambio_de_musica_no_borra_lo_demas() {
        let hay = serde_json::json!({"estilo": "vitrina", "vitrina": {"letra": "pez", "oscuro": 15}, "mover": {"cola_x": 4}});
        let queda = juntar(hay, serde_json::json!({"vitrina": {"oscuro": 30}, "mover": {"cola_y": 2}, "reloj": false}));
        assert_eq!(queda, serde_json::json!({"estilo": "vitrina", "vitrina": {"letra": "pez", "oscuro": 30}, "mover": {"cola_x": 4, "cola_y": 2}, "reloj": false}));
    }

    #[test]
    fn lee_las_fotos_y_no_se_cae_si_vienen_a_medias() {
        let mut datos = Vec::new();
        for n in [7u32, 2, 2, 1] {
            datos.extend(n.to_le_bytes());
        }
        datos.extend([0, 0, 255, 255, 255, 0, 0, 255]);
        datos.extend([0; 8]);
        let fotos = leer_fotos(&datos).expect("completa");
        assert!(fotos[0].as_deref().is_some_and(|f| f.starts_with("data:image/png;base64,")));
        assert_eq!(fotos[1], None);
        assert!(leer_fotos(&datos[..20]).is_none());
        assert!(leer_fotos(&[1, 2, 3]).is_none());
    }
}

/// Lleva la tira arriba o abajo de la pantalla, para ver lo que tapaba.
#[tauri::command]
pub async fn construir_lugar(app: AppHandle, arriba: bool) -> Result<(), String> {
    let ventana = app.get_webview_window(VENTANA).ok_or("Construir ya se cerró")?;
    let hacer = || -> tauri::Result<()> {
        let Some(monitor) = ventana.current_monitor()? else {
            return Ok(());
        };
        let escala = monitor.scale_factor();
        let area = monitor.work_area();
        let sitio: LogicalPosition<f64> = area.position.to_logical(escala);
        let pantalla: LogicalSize<f64> = area.size.to_logical(escala);
        let mide: LogicalSize<f64> = ventana.outer_size()?.to_logical(escala);
        let y = if arriba { sitio.y + ORILLA } else { sitio.y + pantalla.height - mide.height - ORILLA };
        ventana.set_position(LogicalPosition::new(sitio.x + (pantalla.width - mide.width) / 2.0, y))
    };
    hacer().map_err(|error| error.to_string())
}

/// Elige una pieza en el escritorio (o ninguna).
#[tauri::command]
pub async fn construir_elegir(pieza: Option<usize>) {
    let cual = pieza.map_or_else(|| "none".to_string(), |n| n.to_string());
    let _ = fs::write(
        archivo("luna_construir.json"),
        format!("{{\"foco\":{}}}", pieza.map_or_else(|| "null".to_string(), |n| n.to_string())),
    );
    let _ = shell_link::send(&format!("desktop select {cual}"));
}

/// Encoge la tira a su renglón de arriba, o la devuelve a su alto. Abajo de la pantalla no se mueve su orilla de abajo;
/// arriba, la de arriba.
#[tauri::command]
pub async fn construir_alto(app: AppHandle, alto: Option<f64>, arriba: Option<bool>) -> Result<(), String> {
    let ventana = app.get_webview_window(VENTANA).ok_or("Construir ya se cerró")?;
    let hacer = || -> tauri::Result<()> {
        let escala = ventana.scale_factor()?;
        let mide: LogicalSize<f64> = ventana.outer_size()?.to_logical(escala);
        let sitio: LogicalPosition<f64> = ventana.outer_position()?.to_logical(escala);
        let alto = alto.unwrap_or(ALTO).clamp(44.0, 900.0);
        ventana.set_size(LogicalSize::new(mide.width, alto))?;
        if arriba == Some(true) {
            return Ok(());
        }
        ventana.set_position(LogicalPosition::new(sitio.x, (sitio.y + mide.height - alto).max(0.0)))
    };
    hacer().map_err(|error| error.to_string())
}

/// Acaba la obra: el escritorio sale de edición y la tira se va.
#[tauri::command]
pub async fn construir_cerrar(app: AppHandle) {
    if let Some(ventana) = app.get_webview_window(VENTANA) {
        let _ = ventana.destroy();
    }
}
