// ---- Parche Luna (2026-12-16): el tablero de Norbanner con la hora en 12 h, los hábitos y la GPU ----
// Pedido: "agrega una grafica para la GPU, quita el widget de mi perfil y pon ahi solo la hora en 12h y donde esta
// el relog pon ahi los habitos". Los hábitos los escribe Luna (asistente.tablero_norbanner) en
// %LOCALAPPDATA%\Norbanner\luna_habitos.txt; un clic palomea con habitos_panel.py, sin IA.

/// La tarjeta de arriba: solo la hora, en 12 h ("9:06 p. m.").
fn luna_hora(ui: &mut Ui, rect: Rect) {
    let t = *ui.t;
    let pal = *ui.pal;
    ui.card(rect, t.rounding.extra_large);
    ui.click(rect, Action::OpenDateSettings);
    let clock = ui.state.clock;
    let hour = match clock.hour % 12 {
        0 => 12,
        h => h,
    };
    let time = format!("{hour}:{:02}", clock.minute);
    let suffix = if clock.hour < 12 { "a. m." } else { "p. m." };
    let big = TextStyle::new((rect.h * 0.62).min(t.font.extra_large * 1.6)).weight(700.0);
    let small = TextStyle::new(t.font.large).weight(600.0);
    let (tw, _) = ui.p.measure(&time, big);
    let (sw, _) = ui.p.measure(suffix, small);
    let gap = t.spacing.medium;
    let x = rect.x + ((rect.w - tw - gap - sw) / 2.0).max(t.padding.large);
    ui.p.text(&time, Rect::new(x, rect.y, tw + 4.0, rect.h), big, pal.primary);
    ui.p.text(
        suffix,
        Rect::new(x + tw + gap, rect.y + rect.h * 0.08, sw + 4.0, rect.h),
        small,
        pal.tertiary,
    );
}

#[derive(Default)]
struct LunaHabitos {
    lista: Vec<(bool, String)>,
    /// pythonw y habitos_panel.py, para palomear.
    marcar: Option<(String, String)>,
}

fn luna_habitos_archivo() -> std::path::PathBuf {
    std::path::PathBuf::from(std::env::var("LOCALAPPDATA").unwrap_or_default())
        .join("Norbanner")
        .join("luna_habitos.txt")
}

fn luna_habitos_cache() -> &'static Mutex<(Option<Instant>, LunaHabitos)> {
    static CACHE: OnceLock<Mutex<(Option<Instant>, LunaHabitos)>> = OnceLock::new();
    CACHE.get_or_init(|| Mutex::new((None, LunaHabitos::default())))
}

/// Lee el archivo de Luna a lo más una vez por segundo.
fn luna_habitos_datos(now: Instant) -> Vec<(bool, String)> {
    let Ok(mut cache) = luna_habitos_cache().lock() else {
        return Vec::new();
    };
    let fresco = cache
        .0
        .is_some_and(|leido| now.saturating_duration_since(leido) < Duration::from_secs(1));
    if !fresco {
        let mut datos = LunaHabitos::default();
        if let Ok(texto) = std::fs::read_to_string(luna_habitos_archivo()) {
            for linea in texto.lines() {
                let partes: Vec<&str> = linea.split('\t').collect();
                match partes.as_slice() {
                    ["marcar", python, script] => {
                        datos.marcar = Some((python.to_string(), script.to_string()));
                    }
                    [hecho, nombre] if !nombre.trim().is_empty() => {
                        datos.lista.push((*hecho == "1", nombre.trim().to_string()));
                    }
                    _ => {}
                }
            }
        }
        *cache = (Some(now), datos);
    }
    cache.1.lista.clone()
}

/// Un clic en un hábito: se palomea al instante y Luna lo guarda (habitos_panel.py marcar n).
pub fn luna_marcar(n: usize) {
    use std::os::windows::process::CommandExt;
    let Ok(mut cache) = luna_habitos_cache().lock() else {
        return;
    };
    if let Some(item) = cache.1.lista.get_mut(n.wrapping_sub(1)) {
        item.0 = !item.0;
    }
    // Que no se relea el archivo viejo antes de que Luna escriba el nuevo.
    cache.0 = Some(Instant::now() + Duration::from_secs(3));
    if let Some((python, script)) = cache.1.marcar.clone() {
        let _ = std::process::Command::new(python)
            .arg(script)
            .arg("marcar")
            .arg(n.to_string())
            .creation_flags(0x0800_0000)
            .spawn();
    }
}

/// Donde estaba el reloj: la lista de hábitos de hoy, para palomear con un clic.
fn luna_habitos(ui: &mut Ui, rect: Rect) {
    let t = *ui.t;
    let pal = *ui.pal;
    ui.card(rect, t.rounding.large);
    let lista = luna_habitos_datos(ui.now);
    let area = rect.inset(t.padding.medium);
    let head_h = t.font.normal * 2.0;
    let hechos = lista.iter().filter(|(h, _)| *h).count();
    ui.p.text(
        &format!("Hábitos  {hechos}/{}", lista.len()),
        Rect::new(area.x, area.y, area.w, head_h),
        TextStyle::new(t.font.normal).weight(600.0).center(),
        pal.primary,
    );
    if lista.is_empty() {
        ui.p.text(
            "Sin hábitos",
            Rect::new(area.x, area.y + head_h, area.w, head_h),
            TextStyle::new(t.font.smaller).center(),
            pal.on_surface_variant,
        );
        return;
    }
    let top = area.y + head_h + t.spacing.small;
    let row = ((area.bottom() - top) / lista.len() as f32).min(t.font.normal * 2.6);
    for (i, (hecho, nombre)) in lista.iter().enumerate() {
        let r = Rect::new(area.x, top + row * i as f32, area.w, (row - t.spacing.extra_small).max(1.0));
        let fondo = if *hecho {
            pal.primary.with_alpha(0.20)
        } else {
            pal.surface_container_high.with_alpha(theme::TILE_ALPHA)
        };
        ui.p.rect(r, r.h / 2.0, fondo);
        let d = (r.h * 0.62).min(t.icon.medium);
        let cx = r.x + t.padding.small + d / 2.0;
        let cy = r.y + r.h / 2.0;
        if *hecho {
            ui.p.circle(cx, cy, d / 2.0, pal.primary);
            ui.p.icon(icons::CHECK, cx, cy, d * 0.8, 1.0, pal.on_primary);
        } else {
            ui.p.circle(cx, cy, d / 2.0, pal.on_surface.with_alpha(0.14));
        }
        let tx = cx + d / 2.0 + t.spacing.small;
        ui.p.text(
            nombre,
            Rect::new(tx, r.y, (r.right() - tx - t.padding.small).max(1.0), r.h),
            TextStyle::new(t.font.smaller).weight(if *hecho { 600.0 } else { 400.0 }),
            if *hecho { pal.on_surface } else { pal.on_surface_variant },
        );
        ui.click(r, Action::LunaHabito(i + 1));
    }
}

#[derive(Clone, Copy, Default)]
struct LunaGpu {
    uso: Option<f32>,
    vram: Option<u64>,
    temp: Option<f32>,
}

/// Uso, VRAM y temperatura de la GPU (nvidia-smi). Solo pregunta mientras el tablero se dibuja, cada 2 s, en otro hilo.
fn luna_gpu(now: Instant) -> LunaGpu {
    static ESTADO: OnceLock<Mutex<(LunaGpu, Option<Instant>)>> = OnceLock::new();
    let estado = ESTADO.get_or_init(|| Mutex::new((LunaGpu::default(), None)));
    let Ok(mut e) = estado.lock() else {
        return LunaGpu::default();
    };
    let toca = e
        .1
        .is_none_or(|ultima| now.saturating_duration_since(ultima) >= Duration::from_secs(2));
    if toca {
        e.1 = Some(now);
        let _ = std::thread::Builder::new().name("luna-gpu".into()).spawn(move || {
            use std::os::windows::process::CommandExt;
            let salida = std::process::Command::new("nvidia-smi")
                .args([
                    "--query-gpu=utilization.gpu,memory.used,temperature.gpu",
                    "--format=csv,noheader,nounits",
                ])
                .creation_flags(0x0800_0000)
                .output();
            let mut nuevo = LunaGpu::default();
            if let Ok(salida) = salida {
                let texto = String::from_utf8_lossy(&salida.stdout);
                let mut partes = texto
                    .lines()
                    .next()
                    .unwrap_or("")
                    .split(',')
                    .map(|p| p.trim().parse::<f32>().ok());
                nuevo.uso = partes.next().flatten().map(|u| (u / 100.0).clamp(0.0, 1.0));
                nuevo.vram = partes.next().flatten().map(|mb| (f64::from(mb) * 1_048_576.0) as u64);
                nuevo.temp = partes.next().flatten();
            }
            if let Some(estado) = ESTADO.get()
                && let Ok(mut e) = estado.lock()
            {
                e.0 = nuevo;
            }
        });
    }
    e.0
}


/// Temperatura del procesador: la última fila del registro de LibreHardwareMonitor (lo escribe cada pocos
/// segundos; su carpeta la pone Luna en %LOCALAPPDATA%\Norbanner\luna_sensores.txt). Se lee en otro hilo, cada 3 s,
/// solo mientras el tablero se dibuja. None si el registro no es reciente.
fn luna_cpu_temp(now: Instant) -> Option<f32> {
    static ESTADO: OnceLock<Mutex<(Option<f32>, Option<Instant>)>> = OnceLock::new();
    let estado = ESTADO.get_or_init(|| Mutex::new((None, None)));
    let Ok(mut e) = estado.lock() else {
        return None;
    };
    let toca = e
        .1
        .is_none_or(|ultima| now.saturating_duration_since(ultima) >= Duration::from_secs(3));
    if toca {
        e.1 = Some(now);
        let _ = std::thread::Builder::new().name("luna-cpu-temp".into()).spawn(move || {
            let nuevo = luna_leer_cpu_temp();
            if let Some(estado) = ESTADO.get()
                && let Ok(mut e) = estado.lock()
            {
                e.0 = nuevo;
            }
        });
    }
    e.0
}

fn luna_leer_cpu_temp() -> Option<f32> {
    use std::io::{BufRead, Read, Seek, SeekFrom};
    let ajustes = std::path::PathBuf::from(std::env::var("LOCALAPPDATA").ok()?)
        .join("Norbanner")
        .join("luna_sensores.txt");
    let carpeta = std::fs::read_to_string(ajustes).ok()?;
    let carpeta = carpeta.lines().next()?.trim().to_string();
    let mut registros: Vec<(std::time::SystemTime, std::path::PathBuf)> = std::fs::read_dir(&carpeta)
        .ok()?
        .filter_map(|d| d.ok())
        .filter(|d| {
            let n = d.file_name().to_string_lossy().to_string();
            n.starts_with("LibreHardwareMonitorLog-") && n.ends_with(".csv")
        })
        .filter_map(|d| Some((d.metadata().ok()?.modified().ok()?, d.path())))
        .collect();
    registros.sort();
    let (cuando, ruta) = registros.pop()?;
    if cuando.elapsed().map_or(true, |d| d > Duration::from_secs(60)) {
        return None;
    }
    let mut archivo = std::fs::File::open(&ruta).ok()?;
    let mut lector = std::io::BufReader::new(&archivo);
    let mut linea = String::new();
    lector.read_line(&mut linea).ok()?;
    linea.clear();
    lector.read_line(&mut linea).ok()?; // segunda fila: los nombres de los sensores
    let limpiar = |s: &str| s.trim().trim_matches('"').to_string();
    let nombres: Vec<String> = linea.split(',').map(limpiar).collect();
    let i = ["Core (Tctl/Tdie)", "CPU Package", "Core (Tctl)", "Core Average"]
        .iter()
        .find_map(|b| nombres.iter().position(|n| n == b))?;
    let largo = archivo.seek(SeekFrom::End(0)).ok()?;
    archivo.seek(SeekFrom::Start(largo.saturating_sub(8192))).ok()?;
    let mut cola = Vec::new();
    archivo.read_to_end(&mut cola).ok()?;
    let cola = String::from_utf8_lossy(&cola);
    let ultima = cola.trim().lines().last()?;
    let valor = ultima.split(',').nth(i)?;
    limpiar(valor).parse::<f32>().ok().filter(|c| (5.0..130.0).contains(c))
}
