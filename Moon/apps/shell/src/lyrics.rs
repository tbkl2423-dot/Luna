//! Lyric timing for the current recording. Line timing is available as an early fallback
//! while an independent lookup checks for word cues. The nearby Apple Music queue can
//! prepare the next recording on a separate worker without blocking the current one.

use std::{
    collections::HashMap,
    sync::{
        Arc, Mutex,
        mpsc::{self, Receiver, SyncSender},
    },
    thread,
    time::Duration,
};

use moon_core::lyrics::{self, Line};
use windows::{
    Win32::{
        Foundation::{HWND, LPARAM, WPARAM},
        Networking::WinHttp::{
            INTERNET_DEFAULT_HTTPS_PORT, WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY, WINHTTP_FLAG_SECURE,
            WINHTTP_QUERY_FLAG_NUMBER, WINHTTP_QUERY_STATUS_CODE, WinHttpCloseHandle,
            WinHttpConnect, WinHttpOpen, WinHttpOpenRequest, WinHttpQueryDataAvailable,
            WinHttpQueryHeaders, WinHttpReadData, WinHttpReceiveResponse, WinHttpSendRequest,
            WinHttpSetTimeouts,
        },
        UI::WindowsAndMessaging::PostMessageW,
    },
    core::{HSTRING, PCWSTR, w},
};

const LRCLIB: &str = "lrclib.net";
const UNISON: &str = "unison.betterlyrics.org";
const BETTER_LYRICS: &str = "api.betterlyrics.org";
/// Unison versions fetched to choose from; each is a request.
const UNISON_TRIES: usize = 3;
/// lrclib asks clients to name themselves.
const AGENT: PCWSTR = w!("Moon (https://github.com/tbkl2423-dot/Luna)");
/// Lyric files are small; anything bigger is not one.
// A search answers with every version of the song, each with its plain and
// its synced lyrics: 600 KB for a popular song is common.
const MAX_BYTES: usize = 8 * 1024 * 1024;

/// Which song a lookup is for.
#[derive(Clone, Debug, PartialEq, Eq, Hash)]
pub struct Song {
    pub title: String,
    pub artist: String,
    /// Helps choose between versions of the song.
    pub album: String,
    /// The recording's length in whole seconds. Part of the key: right
    /// after a song change a player can report the new title with the old
    /// song's length, and that lookup must not stand in for the real one.
    pub seconds: u64,
}

/// A provisional line-timed result can arrive before the word-timed lookup finishes.
type Found = (Song, Result<Option<Arc<Vec<Line>>>, ()>, bool);

pub struct Fetcher {
    requests: SyncSender<Song>,
    anticipadas: SyncSender<Song>,
    results: Arc<Mutex<Vec<Found>>>,
    cache: HashMap<Song, Option<Arc<Vec<Line>>>>,
    pending: std::collections::HashSet<Song>,
    /// Cuándo falló cada búsqueda: se repite, pero no enseguida.
    fallidas: HashMap<Song, std::time::Instant>,
}

impl Fetcher {
    pub fn start(hwnd: HWND, message: u32) -> Option<Self> {
        let (requests, inbox) = mpsc::sync_channel(1);
        let (anticipadas, proxima) = mpsc::sync_channel(1);
        let results = Arc::new(Mutex::new(Vec::new()));
        let window = hwnd.0 as isize;
        for (canal, nombre, progresiva) in [(inbox, "moon-lyrics", true),
                                            (proxima, "moon-lyrics-next", false)] {
            let results = results.clone();
            thread::Builder::new().name(nombre.into())
                .spawn(move || run(&canal, &results, window, message, progresiva)).ok()?;
        }
        Some(Self { requests, anticipadas, results, cache: HashMap::new(), pending: Default::default(), fallidas: HashMap::new() })
    }

    pub fn get(&mut self, song: &Song, length: Option<Duration>) -> Option<Option<Arc<Vec<Line>>>> {
        if let Some(known) = self.cache.get(song) {
            // Sona puede guardar la letra después de que aquí no se encontró ninguna.
            if known.is_none() && let Some(lines) = sona(song) {
                let lines = Some(Arc::new(lines));
                self.cache.insert(song.clone(), lines.clone());
                return Some(lines);
            }
            return Some(known.clone());
        }
        if self.fallidas.get(song).is_some_and(|t| t.elapsed() < REINTENTO) {
            return None;
        }
        if length.is_some() && !self.pending.contains(song) && self.requests.try_send(song.clone()).is_ok() {
            self.pending.insert(song.clone());
        }
        None
    }

    pub fn anticipar(&mut self, song: Song) {
        if !self.cache.contains_key(&song) && !self.pending.contains(&song)
            && self.anticipadas.try_send(song.clone()).is_ok() {
            self.pending.insert(song);
        }
    }

    pub fn collect(&mut self) {
        let finished = self.results.lock().map(|mut r| std::mem::take(&mut *r)).unwrap_or_default();
        for (song, outcome, finalizado) in finished {
            if finalizado {
                self.pending.remove(&song);
            }
            if outcome.is_ok() {
                self.fallidas.remove(&song);
            }
            match outcome {
                Ok(lines) => {
                    if lines.is_none() {
                        moon_shell::log::line(&format!("lyrics: no synced lyrics for {:?} by {}", song.title, song.artist));
                    }
                    self.cache.insert(song, lines);
                }
                Err(()) => {
                    moon_shell::log::line(&format!(
                        "lyrics: lookup failed for {:?} by {}; will try again", song.title, song.artist
                    ));
                    self.fallidas.insert(song, std::time::Instant::now());
                }
            }
        }
    }
}

fn run(inbox: &Receiver<Song>, results: &Mutex<Vec<Found>>, window: isize, message: u32, progresiva: bool) {
    while let Ok(song) = inbox.recv() {
        let publicar = |outcome: Result<Option<Vec<Line>>, ()>, finalizado| {
            if let Ok(mut queue) = results.lock() {
                queue.push((song.clone(), outcome.map(|lines| lines.map(Arc::new)), finalizado));
            }
            // SAFETY: Posts a notification by value to the shell's own window.
            unsafe {
                let _ = PostMessageW(Some(HWND(window as *mut _)), message, WPARAM(0), LPARAM(0));
            }
        };
        let length = Some(Duration::from_secs(song.seconds));
        let outcome = lookup_progressive(&song, length, |lines| {
            if progresiva {
                publicar(Ok(Some(lines.to_vec())), false);
            }
        });
        publicar(outcome, true);
    }
}

/// Cuánto se espera para repetir una búsqueda que falló.
const REINTENTO: Duration = Duration::from_secs(15);

fn temporizada_por_palabra(lines: &[Line]) -> bool {
    let cantadas = lines.iter().filter(|l| !l.text.trim().is_empty()).count();
    cantadas > 0 && lines.iter().filter(|l| !l.words.is_empty()).count() * 2 >= cantadas
}

fn lookup_progressive(
    song: &Song, length: Option<Duration>, provisional: impl FnOnce(&[Line]),
) -> Result<Option<Vec<Line>>, ()> {
    thread::scope(|scope| {
        let precisa = scope.spawn(|| {
            let mejor = better_lyrics(song, length);
            if mejor.as_ref().is_ok_and(|r| r.as_ref().is_some_and(|l| temporizada_por_palabra(l))) {
                return mejor;
            }
            let comunidad = unison(song, length);
            if comunidad.as_ref().is_ok_and(|r| r.as_ref().is_some_and(|l| temporizada_por_palabra(l))) {
                return comunidad;
            }
            match (mejor, comunidad) {
                (Ok(Some(lines)), _) | (_, Ok(Some(lines))) => Ok(Some(lines)),
                (Err(()), _) | (_, Err(())) => Err(()),
                _ => Ok(None),
            }
        });
        let basica = lrclib(song, length).and_then(|found| match (found, subida_por_otro(song)) {
            (None, Some(otra)) => lrclib(&otra, length),
            (found, _) => Ok(found),
        });
        if let Ok(Some(lines)) = &basica {
            provisional(lines);
        }
        let precisa = precisa.join().unwrap_or(Err(()));
        match (basica, precisa) {
            (_, Ok(Some(lines))) if temporizada_por_palabra(&lines) => Ok(Some(lines)),
            (Ok(Some(lines)), _) | (_, Ok(Some(lines))) => Ok(Some(lines)),
            // Sona usa LRCLIB, igual que aquí: la que guardó solo hace falta cuando el servicio no contesta o no la tiene.
            (basica, precisa) => match sona(song) {
                Some(lines) => Ok(Some(lines)),
                None if basica.is_err() || precisa.is_err() => Err(()),
                None => Ok(None),
            },
        }
    })
}

/// La letra que Sona ya guardó en esta PC para esta grabación (2026-12-23; la publica luna/sona.py en
/// luna_letras_sona.json). Solo si dura lo mismo.
fn sona(song: &Song) -> Option<Vec<Line>> {
    let ruta = std::path::PathBuf::from(std::env::var_os("LOCALAPPDATA")?).join("Norbanner").join("luna_letras_sona.json");
    // Se consulta seguido y puede traer cientos de letras: solo se relee cuando cambió.
    static LEIDAS: std::sync::Mutex<Option<(std::time::SystemTime, serde_json::Value)>> = std::sync::Mutex::new(None);
    let sello = std::fs::metadata(&ruta).ok()?.modified().ok()?;
    let mut leidas = LEIDAS.lock().ok()?;
    if leidas.as_ref().is_none_or(|(s, _)| *s != sello) {
        *leidas = Some((sello, serde_json::from_slice(&std::fs::read(&ruta).ok()?).ok()?));
    }
    letra_de_sona(&leidas.as_ref()?.1, song)
}

fn letra_de_sona(todas: &serde_json::Value, song: &Song) -> Option<Vec<Line>> {
    let clave = |t: &str| t.chars().flat_map(char::to_lowercase).filter(|c| c.is_alphanumeric()).collect::<String>();
    let artista = song.artist.split(" — ").next().unwrap_or_default();
    let e = todas.get(format!("{}\t{}", clave(&song.title), clave(artista)))?;
    let dura = e.get("segundos")?.as_f64()?;
    if (dura - song.seconds as f64).abs() > 1.8 {
        return None;
    }
    let lines = lyrics::parse_cues(field(e, "lrc"));
    (!lines.is_empty()).then_some(lines)
}

#[cfg(test)]
mod pruebas_sona {
    use super::*;

    #[test]
    fn solo_vale_la_de_la_misma_grabacion() {
        let todas = serde_json::json!({"miprueba\tartista": {"segundos": 200.4,
            "lrc": "[00:01.00]Uno\n[00:02.50]Dos"}});
        let song = |seconds| Song { title: "Mi prueba".into(), artist: "Artista — Disco".into(), album: String::new(), seconds };
        assert_eq!(letra_de_sona(&todas, &song(200)).unwrap().len(), 2);
        assert!(letra_de_sona(&todas, &song(215)).is_none());
    }
}

/// "Radiohead - Creep" subida por otra cuenta: el artista es el del título, no quien lo subió.
fn subida_por_otro(song: &Song) -> Option<Song> {
    let title = lyrics::clean_title(&song.title, &song.artist);
    let (artist, title) = title.split_once(" - ")?;
    let (artist, title) = (artist.trim(), title.trim());
    (!artist.is_empty() && !title.is_empty() && !lyrics::is_live(title.split('(').next().unwrap_or(title)))
        .then(|| Song { title: title.into(), artist: artist.into(), album: String::new(), seconds: song.seconds })
}

#[cfg(test)]
fn lookup(song: &Song, length: Option<Duration>) -> Result<Option<Vec<Line>>, ()> {
    lookup_progressive(song, length, |_| {})
}

/// Looks the song up on lrclib as lyric services name it (players add "(Official
/// Video)", "Artist - " and guest lists that the services do not have):
/// first by title and main artist, then with a general search, then with
/// the player's own words. [`lyrics::pick`] chooses among the versions with
/// synced lyrics each time; the first search that yields one wins.
fn lrclib(song: &Song, length: Option<Duration>) -> Result<Option<Vec<Line>>, ()> {
    let title = lyrics::clean_title(&song.title, &song.artist);
    let artist = lyrics::main_artist(&song.artist);
    if title.is_empty() {
        return Ok(None);
    }
    let mut searches = Vec::new();
    let mut by_fields = format!("/api/search?track_name={}", encode(&title));
    if !artist.is_empty() {
        by_fields.push_str(&format!("&artist_name={}", encode(&artist)));
    }
    searches.push(by_fields);
    searches.push(format!(
        "/api/search?q={}",
        encode(format!("{title} {artist}").trim())
    ));
    if title != song.title.trim() || artist != song.artist.trim() {
        let mut raw = format!("/api/search?track_name={}", encode(song.title.trim()));
        if !song.artist.trim().is_empty() {
            raw.push_str(&format!("&artist_name={}", encode(song.artist.trim())));
        }
        searches.push(raw);
    }
    let live = lyrics::live_song(&title);
    if let Some(name) = &live {
        searches.push(format!("/api/search?track_name={}&artist_name={}", encode(name), encode(&artist)));
        searches.push(format!("/api/search?q={}", encode(&format!("{name} {artist} live"))));
        if song.title.to_lowercase().contains("unplugged") {
            searches.push(format!("/api/search?q={}", encode(&format!("{name} {artist} unplugged"))));
        }
    }
    let artist_lower = artist.to_lowercase();
    // A search that could not reach the service makes the whole lookup a
    // failure (tried again later) unless another one found the lyrics.
    let mut failed = false;
    let found = searches.iter().find_map(|path| {
        let body = match get(LRCLIB, path) {
            Ok(Some(body)) => body,
            Ok(None) => return None,
            Err(()) => {
                failed = true;
                return None;
            }
        };
        let results: Vec<serde_json::Value> = serde_json::from_slice(&body).ok()?;
        let mut versions = Vec::new();
        let mut candidates = Vec::new();
        for result in &results {
            // A general search also finds other artists' songs of that name.
            let theirs = result
                .get("artistName")
                .and_then(serde_json::Value::as_str)
                .unwrap_or_default()
                .to_lowercase();
            if !artist_lower.is_empty() && !theirs.contains(&artist_lower) {
                continue;
            }
            // A concert's times are its own: a studio version as long as it by chance would be out of step.
            if live.is_some() && !lyrics::is_live(field(result, "trackName")) && !lyrics::is_live(field(result, "albumName")) {
                continue;
            }
            let Some(lines) = result
                .get("syncedLyrics")
                .and_then(serde_json::Value::as_str)
                .map(lyrics::parse_cues)
                .filter(|lines| !lines.is_empty())
            else {
                continue;
            };
            // Un concierto que «empieza a cantarse» casi a la mitad está marcado sobre otra grabación (o un disco entero).
            if live.is_some() && length.is_some_and(|l| lines[0].at > l.mul_f64(0.4)) {
                continue;
            }
            candidates.push(lyrics::Candidate {
                duration: result.get("duration").and_then(serde_json::Value::as_f64),
                album: result
                    .get("albumName")
                    .and_then(serde_json::Value::as_str)
                    .unwrap_or_default()
                    .to_string(),
                first: lines[0].at,
            });
            versions.push(lines);
        }
        let chosen = grabacion_exacta(&candidates, length, &song.album)?;
        Some(versions.swap_remove(chosen))
    });
    match found {
        Some(lines) => Ok(Some(lines)),
        None if failed => Err(()),
        None => Ok(None),
    }
}

/// Rechaza duraciones de otra edición antes de comparar marcas o álbumes.
fn grabacion_exacta(candidatos: &[lyrics::Candidate], duracion: Option<Duration>, album: &str) -> Option<usize> {
    let duracion = duracion?.as_secs_f64();
    let album = album.trim().to_lowercase();
    let validos: Vec<_> = candidatos.iter().enumerate().filter(|(_, c)| c.duration.is_some_and(|d|
        // Los dos lados vienen redondeados a segundos: la misma grabación puede diferir en dos y fracción.
        d.is_finite() && (d - duracion).abs() <= 2.5)).collect();
    let mismo_album = |c: &lyrics::Candidate| !album.is_empty() && c.album.trim().to_lowercase() == album;
    let coincide_album = validos.iter().any(|(_, c)| mismo_album(c));
    let elegibles: Vec<_> = validos.into_iter().filter(|(_, c)| !coincide_album || mismo_album(c)).collect();
    let datos: Vec<_> = elegibles.iter().map(|(_, c)| (*c).clone()).collect();
    lyrics::pick(&datos, Some(duracion), &album).map(|i| elegibles[i].0)
}

#[cfg(test)]
mod pruebas_edicion_letra {
    use super::*;

    #[test]
    fn el_artista_del_titulo_cuando_lo_subio_otro() {
        let song = |t: &str, a: &str| Song { title: t.into(), artist: a.into(), album: String::new(), seconds: 200 };
        let otra = subida_por_otro(&song("Radiohead - Creep (Best live performance)", "LuigyAguilar02")).unwrap();
        assert_eq!((otra.title.as_str(), otra.artist.as_str()), ("Creep (Best live performance)", "Radiohead"));
        assert!(subida_por_otro(&song("Creep", "Radiohead")).is_none());
        assert!(subida_por_otro(&song("Night Drive - Live", "Some Band")).is_none());
    }

    #[test]
    fn descarta_otro_master_y_prefiere_album_si_tiene_la_duracion() {
        let opciones = [(Some(230.0), "Disco"), (None, "Disco"), (Some(238.0), "Otro"),
                        (Some(239.0), "Disco")].map(|(duration, album)| lyrics::Candidate {
            duration, album: album.into(), first: Duration::from_secs(7),
        });
        assert_eq!(grabacion_exacta(&opciones, Some(Duration::from_secs(238)), "Disco"), Some(3));
        assert_eq!(grabacion_exacta(&opciones[..2], Some(Duration::from_secs(238)), "Disco"), None);
    }
}

/// A string field of a JSON object, or "".
fn field<'a>(value: &'a serde_json::Value, key: &str) -> &'a str {
    value
        .get(key)
        .and_then(serde_json::Value::as_str)
        .unwrap_or_default()
}

/// Unison, Better Lyrics' community lyrics: a search by title and artist,
/// then the best-rated synced versions of that title by that artist, of
/// which [`lyrics::pick`] chooses the one that fits the song's length.
fn unison(song: &Song, length: Option<Duration>) -> Result<Option<Vec<Line>>, ()> {
    let title = lyrics::clean_title(&song.title, &song.artist);
    let artist = lyrics::main_artist(&song.artist);
    if title.is_empty() {
        return Ok(None);
    }
    let path = format!(
        "/lyrics/search?q={}",
        encode(format!("{title} {artist}").trim())
    );
    let Some(body) = get(UNISON, &path)? else {
        return Ok(None);
    };
    let Ok(found) = serde_json::from_slice::<serde_json::Value>(&body) else {
        return Ok(None);
    };
    let (title_lower, artist_lower) = (title.to_lowercase(), artist.to_lowercase());
    let mut entries: Vec<&serde_json::Value> = found
        .get("data")
        .and_then(serde_json::Value::as_array)
        .map(|data| data.iter().collect())
        .unwrap_or_default();
    // Other artists' songs and covers come up too, and unsynced texts.
    entries.retain(|entry| {
        let theirs = field(entry, "artist");
        let name = lyrics::clean_title(field(entry, "song"), theirs);
        field(entry, "syncType") != "plain"
            && (artist_lower.is_empty() || theirs.to_lowercase().contains(&artist_lower))
            && name.to_lowercase() == title_lower
    });
    let score = |entry: &serde_json::Value| {
        entry
            .get("effectiveScore")
            .and_then(serde_json::Value::as_f64)
            .unwrap_or(0.0)
    };
    entries.sort_by(|a, b| score(b).total_cmp(&score(a)));
    let mut versions = Vec::new();
    let mut candidates = Vec::new();
    for entry in entries.into_iter().take(UNISON_TRIES) {
        let Some(id) = entry.get("id").and_then(serde_json::Value::as_u64) else {
            continue;
        };
        let Some(body) = get(UNISON, &format!("/lyrics/{id}"))? else {
            continue;
        };
        let Some(data) = serde_json::from_slice::<serde_json::Value>(&body)
            .ok()
            .and_then(|value| value.get("data").cloned())
        else {
            continue;
        };
        let text = field(&data, "lyrics");
        let lines = match field(&data, "format") {
            "ttml" => lyrics::parse_ttml_cues(text),
            "lrc" => lyrics::parse_cues(text),
            _ => continue,
        };
        if lines.is_empty() {
            continue;
        }
        candidates.push(lyrics::Candidate {
            duration: entry.get("duration").and_then(serde_json::Value::as_f64),
            album: field(&data, "album").to_string(),
            first: lines[0].at,
        });
        versions.push(lines);
    }
    Ok(
        grabacion_exacta(&candidates, length, &song.album)
            .map(|chosen| versions.swap_remove(chosen)),
    )
}

/// The Better Lyrics API, which matches the song by title, artist, album
/// and length itself and answers with TTML. Without a key it only serves
/// the songs it already has; any other is "not found".
fn better_lyrics(song: &Song, length: Option<Duration>) -> Result<Option<Vec<Line>>, ()> {
    let title = lyrics::clean_title(&song.title, &song.artist);
    let artist = lyrics::main_artist(&song.artist);
    if title.is_empty() || artist.is_empty() {
        return Ok(None);
    }
    let mut path = format!("/getLyrics?s={}&a={}", encode(&title), encode(&artist));
    if !song.album.trim().is_empty() {
        path.push_str(&format!("&al={}", encode(song.album.trim())));
    }
    if let Some(length) = length.filter(|l| !l.is_zero()) {
        path.push_str(&format!("&d={}", length.as_secs_f64().round() as u64));
    }
    let Some(body) = get(BETTER_LYRICS, &path)? else {
        return Ok(None);
    };
    Ok(serde_json::from_slice::<serde_json::Value>(&body)
        .ok()
        .map(|value| lyrics::parse_ttml_cues(field(&value, "ttml")))
        .filter(|lines| !lines.is_empty())
        .filter(|lines| validas_para_duracion(lines, length)))
}

fn validas_para_duracion(lines: &[Line], length: Option<Duration>) -> bool {
    length.is_none_or(|length| lines.iter().rev().find(|l| !l.text.is_empty()).is_some_and(|ultima| {
        let fin = ultima.words.last().map_or(ultima.at, |w| w.at);
        fin <= length + Duration::from_millis(1800)
            && length.saturating_sub(fin) <= Duration::from_secs(45).max(length / 3)
    }))
}

/// Percent-encodes a query value.
fn encode(value: &str) -> String {
    let mut out = String::with_capacity(value.len() * 3);
    for byte in value.bytes() {
        if byte.is_ascii_alphanumeric() || matches!(byte, b'-' | b'_' | b'.' | b'~') {
            out.push(byte as char);
        } else {
            out.push_str(&format!("%{byte:02X}"));
        }
    }
    out
}

/// Closes a WinHTTP handle when dropped.
struct Handle(*mut core::ffi::c_void);

impl Handle {
    fn new(raw: *mut core::ffi::c_void) -> Option<Self> {
        (!raw.is_null()).then_some(Self(raw))
    }
}

impl Drop for Handle {
    fn drop(&mut self) {
        // SAFETY: The handle came from WinHTTP and is closed once.
        unsafe {
            let _ = WinHttpCloseHandle(self.0);
        }
    }
}

/// An HTTPS GET of `path` on `host`: the body of a 200 response,
/// `Ok(None)` for any other answer (nothing there), `Err` when the service
/// could not be reached or did not answer in time.
pub(crate) fn get(host: &str, path: &str) -> Result<Option<Vec<u8>>, ()> {
    get_with_timeout(host, path, 8000)
}

/// A shorter timeout for small, latency-sensitive requests such as weather.
pub(crate) fn get_with_timeout(
    host: &str,
    path: &str,
    timeout_ms: i32,
) -> Result<Option<Vec<u8>>, ()> {
    match request(host, path, timeout_ms) {
        Some((200, body)) => Ok(Some(body)),
        // 2026-12-23: saturado o caído no es «no existe»; se guardaba como que la canción no tiene letra.
        Some((estado, _)) if saturado(estado) => Err(()),
        Some(_) => Ok(None),
        None => Err(()),
    }
}

fn saturado(estado: u32) -> bool {
    matches!(estado, 408 | 429 | 500..=599)
}

/// The status and, for a 200, the body; `None` on a transport failure.
fn request(host: &str, path: &str, timeout_ms: i32) -> Option<(u32, Vec<u8>)> {
    // SAFETY: Plain WinHTTP calls on handles owned by this function; each
    // buffer outlives the call that fills it.
    unsafe {
        let session = Handle::new(WinHttpOpen(
            AGENT,
            WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY,
            PCWSTR::null(),
            PCWSTR::null(),
            0,
        ))?;
        // The service can take several seconds to search.
        WinHttpSetTimeouts(
            session.0,
            timeout_ms,
            timeout_ms,
            timeout_ms,
            timeout_ms.saturating_mul(2),
        )
        .ok()?;
        let host = HSTRING::from(host);
        let connection = Handle::new(WinHttpConnect(
            session.0,
            &host,
            INTERNET_DEFAULT_HTTPS_PORT,
            0,
        ))?;
        let object = HSTRING::from(path);
        let request = Handle::new(WinHttpOpenRequest(
            connection.0,
            w!("GET"),
            &object,
            PCWSTR::null(),
            PCWSTR::null(),
            std::ptr::null(),
            WINHTTP_FLAG_SECURE,
        ))?;
        WinHttpSendRequest(request.0, None, None, 0, 0, 0).ok()?;
        WinHttpReceiveResponse(request.0, std::ptr::null_mut()).ok()?;
        let mut status = 0u32;
        let mut size = std::mem::size_of::<u32>() as u32;
        WinHttpQueryHeaders(
            request.0,
            WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER,
            PCWSTR::null(),
            Some((&raw mut status).cast()),
            &raw mut size,
            std::ptr::null_mut(),
        )
        .ok()?;
        if status != 200 {
            return Some((status, Vec::new()));
        }
        let mut body = Vec::new();
        loop {
            let mut available = 0u32;
            WinHttpQueryDataAvailable(request.0, &raw mut available).ok()?;
            if available == 0 {
                break;
            }
            let start = body.len();
            if start + available as usize > MAX_BYTES {
                return None;
            }
            body.resize(start + available as usize, 0);
            let mut read = 0u32;
            WinHttpReadData(
                request.0,
                body[start..].as_mut_ptr().cast(),
                available,
                &raw mut read,
            )
            .ok()?;
            body.truncate(start + read as usize);
        }
        Some((200, body))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn song(title: &str, artist: &str, album: &str, seconds: u64) -> Song {
        Song {
            title: title.into(),
            artist: artist.into(),
            album: album.into(),
            seconds,
        }
    }

    fn show(source: &str, found: Result<Option<Vec<Line>>, ()>) -> usize {
        match found {
            Ok(Some(lines)) => {
                let first = lines.iter().find(|l| !l.text.is_empty());
                println!(
                    "{source}: {} lines, {} with word times; first {:?} at {:?}",
                    lines.len(),
                    lines.iter().filter(|l| !l.words.is_empty()).count(),
                    first.map(|l| &l.text),
                    first.map(|l| l.at)
                );
                lines.len()
            }
            Ok(None) => {
                println!("{source}: not found");
                0
            }
            Err(()) => {
                println!("{source}: unreachable");
                0
            }
        }
    }

    /// Asks the real services (run with `--ignored --nocapture`).
    #[test]
    #[ignore = "needs the network"]
    fn finds_lyrics_on_every_service() {
        let cases = [
            song("In the End", "Linkin Park", "Hybrid Theory", 216),
            song("Blinding Lights", "The Weeknd", "After Hours", 200),
            song("Good Things Go", "Linkin Park", "From Zero", 207),
            song("Kings & Queens", "Ava Max", "Heaven & Hell", 162),
        ];
        let mut unison_found = 0;
        let mut better_found = 0;
        for case in &cases {
            let length = Some(Duration::from_secs(case.seconds));
            println!("== {} - {}", case.artist, case.title);
            show("lrclib", lrclib(case, length));
            unison_found += show("unison", unison(case, length)).min(1);
            better_found += show("better lyrics", better_lyrics(case, length)).min(1);
            assert!(show("lookup", lookup(case, length)) > 0);
        }
        assert!(unison_found > 0 && better_found > 0);
    }

    /// Songs from `MOON_LYRICS_SONGS` ("title|artist|seconds;…"),
    /// to see which service finds each (run with `--ignored --nocapture`).
    #[test]
    #[ignore = "needs the network"]
    fn tries_listed_songs() {
        let list = std::env::var("MOON_LYRICS_SONGS").unwrap_or_default();
        for item in list.split(';').filter(|s| !s.trim().is_empty()) {
            let parts: Vec<&str> = item.split('|').collect();
            let [title, artist, seconds] = parts.as_slice() else {
                continue;
            };
            let case = song(title, artist, "", seconds.parse().unwrap_or(0));
            let length = (case.seconds > 0).then(|| Duration::from_secs(case.seconds));
            println!("== {artist} - {title}");
            for (name, source) in [
                ("lrclib", lrclib as fn(&Song, Option<Duration>) -> _),
                ("unison", unison),
                ("better lyrics", better_lyrics),
            ] {
                show(name, source(&case, length));
            }
        }
    }

    #[test]
    fn un_servicio_saturado_no_es_una_cancion_sin_letra() {
        assert!(saturado(429) && saturado(503) && !saturado(404) && !saturado(200));
    }

    #[test]
    fn encodes_query_values() {
        assert_eq!(encode("A b&c"), "A%20b%26c");
        assert_eq!(encode("ñ"), "%C3%B1");
        assert_eq!(encode("safe-_.~"), "safe-_.~");
    }
}
