//! The wallpaper the user picks. Only an explicit command changes Windows.

use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicBool, Ordering},
};

use windows::{
    Win32::{
        Foundation::RPC_E_CHANGED_MODE,
        System::Com::{
            CLSCTX_ALL, COINIT_MULTITHREADED, CoCreateInstance, CoInitializeEx, CoUninitialize,
        },
        UI::{
            Shell::{DesktopWallpaper, IDesktopWallpaper},
            WindowsAndMessaging::{
                SPI_SETDESKWALLPAPER, SPIF_SENDCHANGE, SPIF_UPDATEINIFILE, SystemParametersInfoW,
            },
        },
    },
    core::{HSTRING, PCWSTR},
};

/// Image files Windows can show as a wallpaper, for one picked from disk.
const IMAGE_EXTENSIONS: [&str; 6] = ["jpg", "jpeg", "png", "bmp", "gif", "jfif"];
static APPLYING: AtomicBool = AtomicBool::new(false);

struct ApplyGuard;
impl ApplyGuard {
    fn acquire() -> Result<Self, String> {
        APPLYING
            .compare_exchange(false, true, Ordering::AcqRel, Ordering::Acquire)
            .map(|_| Self)
            .map_err(|_| "A wallpaper change is already in progress".into())
    }
}
impl Drop for ApplyGuard {
    fn drop(&mut self) {
        APPLYING.store(false, Ordering::Release);
    }
}

struct Apartment(bool);
impl Apartment {
    fn new() -> Result<Self, String> {
        let status = unsafe { CoInitializeEx(None, COINIT_MULTITHREADED) };
        if status.is_err() && status != RPC_E_CHANGED_MODE {
            return Err(status.to_string());
        }
        Ok(Self(status.is_ok()))
    }
}
impl Drop for Apartment {
    fn drop(&mut self) {
        if self.0 {
            unsafe { CoUninitialize() };
        }
    }
}

fn with_desktop<T>(
    action: impl FnOnce(&IDesktopWallpaper) -> Result<T, String>,
) -> Result<T, String> {
    let _apartment = Apartment::new()?;
    // The interface is released before its apartment, on this same worker.
    let desktop: IDesktopWallpaper =
        unsafe { CoCreateInstance(&DesktopWallpaper, None, CLSCTX_ALL) }
            .map_err(|error| error.to_string())?;
    action(&desktop)
}

/// Sets an image the user picked (with Windows' open dialog) as the
/// wallpaper. Only an existing image file is accepted, never a URL or a
/// program; the shell then takes its colours from it.
#[tauri::command]
pub async fn apply_wallpaper_file(path: String) -> Result<(), String> {
    let path = PathBuf::from(path);
    if !is_image_file(&path) {
        return Err("Not an image file".into());
    }
    let guard = ApplyGuard::acquire()?;
    tauri::async_runtime::spawn_blocking(move || {
        let _guard = guard;
        with_desktop(|desktop| {
            let path = HSTRING::from(path.as_os_str());
            // NULL selects all monitors. Windows persists and broadcasts the change.
            unsafe { desktop.SetWallpaper(PCWSTR::null(), &path) }
                .map_err(|error| error.to_string())
        })
    })
    .await
    .map_err(|error| error.to_string())?
}

/// Whether Wallpaper Engine manages the wallpaper: the gallery leaves the
/// desktop to it then.
#[tauri::command]
pub fn wallpaper_engine_running() -> bool {
    moon_shell::wallpaper::engine_running()
}

/// Puts Windows' own desktop back (a solid colour): the gallery's "off".
/// Not refused while Wallpaper Engine runs: turning the desktop picture off
/// is exactly what a user may want then.
#[tauri::command]
pub async fn clear_wallpaper() -> Result<(), String> {
    let guard = ApplyGuard::acquire()?;
    tauri::async_runtime::spawn_blocking(move || {
        let _guard = guard;
        let mut empty = [0u16];
        // SAFETY: An empty, null-terminated image path and documented flags.
        unsafe {
            SystemParametersInfoW(
                SPI_SETDESKWALLPAPER,
                0,
                Some(empty.as_mut_ptr().cast()),
                SPIF_UPDATEINIFILE | SPIF_SENDCHANGE,
            )
        }
        .map_err(|error| error.to_string())
    })
    .await
    .map_err(|error| error.to_string())?
}

fn is_image_file(path: &Path) -> bool {
    path.is_absolute()
        && path.is_file()
        && path
            .extension()
            .and_then(|e| e.to_str())
            .is_some_and(|e| IMAGE_EXTENSIONS.iter().any(|x| x.eq_ignore_ascii_case(e)))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{env, fs};

    #[test]
    fn only_existing_image_files_can_become_the_wallpaper() {
        let dir = env::temp_dir().join(format!("moon-wallpaper-file-{}", std::process::id()));
        let _ = fs::create_dir_all(&dir);
        let image = dir.join("photo.JPG");
        let program = dir.join("tool.exe");
        let _ = fs::write(&image, b"x");
        let _ = fs::write(&program, b"x");
        assert!(is_image_file(&image));
        assert!(!is_image_file(&program));
        assert!(!is_image_file(&dir.join("missing.png")));
        assert!(!is_image_file(Path::new("photo.png")));
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn apply_guard_rejects_overlap_and_is_released_after_failure() -> Result<(), String> {
        let guard = ApplyGuard::acquire()?;
        assert!(ApplyGuard::acquire().is_err());
        drop(guard);
        drop(ApplyGuard::acquire()?);
        Ok(())
    }
}
