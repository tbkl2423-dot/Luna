//! El video de Sona, en vivo (2026-12-23). Usuario: "quiero poner en Sona el video pero no sale" y "conectar todos sus
//! diseños a Moon". Sona pasa el video por internet dentro de su ventana, sin archivo. Luna (luna/sona_video.py) deja esa
//! ventana fuera de la vista con el video puesto y avisa en luna_sona_video.json; aquí se captura con la tarjeta gráfica
//! (Windows.Graphics.Capture) y se recorta el recuadro del video. Nada se guarda.
use super::{carpeta, correr};
use crate::render::Gpu;
use std::{
    path::{Path, PathBuf},
    sync::{Mutex, atomic::{AtomicU32, Ordering}},
    time::{Duration, Instant},
};
use windows::{
    Graphics::{
        Capture::{Direct3D11CaptureFramePool, GraphicsCaptureItem, GraphicsCaptureSession},
        DirectX::{Direct3D11::IDirect3DDevice, DirectXPixelFormat},
    },
    Win32::{
        Graphics::{
            Direct2D::{
                Common::{D2D1_ALPHA_MODE_IGNORE, D2D1_PIXEL_FORMAT},
                D2D1_BITMAP_OPTIONS_NONE, D2D1_BITMAP_PROPERTIES1, ID2D1Bitmap1,
            },
            Direct3D11::{
                D3D11_BIND_SHADER_RESOURCE, D3D11_BOX, D3D11_TEXTURE2D_DESC, D3D11_USAGE_DEFAULT, ID3D11Multithread,
                ID3D11Texture2D,
            },
            Dxgi::{
                Common::{DXGI_FORMAT_B8G8R8A8_UNORM, DXGI_SAMPLE_DESC},
                IDXGIDevice, IDXGISurface,
            },
        },
        System::WinRT::{
            Direct3D11::{CreateDirect3D11DeviceFromDXGIDevice, IDirect3DDxgiInterfaceAccess},
            Graphics::Capture::IGraphicsCaptureItemInterop,
        },
        UI::WindowsAndMessaging::FindWindowW,
    },
    core::{Interface, w},
};

/// Lo que devuelve `buscar_video` en lugar de un archivo.
pub const RUTA: &str = "sona:en-vivo";
/// El tamaño que Luna le da a la ventana y dónde queda el video en ella (los mismos de sona_video.py).
const VENTANA: (i32, i32) = (1920, 1080);
const RECORTE: (u32, u32, u32, u32) = (139, 220, 1198, 672);
/// Luna escribe cada 2 s; si deja de hacerlo, ya no hay video.
const VIGENCIA: Duration = Duration::from_secs(6);

/// Cuánto agrandar el video si es el de esta canción (los de 4:3 traen franjas negras: así quedan fuera).
fn aviso(texto: &str, titulo: &str) -> Option<f32> {
    let v = serde_json::from_str::<serde_json::Value>(texto).ok()?;
    (v["listo"].as_bool() == Some(true) && v["titulo"].as_str()?.trim() == titulo.trim())
        .then(|| (v["zoom"].as_f64().unwrap_or(1.0) as f32).clamp(1.0, 1.6))
}

/// En milésimas; solo vale mientras se captura el video de Sona.
static ZOOM: AtomicU32 = AtomicU32::new(1000);

pub fn zoom() -> f32 {
    ZOOM.load(Ordering::Relaxed) as f32 / 1000.0
}

static LEIDO: Mutex<Option<(Instant, String, bool)>> = Mutex::new(None);
static PEDIDO: Mutex<Option<Instant>> = Mutex::new(None);

/// ¿Hay un ayudante de Luna al pendiente? (escribe cada 2 s).
pub(super) fn atendido() -> bool {
    std::fs::metadata(carpeta().join("luna_sona_video.json")).and_then(|m| m.modified()).ok()
        .is_some_and(|t| t.elapsed().map_or(true, |d| d < VIGENCIA))
}

/// ¿Está Sona mostrando el video de esta canción? Si nadie está al pendiente, se le pide a Luna.
pub(super) fn listo(titulo: &str) -> bool {
    let Ok(mut leido) = LEIDO.lock() else { return false };
    if let Some((cuando, de, si)) = leido.as_ref() && cuando.elapsed() < Duration::from_millis(300) && de == titulo {
        return *si;
    }
    let ruta = carpeta().join("luna_sona_video.json");
    let vigente = std::fs::metadata(&ruta).and_then(|m| m.modified()).ok()
        .is_some_and(|t| t.elapsed().map_or(true, |d| d < VIGENCIA));
    if !vigente && let Ok(mut pedido) = PEDIDO.lock() && pedido.is_none_or(|t| t.elapsed() > Duration::from_secs(15)) {
        *pedido = Some(Instant::now());
        correr(&["sona_video".to_string()]);
    }
    let visto = std::fs::read_to_string(&ruta).ok().filter(|_| vigente).and_then(|t| aviso(&t, titulo));
    if let Some(z) = visto {
        ZOOM.store((z * 1000.0) as u32, Ordering::Relaxed);
    }
    let si = visto.is_some();
    *leido = Some((Instant::now(), titulo.to_string(), si));
    si
}

pub struct Captura {
    path: PathBuf,
    pool: Direct3D11CaptureFramePool,
    session: GraphicsCaptureSession,
    texture: ID3D11Texture2D,
    listo: Option<ID2D1Bitmap1>,
    bitmap: ID2D1Bitmap1,
    pub paused: bool,
}

impl Captura {
    pub fn open(gpu: &Gpu) -> windows::core::Result<Self> {
        // SAFETY: Todo se crea en el dispositivo de Moon y vive en el valor que se devuelve; la ventana solo se lee.
        unsafe {
            let ventana = FindWindowW(w!("FLUTTER_RUNNER_WIN32_WINDOW"), w!("Sona"))?;
            if let Ok(varios) = gpu.ctx.cast::<ID3D11Multithread>() {
                let _ = varios.SetMultithreadProtected(true);
            }
            let dispositivo: IDirect3DDevice = CreateDirect3D11DeviceFromDXGIDevice(&gpu.d3d.cast::<IDXGIDevice>()?)?.cast()?;
            let item: GraphicsCaptureItem =
                windows::core::factory::<GraphicsCaptureItem, IGraphicsCaptureItemInterop>()?.CreateForWindow(ventana)?;
            let pool = Direct3D11CaptureFramePool::CreateFreeThreaded(
                &dispositivo, DirectXPixelFormat::B8G8R8A8UIntNormalized, 2, item.Size()?)?;
            let session = pool.CreateCaptureSession(&item)?;
            let _ = session.SetIsCursorCaptureEnabled(false);
            let _ = session.SetIsBorderRequired(false);
            let desc = D3D11_TEXTURE2D_DESC {
                Width: RECORTE.2,
                Height: RECORTE.3,
                MipLevels: 1,
                ArraySize: 1,
                Format: DXGI_FORMAT_B8G8R8A8_UNORM,
                SampleDesc: DXGI_SAMPLE_DESC { Count: 1, Quality: 0 },
                Usage: D3D11_USAGE_DEFAULT,
                BindFlags: D3D11_BIND_SHADER_RESOURCE.0 as u32,
                CPUAccessFlags: 0,
                MiscFlags: 0,
            };
            let mut texture = None;
            gpu.d3d.CreateTexture2D(&desc, None, Some(&mut texture))?;
            let texture = texture.ok_or_else(windows::core::Error::empty)?;
            let props = D2D1_BITMAP_PROPERTIES1 {
                pixelFormat: D2D1_PIXEL_FORMAT { format: DXGI_FORMAT_B8G8R8A8_UNORM, alphaMode: D2D1_ALPHA_MODE_IGNORE },
                dpiX: 96.0,
                dpiY: 96.0,
                bitmapOptions: D2D1_BITMAP_OPTIONS_NONE,
                colorContext: std::mem::ManuallyDrop::new(None),
            };
            let bitmap = gpu.dc.CreateBitmapFromDxgiSurface(&texture.cast::<IDXGISurface>()?, Some(&props))?;
            session.StartCapture()?;
            Ok(Self { path: RUTA.into(), pool, session, texture, listo: None, bitmap, paused: false })
        }
    }

    pub fn path(&self) -> &Path {
        &self.path
    }

    /// El último cuadro del video, cuando ya llegó alguno.
    pub fn cuadro(&self) -> Option<&ID2D1Bitmap1> {
        self.listo.as_ref()
    }

    /// Toma el cuadro más nuevo que haya (los atrasados se sueltan).
    pub fn advance(&mut self, gpu: &Gpu) {
        let mut nuevo = None;
        while let Ok(cuadro) = self.pool.TryGetNextFrame() {
            nuevo = Some(cuadro);
        }
        let Some(cuadro) = nuevo else { return };
        // SAFETY: Se copia de la textura del cuadro a la nuestra, dentro de sus medidas (se comprueban antes).
        let copiado = (|| unsafe {
            let medida = cuadro.ContentSize()?;
            if (medida.Width, medida.Height) != VENTANA {
                return Ok(false); // la ventana está en su lugar de siempre: ahí el video queda en otro sitio
            }
            let origen: ID3D11Texture2D = cuadro.Surface()?.cast::<IDirect3DDxgiInterfaceAccess>()?.GetInterface()?;
            let mut d = D3D11_TEXTURE2D_DESC::default();
            origen.GetDesc(&mut d);
            let (x, y, w, h) = RECORTE;
            if d.Width < x + w || d.Height < y + h {
                return Ok(false);
            }
            let caja = D3D11_BOX { left: x, top: y, front: 0, right: x + w, bottom: y + h, back: 1 };
            gpu.ctx.CopySubresourceRegion(&self.texture, 0, 0, 0, 0, &origen, 0, Some(&caja));
            windows::core::Result::Ok(true)
        })();
        if matches!(copiado, Ok(true)) {
            self.listo = Some(self.bitmap.clone());
        }
        let _ = cuadro.Close();
    }
}

impl Drop for Captura {
    fn drop(&mut self) {
        ZOOM.store(1000, Ordering::Relaxed);
        let _ = self.session.Close();
        let _ = self.pool.Close();
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn solo_vale_el_aviso_de_esta_cancion() {
        assert_eq!(aviso(r#"{"listo": true, "titulo": "Time"}"#, "Time"), Some(1.0));
        assert_eq!(aviso(r#"{"listo": true, "titulo": "Time", "zoom": 9}"#, "Time"), Some(1.6));
        assert!(aviso(r#"{"listo": true, "titulo": "Time"}"#, "Otra").is_none());
        assert!(aviso(r#"{"listo": false, "titulo": "Time"}"#, "Time").is_none());
        assert!(aviso("{", "Time").is_none() && aviso("[]", "").is_none());
    }

    #[test]
    fn el_recorte_cabe_en_la_ventana() {
        let (x, y, w, h) = RECORTE;
        assert!(x + w <= VENTANA.0 as u32 && y + h <= VENTANA.1 as u32);
        assert!((w as f32 / h as f32 - 16.0 / 9.0).abs() < 0.01);
    }
}
