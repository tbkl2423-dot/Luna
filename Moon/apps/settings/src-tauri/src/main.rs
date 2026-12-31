//! Moon settings: a separate process that exists only while its window is
//! open. It edits `shell.json` and tells the running shell to reload it.
//!
//! Moon (2026-12-22): the author's updater is gone. It downloaded the original
//! Moon and installed it over Moon. Luna updates Moon («actualiza Moon»).

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod fonts;
mod wallpapers;
mod luna;
mod construir;

use std::{
    env, io,
    path::{Path, PathBuf},
    process::Command,
};

use moon_config::Config;
use moon_shell::{autostart, launcher, shell_link};
use serde::Serialize;
use tauri::{AppHandle, Manager, WebviewWindowBuilder};

/// The shell is installed next to this app.
fn shell_exe() -> io::Result<PathBuf> {
    Ok(env::current_exe()?.with_file_name("norbanner.exe"))
}

#[tauri::command]
fn get_config() -> Result<Config, String> {
    read_config(&moon_config::default_path())
}

fn read_config(path: &Path) -> Result<Config, String> {
    let (config, error) = moon_config::load_or_default(path);
    match error {
        Some(error) => Err(error.to_string()),
        None => Ok(config),
    }
}

/// The defaults live in `moon-config`; the window asks for them to reset.
#[tauri::command]
fn default_config() -> Config {
    Config::moon()
}

/// Merges `patch` (nested objects merge) into `shell.json`.
#[tauri::command]
async fn set_config(patch: serde_json::Value) -> Result<Config, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let config = moon_config::patch(&moon_config::default_path(), patch)
            .map_err(|error| error.to_string())?;
        shell_link::notify_config_changed();
        Ok(config)
    })
    .await
    .map_err(|error| error.to_string())?
}

/// Read-only animation preference for the Settings view. Windows remains
/// the source of truth; the shell owns status-item preference notifications.
#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct WindowsPreferences {
    animations: bool,
}

#[tauri::command]
fn windows_preferences() -> WindowsPreferences {
    WindowsPreferences {
        animations: moon_shell::system::animations_enabled(),
    }
}

/// The page of Windows Settings with that switch: "Animation effects" on
/// Windows 11, "Show animations in Windows" on Windows 10.
#[tauri::command]
fn open_animation_settings() -> Result<(), String> {
    let page = if moon_shell::system::is_windows_11() {
        "ms-settings:easeofaccess-visualeffects"
    } else {
        "ms-settings:easeofaccess-display"
    };
    launcher::open(page).map_err(|error| error.to_string())
}

/// The Material You colours the shell would use with `theme`, as
/// `#rrggbb` per role, so the window can preview (and wear) them.
#[tauri::command]
async fn scheme_preview(
    theme: moon_config::ThemeConfig,
) -> Result<std::collections::BTreeMap<String, String>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        use moon_config::{Mode, SchemeSource};
        use windows::Win32::System::Com::{COINIT_MULTITHREADED, CoInitializeEx};
        // SAFETY: COM for this blocking worker thread only.
        let _ = unsafe { CoInitializeEx(None, COINIT_MULTITHREADED) };
        let source = match theme.source {
            // Moon: the same colours the desktop takes, not Material You's (Construir showed peach for a red wallpaper).
            SchemeSource::Wallpaper => moon_shell::wallpaper::engine()
                .and_then(|path| moon_shell::wallpaper::pixels(&path))
                .or_else(|| moon_shell::wallpaper::current().and_then(|path| moon_shell::wallpaper::pixels(&path)))
                .and_then(|pixels| moon_theme::Llamativos::de(&pixels)),
            SchemeSource::Accent => moon_shell::system::accent_color()
                .map(|[r, g, b]| (u32::from(r) << 16) | (u32::from(g) << 8) | u32::from(b))
                .map(moon_theme::Llamativos::de_uno),
            SchemeSource::Custom => moon_config::parse_hex(&theme.source_color).map(moon_theme::Llamativos::de_uno),
        }
        .unwrap_or(moon_theme::Llamativos::de_uno(moon_theme::DEFAULT_SOURCE));
        let dark = match theme.mode {
            Mode::Dark => true,
            Mode::Light => false,
            Mode::System => !moon_shell::system::uses_light_theme(),
        };
        let variant = moon_theme::Variant::ALL
            .into_iter()
            .find(|v| v.id() == theme.variant)
            .unwrap_or_default();
        let p = moon_theme::Theme::del_fondo(source, dark, variant).palette;
        let roles = [
            ("source", moon_theme::Color::from_u32(source.fuente)),
            ("primary", p.primary),
            ("onPrimary", p.on_primary),
            ("primaryContainer", p.primary_container),
            ("onPrimaryContainer", p.on_primary_container),
            ("secondary", p.secondary),
            ("secondaryContainer", p.secondary_container),
            ("onSecondaryContainer", p.on_secondary_container),
            ("tertiary", p.tertiary),
            ("tertiaryContainer", p.tertiary_container),
            ("error", p.error),
            ("surface", p.surface),
            ("surfaceContainerLow", p.surface_container_low),
            ("surfaceContainer", p.surface_container),
            ("surfaceContainerHigh", p.surface_container_high),
            ("surfaceContainerHighest", p.surface_container_highest),
            ("onSurface", p.on_surface),
            ("onSurfaceVariant", p.on_surface_variant),
            ("outline", p.outline),
            ("outlineVariant", p.outline_variant),
        ];
        Ok(roles
            .into_iter()
            .map(|(name, colour)| (name.to_string(), format!("#{}", colour.hex())))
            .collect())
    })
    .await
    .map_err(|error| error.to_string())?
}

#[tauri::command]
async fn get_autostart() -> Result<bool, String> {
    let shell = shell_exe().map_err(|error| error.to_string())?;
    tauri::async_runtime::spawn_blocking(move || {
        Ok(
            autostart::enabled_for(&shell.to_string_lossy()).unwrap_or_else(|error| {
                moon_shell::log::line(&format!(
                    "no se pudo consultar el inicio automático: {error}"
                ));
                // The cached choice still lets Settings open if the scheduler
                // service is unavailable. An explicit change reports its error.
                autostart::is_enabled()
            }),
        )
    })
    .await
    .map_err(|error| error.to_string())?
}

#[tauri::command]
async fn set_autostart(enabled: bool) -> Result<(), String> {
    let shell = shell_exe().map_err(|error| error.to_string())?;
    let target = enabled.then(|| shell.to_string_lossy().into_owned());
    tauri::async_runtime::spawn_blocking(move || {
        autostart::set(target.as_deref()).map_err(|error| error.to_string())
    })
    .await
    .map_err(|error| error.to_string())?
}

/// Puts the desktop in edit mode, where widgets are added and arranged.
#[tauri::command]
fn edit_desktop() -> Result<(), String> {
    match shell_link::send("desktop edit on") {
        Some(1) => Ok(()),
        _ => Err("Moon is not running".into()),
    }
}

/// A fixed destination: this command cannot launch arbitrary frontend input.
#[tauri::command]
async fn open_repository() -> Result<(), String> {
    tauri::async_runtime::spawn_blocking(|| {
        launcher::open("https://github.com/tbkl2423-dot/Luna")
            .map_err(|error| error.to_string())
    })
    .await
    .map_err(|error| error.to_string())?
}

/// A small data URI, never a path or screenshot of the user's desktop.
#[tauri::command]
async fn wallpaper_preview(window: tauri::WebviewWindow) -> Option<String> {
    let hwnd = window.hwnd().ok()?.0 as isize;
    tauri::async_runtime::spawn_blocking(move || {
        use base64::Engine;
        let image = moon_shell::imagery::wallpaper_preview(hwnd)?;
        let mut rgba = image.bgra;
        for pixel in rgba.as_chunks_mut::<4>().0 {
            // Wallpaper decodes are opaque in normal use. Unpremultiply when
            // a PNG wallpaper does carry alpha, before encoding straight RGBA.
            let alpha = u32::from(pixel[3]);
            pixel.swap(0, 2);
            for value in &mut pixel[..3] {
                *value = (u32::from(*value) * 255)
                    .checked_div(alpha)
                    .unwrap_or(0)
                    .min(255) as u8;
            }
        }
        let mut bytes = Vec::new();
        {
            let mut encoder = png::Encoder::new(&mut bytes, image.width, image.height);
            encoder.set_color(png::ColorType::Rgba);
            encoder.set_depth(png::BitDepth::Eight);
            encoder.write_header().ok()?.write_image_data(&rgba).ok()?;
        }
        Some(format!(
            "data:image/png;base64,{}",
            base64::engine::general_purpose::STANDARD.encode(bytes)
        ))
    })
    .await
    .ok()
    .flatten()
}

/// Asks for an image with Windows' own open dialog; the chosen file's path,
/// or `None` when cancelled. `filter` names the image types in the dialog.
#[tauri::command]
async fn pick_logo(
    window: tauri::WebviewWindow,
    filter: String,
    videos: Option<bool>,
) -> Option<String> {
    let owner = window.hwnd().ok()?.0 as isize;
    tauri::async_runtime::spawn_blocking(move || pick_image(owner, &filter, videos == Some(true)))
        .await
        .ok()
        .flatten()
}

fn pick_image(owner: isize, filter: &str, videos: bool) -> Option<String> {
    use windows::{
        Win32::{
            Foundation::HWND,
            System::Com::{
                CLSCTX_INPROC_SERVER, COINIT_APARTMENTTHREADED, COINIT_DISABLE_OLE1DDE,
                CoCreateInstance, CoInitializeEx, CoTaskMemFree, CoUninitialize,
            },
            UI::Shell::{
                Common::COMDLG_FILTERSPEC, FileOpenDialog, IFileOpenDialog, SIGDN_FILESYSPATH,
            },
        },
        core::{HSTRING, PCWSTR, w},
    };
    let name = HSTRING::from(filter);
    // SAFETY: COM on this worker thread only, balanced by CoUninitialize; the
    // strings outlive the dialog, and the returned path is freed once read.
    unsafe {
        let initialized =
            CoInitializeEx(None, COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE).is_ok();
        let picked = (|| {
            let dialog: IFileOpenDialog =
                CoCreateInstance(&FileOpenDialog, None, CLSCTX_INPROC_SERVER).ok()?;
            let types = [COMDLG_FILTERSPEC {
                pszName: PCWSTR(name.as_ptr()),
                pszSpec: if videos {
                    w!("*.png;*.jpg;*.jpeg;*.bmp;*.gif;*.webp;*.mp4;*.m4v;*.webm;*.mkv;*.mov;*.wmv;*.avi")
                } else {
                    w!("*.png;*.jpg;*.jpeg;*.bmp;*.gif;*.ico;*.webp")
                },
            }];
            dialog.SetFileTypes(&types).ok()?;
            dialog.Show(Some(HWND(owner as *mut _))).ok()?;
            let path = dialog
                .GetResult()
                .ok()?
                .GetDisplayName(SIGDN_FILESYSPATH)
                .ok()?;
            let text = path.to_string().ok();
            CoTaskMemFree(Some(path.0 as *const _));
            text
        })();
        if initialized {
            CoUninitialize();
        }
        picked
    }
}

/// The image at `path` as a data URI for the logo preview; `None` when it
/// cannot be read or is not a small image.
#[tauri::command]
async fn logo_preview(path: String) -> Option<String> {
    tauri::async_runtime::spawn_blocking(move || {
        use base64::Engine;
        let path = std::path::Path::new(&path);
        let mime = match path.extension()?.to_str()?.to_ascii_lowercase().as_str() {
            "png" => "image/png",
            "jpg" | "jpeg" => "image/jpeg",
            "bmp" => "image/bmp",
            "gif" => "image/gif",
            "ico" => "image/x-icon",
            _ => return None,
        };
        if std::fs::metadata(path).ok()?.len() > 8 * 1024 * 1024 {
            return None;
        }
        let bytes = std::fs::read(path).ok()?;
        Some(format!(
            "data:{mime};base64,{}",
            base64::engine::general_purpose::STANDARD.encode(bytes)
        ))
    })
    .await
    .ok()
    .flatten()
}

/// What an older shell starts this app with to update itself. Moon never does.
const UPDATE_ARGS: [&str; 2] = ["--update", "--install-update"];

/// Opens the Settings window, or brings it forward if it is open.
fn show_window(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
        return;
    }
    let Some(config) = app.config().app.windows.first() else {
        return;
    };
    if let Err(error) =
        WebviewWindowBuilder::from_config(app, config).and_then(|window| window.build())
    {
        eprintln!("moon-settings: {error}");
    }
}

fn main() {
    if env::args().any(|arg| UPDATE_ARGS.contains(&arg.as_str())) {
        return;
    }
    // The Start menu entry opens this app: it also brings back a shell the user quit.
    if !shell_link::is_running()
        && let Err(error) = shell_exe().and_then(|shell| Command::new(shell).spawn())
    {
        eprintln!("moon-settings: could not start the shell: {error}");
    }
    let result = tauri::Builder::default()
        // First, so a second launch exits before doing anything else.
        .plugin(tauri_plugin_single_instance::init(|app, args, _| {
            // Moon: el escritorio pide abrir o terminar Construir.
            if args.iter().any(|arg| arg == construir::ABRIR) {
                construir::abrir(app);
            } else if args.iter().any(|arg| arg == construir::TERMINAR) {
                if !construir::terminar(app) {
                    let _ = shell_link::send("desktop edit off");
                }
            } else {
                show_window(app);
            }
        }))
        .setup(|app| {
            if env::args().any(|arg| arg == construir::ABRIR) {
                construir::abrir(app.handle());
            } else if env::args().any(|arg| arg == construir::TERMINAR) {
                // No había tira abierta: solo se saca al escritorio de edición.
                let _ = shell_link::send("desktop edit off");
                app.handle().exit(0);
            } else {
                show_window(app.handle());
            }
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            get_config,
            default_config,
            set_config,
            get_autostart,
            set_autostart,
            windows_preferences,
            open_animation_settings,
            scheme_preview,
            open_repository,
            edit_desktop,
            wallpaper_preview,
            pick_logo,
            logo_preview,
            wallpapers::apply_wallpaper_file,
            wallpapers::wallpaper_engine_running,
            wallpapers::clear_wallpaper,
            fonts::list_fonts,
            luna::luna_chat,
            luna::luna_construir,
            construir::construir_abrir,
            construir::construir_listo,
            construir::construir_foco,
            construir::construir_zona,
            construir::construir_musica,
            construir::construir_disenos,
            construir::construir_lugar,
            construir::construir_elegir,
            construir::construir_alto,
            construir::construir_cerrar,
            luna::luna_chat_para,
            luna::luna_chat_leer,
            luna::luna_chat_registros,
            luna::luna_sistema,
            fonts::search_google_fonts,
            fonts::install_google_font,
            luna::luna_plan,
            luna::luna_aplicar,
            luna::luna_estado,
            luna::luna_luces,
            luna::luna_ventiladores
        ])
        .run(tauri::generate_context!());
    if let Err(error) = result {
        eprintln!("moon-settings: {error}");
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    #[test]
    fn malformed_config_is_reported() {
        let path = env::temp_dir().join(format!(
            "moon-settings-config-{}.json",
            std::process::id()
        ));
        assert!(fs::write(&path, "{").is_ok());
        assert!(read_config(&path).is_err());
        let _ = fs::remove_file(path);
    }
}
