//! Construir (2026-12-21, usuario: "construir es un botón y me debe dejar construir en el escritorio, no en el
//! sistema de Moon"): una tira sobre el escritorio de verdad. Moon (el shell) pone el escritorio en edición y ahí se
//! mueven las piezas; esta ventana solo lleva las herramientas. Mientras está abierta deja `en_obra.json` con su
//! proceso, para que Luna no cambie el escritorio.

use std::{env, fs, path::PathBuf};

use norbanner_shell::shell_link;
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
const ALTO: f64 = 330.0;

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
            sitio.y + mide.height - ALTO - 14.0,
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
        Err(error) => eprintln!("norbanner-settings: Construir: {error}"),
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
    let marca = format!("{{\"pid\": {}}}", std::process::id());
    fs::write(archivo("en_obra.json"), marca).map_err(|error| error.to_string())?;
    let puesto = shell_link::send("desktop edit panel") == Some(1);
    let _ = ventana.show();
    let _ = ventana.set_focus();
    if puesto { Ok(()) } else { Err("Moon no está abierto: ábrelo y vuelve a entrar a Construir.".into()) }
}

/// Qué pieza está elegida en el escritorio (la escribe el shell).
#[tauri::command]
pub fn construir_foco() -> Option<usize> {
    let texto = fs::read_to_string(archivo("luna_construir.json")).ok()?;
    let dato: serde_json::Value = serde_json::from_str(&texto).ok()?;
    usize::try_from(dato["foco"].as_u64()?).ok()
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

/// Encoge la tira a su renglón de arriba, o la devuelve a su alto. La orilla de abajo no se mueve.
#[tauri::command]
pub async fn construir_alto(app: AppHandle, alto: Option<f64>) -> Result<(), String> {
    let ventana = app.get_webview_window(VENTANA).ok_or("Construir ya se cerró")?;
    let hacer = || -> tauri::Result<()> {
        let escala = ventana.scale_factor()?;
        let mide: LogicalSize<f64> = ventana.outer_size()?.to_logical(escala);
        let sitio: LogicalPosition<f64> = ventana.outer_position()?.to_logical(escala);
        let alto = alto.unwrap_or(ALTO).clamp(44.0, 900.0);
        ventana.set_size(LogicalSize::new(mide.width, alto))?;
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
