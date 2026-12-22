//! Luna System (2026-12-15): la página "Luna" del panel habla con Luna por su línea de comandos
//! (`python -m luna panel-luna ...`). Lo escribió Luna (E:\Luna\Sistema\luna\norbanner_panel) y se copia al
//! código de Norbanner cada vez que Luna lo compila con sus parches.
//!
//! Dónde está Luna lo dice `%LOCALAPPDATA%\Norbanner\luna.json` (lo escribe Luna al instalar). El texto
//! del usuario va como UN argumento al proceso (sin cmd.exe): no se interpreta como comando.

use std::{
    env, fs,
    os::windows::process::CommandExt,
    path::PathBuf,
    process::{Command, Stdio},
};

use serde::Deserialize;

const CREATE_NO_WINDOW: u32 = 0x0800_0000;
/// La última línea de Luna que empieza así trae la respuesta en JSON.
const MARCA: &str = "@@LUNA@@";

#[derive(Deserialize)]
struct DondeLuna {
    python: PathBuf,
    raiz: PathBuf,
}

fn donde_luna() -> Result<DondeLuna, String> {
    let ruta = PathBuf::from(env::var_os("LOCALAPPDATA").unwrap_or_default())
        .join("Norbanner")
        .join("luna.json");
    let texto = fs::read_to_string(&ruta)
        .map_err(|error| format!("No encontré a Luna ({}): {error}", ruta.display()))?;
    serde_json::from_str(&texto).map_err(|error| format!("luna.json no se entiende: {error}"))
}

fn correr(args: Vec<String>) -> Result<serde_json::Value, String> {
    let luna = donde_luna()?;
    let salida = Command::new(&luna.python)
        .args(["-m", "luna", "panel-luna"])
        .args(&args)
        .current_dir(&luna.raiz)
        .env("PYTHONPATH", &luna.raiz)
        .env("PYTHONIOENCODING", "utf-8")
        .stdin(Stdio::null())
        .creation_flags(CREATE_NO_WINDOW)
        .output()
        .map_err(|error| format!("No pude abrir a Luna: {error}"))?;
    let texto = String::from_utf8_lossy(&salida.stdout);
    let Some(linea) = texto.lines().rev().find_map(|l| l.strip_prefix(MARCA)) else {
        let error = String::from_utf8_lossy(&salida.stderr);
        let fin: Vec<&str> = error.lines().rev().take(4).collect();
        return Err(format!(
            "Luna no respondió.\n{}",
            fin.into_iter().rev().collect::<Vec<_>>().join("\n")
        ));
    };
    serde_json::from_str(linea).map_err(|error| format!("La respuesta de Luna no se entiende: {error}"))
}

async fn en_segundo_plano(args: Vec<String>) -> Result<serde_json::Value, String> {
    tauri::async_runtime::spawn_blocking(move || correr(args))
        .await
        .map_err(|error| error.to_string())?
}

/// Luna arma (y su verificador revisa) el plan para `peticion`, sin aplicar nada.
#[tauri::command]
pub async fn luna_plan(peticion: String) -> Result<serde_json::Value, String> {
    en_segundo_plano(vec!["plan".into(), peticion]).await
}

/// Aplica el plan `id` que el usuario vio y aprobó con el botón Aplicar.
#[tauri::command]
pub async fn luna_aplicar(id: String) -> Result<serde_json::Value, String> {
    en_segundo_plano(vec!["aplicar".into(), id]).await
}

/// Tarjeta Luces (2026-12-16): estado, modo y ajustes de las luces LED. `args` va tal cual a
/// `panel-luna luces ...` (cada uno es UN argumento del proceso, sin shell).
#[tauri::command]
pub async fn luna_luces(args: Vec<String>) -> Result<serde_json::Value, String> {
    let mut todo = vec!["luces".to_string()];
    todo.extend(args);
    en_segundo_plano(todo).await
}

/// Tarjeta Ventiladores (2026-12-16): perfil de FanControl que elige Luna. `args` va tal cual a
/// `panel-luna ventiladores ...`.
#[tauri::command]
pub async fn luna_ventiladores(args: Vec<String>) -> Result<serde_json::Value, String> {
    let mut todo = vec!["ventiladores".to_string()];
    todo.extend(args);
    en_segundo_plano(todo).await
}

// ---------------------------------------------------------------- Moon (2026-12-20)
// Usuario: "moon es una IA, así que el panel debe ser solo un chat, estadísticas del equipo, etc.".

fn carpeta_norbanner() -> PathBuf {
    PathBuf::from(env::var_os("LOCALAPPDATA").unwrap_or_default()).join("Norbanner")
}

fn leer_json(nombre: &str) -> serde_json::Value {
    fs::read_to_string(carpeta_norbanner().join(nombre))
        .ok()
        .and_then(|texto| serde_json::from_str(&texto).ok())
        .unwrap_or(serde_json::Value::Null)
}

/// Manda un mensaje al chat (el mismo del widget del escritorio) y espera las respuestas. Mientras tanto la
/// página lee `luna_chat_leer` para ver quién está escribiendo.
#[tauri::command]
pub async fn luna_chat(texto: String) -> Result<serde_json::Value, String> {
    en_segundo_plano(vec!["chat".into(), "enviar".into(), texto]).await
}

/// Elige a quién le hablas: Luna, un agente o Todos.
#[tauri::command]
pub async fn luna_chat_para(nombre: String) -> Result<serde_json::Value, String> {
    en_segundo_plano(vec!["chat".into(), "para".into(), nombre]).await
}

/// Registro de agentes ("agrega el registro de agentes para usar un solo chat"): `["registros"]` = la lista,
/// `["registro", archivo]` = una conversación (Claude Code, Codex, Grok, Luna...). Solo lectura.
#[tauri::command]
pub async fn luna_chat_registros(args: Vec<String>) -> Result<serde_json::Value, String> {
    let mut todo = vec!["chat".to_string()];
    todo.extend(args);
    en_segundo_plano(todo).await
}

/// El chat tal como está (`luna_chat.json`, lo escribe Luna): sin abrir Python, para leerlo seguido.
#[tauri::command]
pub fn luna_chat_leer() -> serde_json::Value {
    leer_json("luna_chat.json")
}

/// Las estadísticas del equipo (`luna_sistema.json`, la vigía las escribe cada 2 s). Tocar
/// `luna_panel_abierto` le dice a la vigía que las mida aunque no haya widget de sistema en el escritorio.
#[tauri::command]
pub fn luna_sistema() -> serde_json::Value {
    let carpeta = carpeta_norbanner();
    let _ = fs::create_dir_all(&carpeta);
    let _ = fs::write(carpeta.join("luna_panel_abierto"), b"1");
    let ruta = carpeta.join("luna_sistema.json");
    let fresco = fs::metadata(&ruta)
        .and_then(|m| m.modified())
        .ok()
        .and_then(|t| t.elapsed().ok())
        .is_some_and(|edad| edad.as_secs() < 15);
    if fresco { leer_json("luna_sistema.json") } else { serde_json::Value::Null }
}

/// Construir (2026-12-21): `["fijar", json]` deja esos ajustes como los nuevos fijos de Luna, `["fondos"]` lista las imágenes
/// y videos del usuario y `["fondo", archivo]` pone uno.
#[tauri::command]
pub async fn luna_construir(args: Vec<String>) -> Result<serde_json::Value, String> {
    let mut todo = vec!["construir".to_string()];
    todo.extend(args);
    en_segundo_plano(todo).await
}

/// Perfil de rendimiento de Norbanner y plan de energía de Windows.
#[tauri::command]
pub async fn luna_estado() -> Result<serde_json::Value, String> {
    en_segundo_plano(vec!["estado".into()]).await
}
