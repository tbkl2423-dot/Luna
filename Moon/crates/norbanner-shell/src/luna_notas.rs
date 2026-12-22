//! Parche Luna (2026-12-17): las NOTAS musicales de lo que suena, para el escritorio Música.
//!
//! Usuario: "quiero que cada color sea una nota musical en este escritorio, tanto las ondas como las luces LED".
//! El análisis de Norbanner (spectrum.rs) mira 1024 muestras: a 48 kHz cada casilla mide ~47 Hz, más que la
//! distancia entre dos notas graves. Aquí se miran 4096 (~12 Hz por casilla) y cada casilla de 65 Hz a 4.2 kHz suma
//! su energía a su nota (do, do#, re... si; sin importar la octava) = el "croma". Lo ve el visualizador líquido
//! (Frame::chroma) y se comparte en %LOCALAPPDATA%\Norbanner\luna_notas.txt para las luces LED de Luna (luces.py),
//! ~20 veces por segundo, solo mientras el análisis corre (hay un visualizador y suena algo).

use std::{
    f32::consts::PI,
    path::PathBuf,
    sync::{Mutex, OnceLock},
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

/// Muestras que mira cada análisis de notas (potencia de dos).
pub const VENTANA: usize = 4096;
/// Notas por octava: do = 0 ... si = 11.
pub const NOTAS: usize = 12;

/// El color de cada nota (el mismo que usa luces.py): la rueda de colores dividida en 12, do = rojo.
pub const COLORES: [(f32, f32, f32); NOTAS] = [
    (1.00, 0.16, 0.16), // do      rojo
    (1.00, 0.45, 0.10), // do#     naranja
    (1.00, 0.80, 0.10), // re      amarillo
    (0.72, 1.00, 0.12), // re#     lima
    (0.20, 1.00, 0.25), // mi      verde
    (0.10, 1.00, 0.65), // fa      verde agua
    (0.10, 0.90, 1.00), // fa#     cian
    (0.15, 0.55, 1.00), // sol     azul cielo
    (0.25, 0.25, 1.00), // sol#    azul
    (0.58, 0.22, 1.00), // la      violeta
    (0.92, 0.20, 1.00), // la#     magenta
    (1.00, 0.20, 0.60), // si      rosa
];

pub struct Notas {
    muestras: Vec<f32>,
    ventana: Vec<f32>,
    croma: [f32; NOTAS],
    /// El oído de la voz (2026-12-19): la banda de la voz del análisis anterior y el flujo promedio.
    voz_antes: Vec<f32>,
    flujo_medio: f32,
    flujo_antes: f32,
    ultimo_inicio: Option<Instant>,
}

/// Parche Luna (2026-12-19). Usuario: "dale sensores a norbanner para que escuche la letra de la canción y la que le
/// sigue para disminuir el desfase... al pasar el tiempo norbanner aprenderá a poner las letras justo donde van".
/// Cada vez que algo ENTRA en la banda de la voz (250–3500 Hz: subida brusca del "flujo espectral" sobre su promedio)
/// se anota el instante (ms unix, ya corrido media ventana hacia atrás) y su fuerza. Luna (luna/letra_oido.py)
/// compara esos inicios con los renglones de la letra y aprende la corrección de cada renglón y de cada canción;
/// luna_widgets::posicion_de_letra la aplica. Se comparte en luna_voz.txt (los últimos 240: "ms fuerza").
pub const VOZ_HZ: (f32, f32) = (250.0, 3500.0);
static VOZ: Mutex<(Vec<(u128, f32)>, bool)> = Mutex::new((Vec::new(), false));

/// ¿Es un inicio de voz? flujo = subida de la banda; medio = su promedio lento; antes = el flujo anterior.
#[must_use]
pub fn es_inicio(flujo: f32, medio: f32, antes: f32) -> bool {
    flujo > medio * 1.8 + 1e-4 && flujo > antes
}

impl Default for Notas {
    fn default() -> Self {
        Self::new()
    }
}

impl Notas {
    #[must_use]
    pub fn new() -> Self {
        let ventana = (0..VENTANA)
            .map(|i| 0.5 - 0.5 * (2.0 * PI * i as f32 / (VENTANA - 1) as f32).cos())
            .collect();
        Self {
            muestras: Vec::with_capacity(VENTANA * 2),
            ventana,
            croma: [0.0; NOTAS],
            voz_antes: Vec::new(),
            flujo_medio: 0.0,
            flujo_antes: 0.0,
            ultimo_inicio: None,
        }
    }

    pub fn push(&mut self, mono: &[f32]) {
        self.muestras.extend_from_slice(mono);
        let sobra = self.muestras.len().saturating_sub(VENTANA);
        self.muestras.drain(..sobra);
    }

    /// Se apaga poco a poco (silencio).
    pub fn apagar(&mut self) -> [f32; NOTAS] {
        for c in &mut self.croma {
            *c *= 0.85;
        }
        self.croma
    }

    /// La fuerza de cada nota, 0–1 (la más fuerte = 1), suavizada.
    pub fn look(&mut self, rate: f32) -> [f32; NOTAS] {
        if self.muestras.len() < VENTANA {
            return self.croma;
        }
        let mut re: Vec<f32> = self.muestras.iter().zip(&self.ventana).map(|(s, w)| s * w).collect();
        let mut im = vec![0.0_f32; VENTANA];
        fft(&mut re, &mut im);
        let casilla = rate / VENTANA as f32;
        let mut crudo = [0.0_f32; NOTAS];
        for k in 1..VENTANA / 2 {
            let hz = k as f32 * casilla;
            if !(65.0..=4200.0).contains(&hz) {
                continue;
            }
            let midi = 69.0 + 12.0 * (hz / 440.0).log2();
            let cerca = midi.round();
            // Cuenta más lo que cae justo en la nota que lo que queda entre dos.
            let peso = (1.0 - (midi - cerca).abs() * 1.6).max(0.0);
            let nota = (cerca as i32).rem_euclid(NOTAS as i32) as usize;
            crudo[nota] += (re[k] * re[k] + im[k] * im[k]) * peso;
        }
        self.oir_voz(&re, &im, casilla, rate);
        let maximo = crudo.iter().copied().fold(0.0_f32, f32::max);
        for (c, v) in self.croma.iter_mut().zip(crudo) {
            // Más contraste: la nota que manda resalta, las que apenas suenan casi no.
            let objetivo = if maximo > 1e-9 { (v / maximo).powf(1.6) } else { 0.0 };
            *c = if objetivo > *c { *c * 0.4 + objetivo * 0.6 } else { *c * 0.8 + objetivo * 0.2 };
        }
        self.croma
    }

    /// Flujo espectral de la banda de la voz (magnitudes comprimidas con log, solo lo que SUBE).
    fn oir_voz(&mut self, re: &[f32], im: &[f32], casilla: f32, rate: f32) {
        let desde = (VOZ_HZ.0 / casilla).ceil() as usize;
        let hasta = ((VOZ_HZ.1 / casilla).floor() as usize).min(VENTANA / 2 - 1);
        if hasta <= desde {
            return;
        }
        let banda: Vec<f32> = (desde..=hasta).map(|k| (1.0 + 100.0 * (re[k] * re[k] + im[k] * im[k]).sqrt()).ln()).collect();
        let flujo = if self.voz_antes.len() == banda.len() {
            banda.iter().zip(&self.voz_antes).map(|(a, b)| (a - b).max(0.0)).sum::<f32>() / banda.len() as f32
        } else {
            0.0
        };
        self.voz_antes = banda;
        let ahora = Instant::now();
        let libre = self.ultimo_inicio.is_none_or(|t| ahora.duration_since(t) >= Duration::from_millis(180));
        if libre && self.flujo_medio > 0.0 && es_inicio(flujo, self.flujo_medio, self.flujo_antes) {
            self.ultimo_inicio = Some(ahora);
            // El centro de la ventana: media ventana antes de ahora.
            let atras = (VENTANA as f32 / 2.0 / rate * 1000.0) as u128;
            let ms = SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_millis()).saturating_sub(atras);
            if let Ok(mut voz) = VOZ.lock() {
                voz.0.push((ms, flujo / self.flujo_medio.max(1e-6)));
                let sobra = voz.0.len().saturating_sub(240);
                voz.0.drain(..sobra);
                voz.1 = true;
            }
        }
        self.flujo_antes = flujo;
        self.flujo_medio = if self.flujo_medio == 0.0 { flujo } else { self.flujo_medio * 0.97 + flujo * 0.03 };
    }
}

/// Escribe los inicios de voz nuevos en luna_voz.txt (solo si hubo alguno desde la última vez).
fn compartir_voz(carpeta: &std::path::Path) {
    let Ok(mut voz) = VOZ.lock() else { return };
    if !voz.1 {
        return;
    }
    voz.1 = false;
    let texto: String = voz.0.iter().map(|(ms, f)| format!("{ms} {f:.2}\n")).collect();
    drop(voz);
    let tmp = carpeta.join("luna_voz.tmp");
    if std::fs::write(&tmp, texto).is_ok() {
        let _ = std::fs::rename(&tmp, carpeta.join("luna_voz.txt"));
    }
}

/// Escribe las notas para las luces LED (cada ~50 ms; escritura atómica: temporal + renombrar).
/// Formato de una línea: `ms_unix nivel golpe c0 ... c11`.
pub fn compartir(croma: &[f32; NOTAS], nivel: f32, golpe: f32) {
    static ULTIMO: OnceLock<Mutex<Option<Instant>>> = OnceLock::new();
    let ultimo = ULTIMO.get_or_init(|| Mutex::new(None));
    let Ok(mut u) = ultimo.lock() else { return };
    if u.is_some_and(|t| t.elapsed() < Duration::from_millis(50)) {
        return;
    }
    *u = Some(Instant::now());
    drop(u);
    let Some(carpeta) = std::env::var_os("LOCALAPPDATA").map(|d| PathBuf::from(d).join("Norbanner")) else {
        return;
    };
    let ms = SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_millis());
    let mut linea = format!("{ms} {nivel:.3} {golpe:.3}");
    for c in croma {
        linea.push_str(&format!(" {c:.3}"));
    }
    linea.push('\n');
    let tmp = carpeta.join("luna_notas.tmp");
    if std::fs::write(&tmp, linea).is_ok() {
        let _ = std::fs::rename(&tmp, carpeta.join("luna_notas.txt"));
    }
    compartir_voz(&carpeta);
}

fn fft(re: &mut [f32], im: &mut [f32]) {
    let n = re.len();
    let mut j = 0;
    for i in 1..n {
        let mut bit = n >> 1;
        while j & bit != 0 {
            j ^= bit;
            bit >>= 1;
        }
        j |= bit;
        if i < j {
            re.swap(i, j);
            im.swap(i, j);
        }
    }
    let mut len = 2;
    while len <= n {
        let angulo = -2.0 * PI / len as f32;
        let (w_im, w_re) = angulo.sin_cos();
        for inicio in (0..n).step_by(len) {
            let (mut c_re, mut c_im) = (1.0_f32, 0.0_f32);
            for k in 0..len / 2 {
                let (a, b) = (inicio + k, inicio + k + len / 2);
                let t_re = re[b] * c_re - im[b] * c_im;
                let t_im = re[b] * c_im + im[b] * c_re;
                re[b] = re[a] - t_re;
                im[b] = im[a] - t_im;
                re[a] += t_re;
                im[a] += t_im;
                let sig = c_re * w_re - c_im * w_im;
                c_im = c_re * w_im + c_im * w_re;
                c_re = sig;
            }
        }
        len <<= 1;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn un_la_enciende_la() {
        let rate = 48_000.0;
        let mut n = Notas::new();
        let tono: Vec<f32> = (0..VENTANA * 2).map(|i| (2.0 * PI * 440.0 * i as f32 / rate).sin() * 0.5).collect();
        n.push(&tono);
        let mut c = n.look(rate);
        for _ in 0..5 {
            c = n.look(rate);
        }
        let mayor = c.iter().enumerate().max_by(|a, b| a.1.total_cmp(b.1)).map(|(i, _)| i);
        assert_eq!(mayor, Some(9)); // la
    }

    #[test]
    fn la_voz_que_entra_se_anota() {
        assert!(es_inicio(0.5, 0.1, 0.2));
        assert!(!es_inicio(0.15, 0.1, 0.05)); // apenas sobre el promedio
        assert!(!es_inicio(0.5, 0.1, 0.6)); // ya iba bajando
    }
}
