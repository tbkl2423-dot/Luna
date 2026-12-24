// LunaApple: el control remoto de la app de Apple Music.
//
// Con la cuenta de Apple puesta suena la app oficial, con la sesion de la persona; aqui solo se le pide que toque, pause o
// adelante, como lo haria un lector de pantalla. No se toca, copia ni guarda su audio.
//
// Ordenes por la entrada, una por linea y separadas con tabuladores:
//   abre | prepara <pais> <album> <cancion> | pon <n> <pais> <album> <cancion> <segundos> <desde> <tocar> <titulo>
//   sigue | pausa | ve <segundos> | vol <0..1> | suelta
//   guarda <n> <pais> <album> <cancion> <segundos> <titulo> favorita <0|1>
//   guarda <n> <pais> <album> <cancion> <segundos> <titulo> lista <nombre de la playlist>
// Avisos por la salida: sonando|pausa|fin <n>, fallo <n> <motivo>, va <n> <segundo> <dura> <nivel>, hecho <n> <motivo o vacio>.
#include <windows.h>

#include <comutil.h>
#include <audiopolicy.h>
#include <endpointvolume.h>
#include <mmdeviceapi.h>
#include <shellapi.h>
#include <uiautomation.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <deque>
#include <mutex>
#include <optional>
#include <string>
#include <thread>
#include <vector>

#include <winrt/Windows.Foundation.Collections.h>
#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Media.Control.h>

using namespace winrt::Windows::Media::Control;
using winrt::com_ptr;
using Reloj = std::chrono::steady_clock;

namespace {

constexpr wchar_t kApp[] =
    L"shell:AppsFolder\\AppleInc.AppleMusicWin_nzyj5cx40ttqa!App";

double Desde(Reloj::time_point t) {
  return std::chrono::duration<double>(Reloj::now() - t).count();
}

// ------------------------------------------------------------- ordenes y avisos

std::mutex candado;
std::deque<std::vector<std::wstring>> ordenes;
HANDLE hay_orden = CreateEventW(nullptr, FALSE, FALSE, nullptr);

std::wstring Ancho(const std::string& s) {
  const int n = MultiByteToWideChar(CP_UTF8, 0, s.data(), static_cast<int>(s.size()), nullptr, 0);
  std::wstring w(n, L'\0');
  MultiByteToWideChar(CP_UTF8, 0, s.data(), static_cast<int>(s.size()), w.data(), n);
  return w;
}

void Mete(std::vector<std::wstring> o) {
  {
    std::lock_guard<std::mutex> g(candado);
    ordenes.push_back(std::move(o));
  }
  SetEvent(hay_orden);
}

void Lee() {
  const HANDLE entra = GetStdHandle(STD_INPUT_HANDLE);
  std::string junto;
  char b[1024];
  DWORD n = 0;
  while (ReadFile(entra, b, sizeof(b), &n, nullptr) && n > 0) {
    junto.append(b, n);
    for (size_t fin; (fin = junto.find('\n')) != std::string::npos;) {
      std::string linea = junto.substr(0, fin);
      junto.erase(0, fin + 1);
      if (!linea.empty() && linea.back() == '\r') linea.pop_back();
      std::vector<std::wstring> partes;
      for (size_t i = 0; i <= linea.size();) {
        const size_t j = std::min(linea.find('\t', i), linea.size());
        partes.push_back(Ancho(linea.substr(i, j - i)));
        i = j + 1;
      }
      Mete(std::move(partes));
    }
  }
  Mete({L"suelta"});  // Sona se cerro
  Mete({L"adios"});
}

// Llego otra cancion, o ya no se quiere: lo que se estaba buscando no sirve.
bool HayOtra() {
  std::lock_guard<std::mutex> g(candado);
  return std::any_of(ordenes.begin(), ordenes.end(), [](const auto& o) {
    return o[0] == L"pon" || o[0] == L"suelta";
  });
}

void Di(const std::string& linea) {
  const std::string l = linea + "\n";
  DWORD n = 0;
  WriteFile(GetStdHandle(STD_OUTPUT_HANDLE), l.data(), static_cast<DWORD>(l.size()), &n, nullptr);
}

// Abrir programas y enlaces es cosa de un hilo STA; desde el de aqui, Windows a veces no hace nada.
bool Abrir(const std::wstring& que) {
  bool bien = false;
  std::thread([&] {
    const HRESULT hr = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE);
    SHELLEXECUTEINFOW s{sizeof(s)};
    s.fMask = SEE_MASK_NOASYNC | SEE_MASK_FLAG_NO_UI;
    s.lpVerb = L"open";
    s.lpFile = que.c_str();
    s.nShow = SW_SHOWNOACTIVATE;
    bien = ShellExecuteExW(&s);
    if (SUCCEEDED(hr)) CoUninitialize();
  }).join();
  return bien;
}

// ------------------------------------------------------------- la ventana

std::wstring Programa(DWORD pid) {
  std::wstring r;
  if (HANDLE p = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, pid)) {
    wchar_t ruta[MAX_PATH];
    DWORD n = MAX_PATH;
    if (QueryFullProcessImageNameW(p, 0, ruta, &n)) {
      r = ruta;
      r = r.substr(r.find_last_of(L'\\') + 1);
    }
    CloseHandle(p);
  }
  return r;
}

HWND Ventana() {
  HWND h = nullptr;
  EnumWindows(
      [](HWND w, LPARAM sale) -> BOOL {
        wchar_t clase[64] = {};
        GetClassNameW(w, clase, 64);
        if (wcscmp(clase, L"WinUIDesktopWin32WindowClass") != 0) return TRUE;
        DWORD pid = 0;
        GetWindowThreadProcessId(w, &pid);
        if (_wcsicmp(Programa(pid).c_str(), L"AppleMusic.exe") != 0) return TRUE;
        // Tiene otra ventana suya, siempre oculta: la buena es la que se ve.
        *reinterpret_cast<HWND*>(sale) = w;
        return !IsWindowVisible(w);
      },
      reinterpret_cast<LPARAM>(&h));
  return h;
}

// Un juego o un video a pantalla completa: abrir un disco le quitaria el frente un instante y podria minimizarlo.
bool PantallaCompleta() {
  const HWND f = GetForegroundWindow();
  if (!f || f == GetShellWindow() || !IsWindowVisible(f)) return false;
  DWORD pid = 0;
  GetWindowThreadProcessId(f, &pid);
  const std::wstring p = Programa(pid);
  for (const wchar_t* nuestro : {L"explorer.exe", L"LunaMusica.exe", L"norbanner.exe", L"moon.exe", L"AppleMusic.exe"}) {
    if (_wcsicmp(p.c_str(), nuestro) == 0) return false;
  }
  RECT r{};
  MONITORINFO m{sizeof(m)};
  GetWindowRect(f, &r);
  GetMonitorInfoW(MonitorFromWindow(f, MONITOR_DEFAULTTONEAREST), &m);
  const RECT& t = m.rcMonitor;
  return r.left <= t.left && r.top <= t.top && r.right >= t.right && r.bottom >= t.bottom &&
         !(GetWindowLongPtrW(f, GWL_STYLE) & WS_CAPTION);
}

bool lanzada = false;  // la abrio Luna: Luna la cierra
RECT su_lugar{};

int Lejos() { return GetSystemMetrics(SM_XVIRTUALSCREEN) - 4000; }

bool Guardada(HWND h) {
  RECT r{};
  GetWindowRect(h, &r);
  return !IsIconic(h) && IsWindowVisible(h) && r.right < GetSystemMetrics(SM_XVIRTUALSCREEN);
}

// Fuera de la pantalla y sin boton en la barra: escondida del todo deja de obedecer.
void Guarda(HWND h) {
  if (!h || Guardada(h)) return;
  if (IsIconic(h)) ShowWindow(h, SW_SHOWNOACTIVATE);
  if (IsZoomed(h)) ShowWindow(h, SW_SHOWNOACTIVATE);
  RECT r{};
  GetWindowRect(h, &r);
  if (r.left > Lejos() / 2) su_lugar = r;
  const LONG_PTR ex = GetWindowLongPtrW(h, GWL_EXSTYLE);
  SetWindowLongPtrW(h, GWL_EXSTYLE, (ex | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW);
  SetWindowPos(h, HWND_BOTTOM, Lejos(), 100, 1200, 900, SWP_NOACTIVATE | SWP_FRAMECHANGED);
  ShowWindow(h, SW_SHOWNOACTIVATE);
}

// Al abrirse toma el frente: se le regresa a lo que la persona estaba usando.
void CedeElFrente(HWND h, HWND antes) {
  if (!h || GetForegroundWindow() != h) return;
  // Windows solo se lo permite a quien mando la ultima entrada: un aviso de raton vacio, que no mueve ni pulsa nada, basta.
  // (Con AttachThreadInput la app se traba: no usarlo.)
  INPUT nada{};
  nada.type = INPUT_MOUSE;
  SendInput(1, &nada, sizeof(nada));
  if (antes && antes != h && IsWindowVisible(antes)) SetForegroundWindow(antes);
  if (GetForegroundWindow() == h) SetForegroundWindow(GetShellWindow());
}

void Devuelve(HWND h) {
  if (!h || !Guardada(h)) return;
  if (su_lugar.right <= su_lugar.left) su_lugar = {120, 90, 1420, 890};
  const LONG_PTR ex = GetWindowLongPtrW(h, GWL_EXSTYLE);
  SetWindowLongPtrW(h, GWL_EXSTYLE, ex & ~WS_EX_TOOLWINDOW);
  SetWindowPos(h, nullptr, su_lugar.left, su_lugar.top, su_lugar.right - su_lugar.left,
               su_lugar.bottom - su_lugar.top, SWP_NOACTIVATE | SWP_NOZORDER | SWP_FRAMECHANGED);
}

// ------------------------------------------------------------- lo que hay en la ventana

com_ptr<IUIAutomation> ui;

using Cosa = com_ptr<IUIAutomationElement>;

com_ptr<IUIAutomationCondition> Con(PROPERTYID que, const wchar_t* vale) {
  com_ptr<IUIAutomationCondition> c;
  ui->CreatePropertyCondition(que, _variant_t(vale), c.put());
  return c;
}

com_ptr<IUIAutomationCondition> DeTipo(long tipo) {
  com_ptr<IUIAutomationCondition> c;
  ui->CreatePropertyCondition(UIA_ControlTypePropertyId, _variant_t(tipo), c.put());
  return c;
}

Cosa Raiz(HWND h) {
  Cosa e;
  if (h) ui->ElementFromHandle(h, e.put());
  return e;
}

Cosa Busca(HWND h, const wchar_t* id) {
  Cosa r = Raiz(h), e;
  if (r) r->FindFirst(TreeScope_Descendants, Con(UIA_AutomationIdPropertyId, id).get(), e.put());
  return e;
}

std::wstring Nombre(const Cosa& e) {
  BSTR b = nullptr;
  if (!e || FAILED(e->get_CurrentName(&b)) || !b) return L"";
  std::wstring s(b, SysStringLen(b));
  SysFreeString(b);
  return s;
}

bool Aprieta(const Cosa& e) {
  com_ptr<IUIAutomationInvokePattern> p;
  return e && SUCCEEDED(e->GetCurrentPatternAs(UIA_InvokePatternId, IID_PPV_ARGS(p.put()))) &&
         p && SUCCEEDED(p->Invoke());
}

std::wstring Clase(const Cosa& e) {
  BSTR b = nullptr;
  if (!e || FAILED(e->get_CurrentClassName(&b)) || !b) return L"";
  std::wstring s(b, SysStringLen(b));
  SysFreeString(b);
  return s;
}

std::vector<Cosa> Todas(const Cosa& r, const com_ptr<IUIAutomationCondition>& c) {
  std::vector<Cosa> sale;
  com_ptr<IUIAutomationElementArray> a;
  int n = 0;
  if (!r || FAILED(r->FindAll(TreeScope_Descendants, c.get(), a.put())) || !a) return sale;
  a->get_Length(&n);
  for (int i = 0; i < n; i++) {
    Cosa e;
    if (SUCCEEDED(a->GetElement(i, e.put())) && e) sale.push_back(e);
  }
  return sale;
}

std::vector<Cosa> Menu(HWND h) { return Todas(Raiz(h), DeTipo(UIA_MenuItemControlTypeId)); }

bool HayMenu(HWND h) {
  const auto m = Menu(h);
  return std::any_of(m.begin(), m.end(), [](const Cosa& e) { return Clase(e).find(L"MenuFlyout") != std::wstring::npos; });
}

// Escape solo le llega al menu en la ventanita que lo dibuja, no en la de la app.
void CierraMenus(HWND h) {
  for (int i = 0; i < 6 && HayMenu(h); i++) {
    DWORD pid = 0;
    GetWindowThreadProcessId(h, &pid);
    EnumWindows(
        [](HWND w, LPARAM suyo) -> BOOL {
          wchar_t clase[64] = {};
          DWORD p = 0;
          GetWindowThreadProcessId(w, &p);
          GetClassNameW(w, clase, 64);
          if (p != static_cast<DWORD>(suyo) || !IsWindowVisible(w) ||
              wcsncmp(clase, L"Microsoft.UI.Content.Popup", 26) != 0)
            return TRUE;
          EnumChildWindows(
              w,
              [](HWND k, LPARAM) -> BOOL {
                PostMessageW(k, WM_KEYDOWN, VK_ESCAPE, 0x00010001);
                PostMessageW(k, WM_KEYUP, VK_ESCAPE, static_cast<LPARAM>(0xC0010001));
                return TRUE;
              },
              0);
          return TRUE;
        },
        static_cast<LPARAM>(pid));
    Sleep(250);
  }
}

// Un aviso de la app («ya esta en la playlist»): se le dice que no; escondido la dejaria trabada.
bool QuitaAviso(HWND h) {
  for (const wchar_t* id : {L"CloseButton", L"SecondaryButton"}) {
    if (Aprieta(Busca(h, id))) return true;
  }
  return false;
}

std::wstring SinOrillas(const std::wstring& s) {
  const size_t a = s.find_first_not_of(L" \u00a0"), b = s.find_last_not_of(L" \u00a0");
  return a == std::wstring::npos ? L"" : s.substr(a, b - a + 1);
}

// Solo letras y numeros, en minusculas y sin acentos ni lo de entre parentesis.
std::wstring Llano(const std::wstring& t, bool sin_parentesis) {
  std::wstring s;
  int dentro = 0;
  for (wchar_t c : t) {
    if (sin_parentesis && (c == L'(' || c == L'[')) dentro++;
    if (!dentro) s += c;
    if (sin_parentesis && (c == L')' || c == L']') && dentro) dentro--;
  }
  std::wstring d(s.size() * 4 + 4, L'\0');
  const int n = FoldStringW(MAP_COMPOSITE, s.c_str(), static_cast<int>(s.size()), d.data(),
                            static_cast<int>(d.size()));
  d.resize(std::max(n, 0));
  std::wstring sale;
  for (wchar_t c : d) {
    WORD tipo = 0;
    GetStringTypeW(CT_CTYPE1, &c, 1, &tipo);
    if (tipo & (C1_ALPHA | C1_DIGIT)) sale += static_cast<wchar_t>(towlower(c));
  }
  return sale;
}

// «4:28» o «1:02:03» en segundos; -1 si no es un tiempo.
int Tiempo(const std::wstring& s) {
  int total = 0, parte = 0, puntos = 0;
  if (s.empty() || !iswdigit(s.back())) return -1;
  for (wchar_t c : s) {
    if (iswdigit(c)) {
      parte = parte * 10 + (c - L'0');
    } else if (c == L':') {
      total = (total + parte) * 60;
      parte = 0;
      puntos++;
    } else {
      return -1;
    }
  }
  return puntos ? total + parte : -1;
}

struct Fila {
  Cosa mas;
  std::wstring titulo;
  int puntos = 0;
};

// La fila del album que es esa cancion.
Fila BuscaFila(HWND h, const std::wstring& titulo, int dura) {
  Fila mejor;
  const Cosa r = Raiz(h);
  if (!r) return mejor;
  com_ptr<IUIAutomationCacheRequest> pide;
  ui->CreateCacheRequest(pide.put());
  pide->AddProperty(UIA_NamePropertyId);
  pide->AddProperty(UIA_ControlTypePropertyId);
  pide->put_TreeScope(TreeScope_Subtree);
  com_ptr<IUIAutomationCondition> c;
  ui->CreateAndCondition(DeTipo(UIA_ListItemControlTypeId).get(),
                         Con(UIA_ClassNamePropertyId, L"ListViewItem").get(), c.put());
  com_ptr<IUIAutomationElementArray> filas;
  if (FAILED(r->FindAllBuildCache(TreeScope_Descendants, c.get(), pide.get(), filas.put())) || !filas)
    return mejor;
  int n = 0;
  filas->get_Length(&n);
  const std::wstring entero = Llano(titulo, false), corto = Llano(titulo, true);
  for (int i = 0; i < n; i++) {
    Cosa f;
    com_ptr<IUIAutomationElementArray> dentro;
    if (FAILED(filas->GetElement(i, f.put())) || !f || FAILED(f->GetCachedChildren(dentro.put())) ||
        !dentro)
      continue;
    Fila esta;
    int m = 0, largo = -1, por_nombre = 0;
    dentro->get_Length(&m);
    for (int j = 0; j < m; j++) {
      Cosa x;
      CONTROLTYPEID tipo = 0;
      if (FAILED(dentro->GetElement(j, x.put())) || !x) continue;
      x->get_CachedControlType(&tipo);
      if (tipo == UIA_ButtonControlTypeId) esta.mas = x;
      if (tipo != UIA_TextControlTypeId) continue;
      BSTR b = nullptr;
      x->get_CachedName(&b);
      const std::wstring texto = b ? std::wstring(b, SysStringLen(b)) : L"";
      SysFreeString(b);
      if (const int t = Tiempo(texto); t >= 0) {
        largo = t;
        continue;
      }
      const std::wstring l = Llano(texto, false);
      const int p = l.empty()                                       ? 0
                    : l == entero                                   ? 6
                    : !corto.empty() && Llano(texto, true) == corto ? 4
                                                                    : 0;
      if (p > por_nombre || esta.titulo.empty()) {
        if (p > por_nombre || (!std::all_of(texto.begin(), texto.end(), iswdigit))) esta.titulo = texto;
        por_nombre = std::max(por_nombre, p);
      }
    }
    const bool mide = dura > 0 && largo > 0 && std::abs(largo - dura) <= 2;
    esta.puntos = por_nombre + (mide ? 3 : 0);
    // Con otro largo es otra version; sin el nombre, solo vale el largo exacto (titulos con ****).
    if (!esta.mas || esta.puntos < 4) {
      if (!(esta.mas && mide && esta.titulo.find(L"**") != std::wstring::npos)) continue;
      esta.puntos = 3;
    }
    if (esta.puntos > mejor.puntos) mejor = esta;
  }
  return mejor;
}

// ------------------------------------------------------------- lo que suena

GlobalSystemMediaTransportControlsSessionManager sesiones{nullptr};

struct Suena {
  bool hay = false, toca = false, cambia = false;
  std::wstring titulo;
  double va = 0, dura = 0;
};

GlobalSystemMediaTransportControlsSession Sesion() {
  try {
    if (!sesiones) sesiones = GlobalSystemMediaTransportControlsSessionManager::RequestAsync().get();
    for (const auto& s : sesiones.GetSessions()) {
      if (std::wstring_view(s.SourceAppUserModelId()).starts_with(L"AppleInc.AppleMusicWin")) return s;
    }
  } catch (const winrt::hresult_error&) {
    sesiones = nullptr;
  }
  return nullptr;
}

Suena QueSuena() {
  Suena r;
  try {
    const auto s = Sesion();
    if (!s) return r;
    using E = GlobalSystemMediaTransportControlsSessionPlaybackStatus;
    const auto estado = s.GetPlaybackInfo().PlaybackStatus();
    r.toca = estado == E::Playing;
    r.cambia = estado == E::Changing || estado == E::Opened;
    r.titulo = s.TryGetMediaPropertiesAsync().get().Title();
    const auto t = s.GetTimelineProperties();
    r.va = std::chrono::duration<double>(t.Position()).count();
    r.dura = std::chrono::duration<double>(t.EndTime()).count();
    r.hay = !r.titulo.empty();
  } catch (const winrt::hresult_error&) {
  }
  return r;
}

void Toca(bool si) {
  try {
    if (const auto s = Sesion()) (si ? s.TryPlayAsync() : s.TryPauseAsync()).get();
  } catch (const winrt::hresult_error&) {
  }
}

bool Ve(HWND h, double segundo) {
  com_ptr<IUIAutomationRangeValuePattern> p;
  const Cosa e = Busca(h, L"LCDScrubber");
  return e && SUCCEEDED(e->GetCurrentPatternAs(UIA_RangeValuePatternId, IID_PPV_ARGS(p.put()))) && p &&
         SUCCEEDED(p->SetValue(segundo));
}

// El volumen de la app en el mezclador de Windows. Sona aporta un factor; lo que la persona puso se respeta.
struct Bocina {
  std::vector<com_ptr<ISimpleAudioVolume>> volumen;
  std::vector<com_ptr<IAudioMeterInformation>> nivel;
  double factor = 1, base = 1;

  void Halla() {
    volumen.clear();
    nivel.clear();
    com_ptr<IMMDeviceEnumerator> todos;
    com_ptr<IMMDevice> sale;
    com_ptr<IAudioSessionManager2> m;
    com_ptr<IAudioSessionEnumerator> lista;
    if (FAILED(CoCreateInstance(__uuidof(MMDeviceEnumerator), nullptr, CLSCTX_ALL,
                                IID_PPV_ARGS(todos.put()))) ||
        FAILED(todos->GetDefaultAudioEndpoint(eRender, eConsole, sale.put())) ||
        FAILED(sale->Activate(__uuidof(IAudioSessionManager2), CLSCTX_ALL, nullptr, m.put_void())) ||
        FAILED(m->GetSessionEnumerator(lista.put())))
      return;
    int n = 0;
    lista->GetCount(&n);
    for (int i = 0; i < n; i++) {
      com_ptr<IAudioSessionControl> c;
      if (FAILED(lista->GetSession(i, c.put()))) continue;
      const auto c2 = c.try_as<IAudioSessionControl2>();
      DWORD pid = 0;
      if (!c2 || FAILED(c2->GetProcessId(&pid))) continue;
      const std::wstring p = Programa(pid);
      if (_wcsicmp(p.c_str(), L"AMPLibraryAgent.exe") != 0 && _wcsicmp(p.c_str(), L"AppleMusic.exe") != 0)
        continue;
      if (auto v = c.try_as<ISimpleAudioVolume>()) volumen.push_back(v);
      if (auto v = c.try_as<IAudioMeterInformation>()) nivel.push_back(v);
    }
  }

  void Pon(double f) {
    f = std::clamp(f, 0.0, 1.0);
    if (volumen.empty()) Halla();
    float ahora = 1;
    if (!volumen.empty() && factor > 0.02 && SUCCEEDED(volumen[0]->GetMasterVolume(&ahora)))
      base = std::clamp(ahora / factor, 0.0, 1.0);
    factor = f;
    for (const auto& v : volumen) v->SetMasterVolume(static_cast<float>(base * f), nullptr);
  }

  double Pico() {
    float mayor = 0;
    for (const auto& n : nivel) {
      float p = 0;
      if (SUCCEEDED(n->GetPeakValue(&p))) mayor = std::max(mayor, p);
    }
    return mayor;
  }
};

// ------------------------------------------------------------- todo junto

struct Control {
  Bocina bocina;
  HWND frente = nullptr;           // lo que la persona usaba antes de pedirle algo a la app
  Reloj::time_point nuestra;       // la ultima vez que la movimos nosotros
  bool a_la_vista = false;         // la persona la esta usando
  bool soltada = true;             // no la estamos usando
  Reloj::time_point nacio;         // cuando se abrio: la primera cancion le cuesta mas
  std::wstring puesto;       // el album que esta abierto en la app
  std::wstring antes;        // lo que decia la pagina antes de abrirlo
  Reloj::time_point abierto;
  std::string n;             // la cancion de ahora; vacio: nada que seguir
  std::wstring titulo;
  bool toca = false;
  double dura = 0;

  // La app enseña los segundos con un atraso fijo; el sonido no. Por eso la cuenta se lleva aqui desde que suena, y la de
  // la app solo corrige los saltos (medido el 2026-12-23).
  static constexpr double kAtraso = 1.1;
  double visto = 0;   // por donde iba en `cuando`
  double suyo = 0;    // el ultimo segundo que dijo la app
  double pedido = -1; // un salto que la app todavia no toma
  bool sacudida = false;
  Reloj::time_point cuando, salto, insiste;

  double Va() const {
    const double v = visto + (toca ? std::max(Desde(cuando), 0.0) : 0.0);
    return dura > 0 ? std::min(v, dura + 1) : v;
  }

  void Fija(double segundo) {
    visto = segundo;
    cuando = Reloj::now();
  }

  // Recien empezada, la app no hace caso de los saltos: se le repite hasta que lo toma.
  void Salta(double segundo) {
    pedido = segundo;
    sacudida = false;
    salto = Reloj::now();
    insiste = salto + std::chrono::milliseconds(500);
    Ve(Ventana(), segundo);
    Fija(segundo);
  }

  // Que no se asome ni se quede con el teclado; si la persona la tiene abierta a la vista, no se toca.
  void Quieta(HWND h) {
    if (a_la_vista) return;
    Guarda(h);
    CedeElFrente(h, frente);
  }

  // Unos segundos despues de abrirse, o de un enlace, vuelve sola a su lugar de antes.
  bool Acomodandose() const { return !soltada && Desde(nuestra) < 10; }

  // La app lista para obedecer, o nullptr.
  HWND Abre() {
    HWND h = Ventana();
    const auto t = Reloj::now();
    if (const HWND f = GetForegroundWindow(); f != h) frente = f;
    // La persona la esta viendo: no se le quita de enfrente.
    a_la_vista = h && Desde(nuestra) > 12 && GetForegroundWindow() == h && !Guardada(h);
    if (a_la_vista) return h;
    nuestra = t;
    soltada = false;
    if (!h || !IsWindowVisible(h)) {
      if (!h) {
        lanzada = true;
        nacio = t;
      }
      Abrir(kApp);
      while (!((h = Ventana()) != nullptr && IsWindowVisible(h)) && Desde(t) < 20 && !HayOtra()) Sleep(8);
      if (!h) return nullptr;
      puesto.clear();
      Guarda(h);
      while (!Busca(h, L"TransportControl_PlayPauseStop") && Desde(t) < 25 && !HayOtra()) {
        Sleep(60);
        Quieta(h);
      }
      nuestra = Reloj::now();
    }
    Quieta(h);
    return h;
  }

  std::wstring Pagina(HWND h) { return Nombre(Busca(h, L"AlbumDetailHeaderLockupContent")); }

  void Navega(HWND h, const std::wstring& pais, const std::wstring& album, const std::wstring& cancion) {
    antes = Pagina(h);
    puesto = album;
    abierto = nuestra = Reloj::now();
    std::wstring u = L"music://music.apple.com/" + pais + L"/album/x/" + album;
    if (!cancion.empty()) u += L"?i=" + cancion;
    if (!Abrir(u)) puesto.clear();
  }

  static bool Numero(const std::wstring& s) {
    return !s.empty() && s.size() < 20 && std::all_of(s.begin(), s.end(), iswdigit);
  }

  // Esperar sin dejar de seguir la cancion que suena.
  Reloj::time_point mirada;
  void Espera(DWORD ms) {
    Sleep(ms);
    if (n.empty() || Desde(mirada) < 0.12) return;
    mirada = Reloj::now();
    Mira();
  }

  // Abre el disco y halla la fila de la cancion; vacia si no esta (o si ya se pidio otra).
  Fila Halla(HWND h, const std::wstring& pais, const std::wstring& album, const std::wstring& cancion,
             const std::wstring& quiere, int segundos) {
    Fila f;
    for (int intento = 0; intento < 2 && !f.mas; intento++) {
      if (puesto != album || intento) Navega(h, pais, album, cancion);
      const auto t = Reloj::now();
      while (Desde(t) < (intento ? 4 : 5)) {
        if (HayOtra()) return {};
        Quieta(h);
        const std::wstring p = Pagina(h);
        // Mientras siga la pagina de antes, sus filas no cuentan (o es el mismo disco, y ya paso un rato).
        if (!p.empty() && (p != antes || Desde(abierto) > 2.5)) {
          f = BuscaFila(h, quiere, segundos);
          if (f.mas) break;
          if (Desde(abierto) > 4 && intento) break;
        }
        Espera(50);
      }
    }
    return f;
  }

  // La opcion «Favoritos» del menu: es la primera con palomita, en cualquier idioma. -1 si no salio.
  int Palomita(HWND h, const Cosa& mas, Cosa& sale) {
    if (!Aprieta(mas)) return -1;
    for (const auto t = Reloj::now(); Desde(t) < 2; Espera(25)) {
      for (const auto& m : Menu(h)) {
        if (Clase(m) != L"ToggleMenuFlyoutItem") continue;
        com_ptr<IUIAutomationTogglePattern> p;
        ToggleState e = ToggleState_Off;
        if (FAILED(m->GetCurrentPatternAs(UIA_TogglePatternId, IID_PPV_ARGS(p.put()))) || !p ||
            FAILED(p->get_CurrentToggleState(&e)))
          return -1;
        sale = m;
        return e == ToggleState_On;
      }
    }
    return -1;
  }

  // Favoritos y playlists de la persona, solo cuando ella lo pide. "otra": una cancion va primero y se repite despues.
  std::string Anota(const std::vector<std::wstring>& o) {
    const std::wstring &pais = o[2], &album = o[3], &cancion = o[4], &valor = o[8];
    if (!Numero(album) || pais.size() != 2 || (!cancion.empty() && !Numero(cancion))) return "datos";
    if (PantallaCompleta()) return "pantalla completa";
    const HWND h = Abre();
    if (HayOtra()) return "otra";
    if (!h) return "no abre";
    CierraMenus(h);
    const Fila f = Halla(h, pais, album, cancion, o[6], _wtoi(o[5].c_str()));
    if (HayOtra()) return "otra";
    if (!f.mas) return "no esta en el album";
    if (o[7] == L"favorita") {
      const int quiere = valor == L"1";
      Cosa palomita;
      int esta = Palomita(h, f.mas, palomita);
      if (esta >= 0 && esta != quiere) {
        com_ptr<IUIAutomationTogglePattern> p;
        palomita->GetCurrentPatternAs(UIA_TogglePatternId, IID_PPV_ARGS(p.put()));
        if (!p || FAILED(p->Toggle())) esta = -1;
        // Se vuelve a mirar: solo se dice hecho si de verdad quedo.
        for (int i = 0; esta >= 0 && esta != quiere && i < 4; i++) {
          Espera(400);
          CierraMenus(h);
          esta = Palomita(h, f.mas, palomita);
        }
      }
      CierraMenus(h);
      Quieta(h);
      return esta == quiere ? "" : esta < 0 ? "sin menu" : "no lo guardo";
    }
    if (!Aprieta(f.mas)) return "sin menu";
    std::vector<Cosa> primero;
    com_ptr<IUIAutomationExpandCollapsePattern> abre;
    for (const auto t = Reloj::now(); !abre && Desde(t) < 2; Espera(25)) {
      // El primer submenu es «Agregar a playlist»; el otro es «Compartir».
      primero = Menu(h);
      for (const auto& m : primero) {
        if (Clase(m) != L"MenuFlyoutSubItem") continue;
        m->GetCurrentPatternAs(UIA_ExpandCollapsePatternId, IID_PPV_ARGS(abre.put()));
        break;
      }
    }
    if (!abre || FAILED(abre->Expand())) {
      CierraMenus(h);
      return "sin menu";
    }
    Cosa lista;
    const std::wstring busca = SinOrillas(valor);
    for (const auto t = Reloj::now(); !lista && Desde(t) < 1.5; Espera(40)) {
      for (const auto& m : Menu(h)) {
        if (SinOrillas(Nombre(m)) != busca) continue;
        const bool de_antes = std::any_of(primero.begin(), primero.end(), [&](const Cosa& x) {
          BOOL igual = FALSE;
          return SUCCEEDED(ui->CompareElements(x.get(), m.get(), &igual)) && igual;
        });
        if (de_antes) continue;
        lista = m;
        break;
      }
    }
    const bool pedida = lista && Aprieta(lista);
    bool aviso = false;
    if (pedida) {
      for (const auto t = Reloj::now(); !aviso && Desde(t) < 1.2; Espera(120)) aviso = QuitaAviso(h);
    }
    CierraMenus(h);
    Quieta(h);
    return !lista ? "no esta esa playlist" : !pedida ? "sin menu" : aviso ? "ya esta" : "";
  }

  // Devuelve el motivo si no se pudo; "otra" si ya se pidio algo distinto.
  std::string Pon(const std::vector<std::wstring>& o) {
    const std::wstring &pais = o[2], &album = o[3], &cancion = o[4], &quiere = o[8];
    const int segundos = _wtoi(o[5].c_str());
    const double desde = _wtof(o[6].c_str());
    const bool tocar = o[7] == L"1";
    if (!Numero(album) || pais.size() != 2 || (!cancion.empty() && !Numero(cancion))) return "datos";
    if (PantallaCompleta()) return "pantalla completa";
    HWND h = Abre();
    if (HayOtra()) return "otra";
    if (!h) return "no abre";
    const Fila f = Halla(h, pais, album, cancion, quiere, segundos);
    if (HayOtra()) return "otra";
    if (!f.mas) return "no esta en el album";
    const Suena previa = QueSuena();
    Cosa pide;
    if (!Aprieta(f.mas)) return "sin menu";
    const std::wstring nombre = Llano(f.titulo, false);
    for (const auto t = Reloj::now(); !pide && Desde(t) < 2; Sleep(25)) {
      // «Reproducir “…”» es la unica opcion que trae el nombre, en cualquier idioma.
      for (const auto& m : Menu(h)) {
        const std::wstring d = Nombre(m);
        if (d.find_first_of(L"“”„«»\"「") != std::wstring::npos &&
            Llano(d, false).find(nombre) != std::wstring::npos) {
          pide = m;
          break;
        }
      }
    }
    if (!pide) {
      CierraMenus(h);
      return "no deja tocarla";
    }
    if (!Aprieta(pide)) return "sin menu";
    Suena s;
    for (const auto t = Reloj::now();; Sleep(40)) {
      if (Desde(t) > (Desde(nacio) < 30 ? 20 : 9)) return "no suena";
      Quieta(h);
      s = QueSuena();
      if (s.toca && s.va < 5 && Llano(s.titulo, false) == nombre &&
          (previa.titulo != s.titulo || !previa.toca || s.va < previa.va || Desde(t) > 1.5))
        break;
      if (HayOtra()) return "otra";
    }
    titulo = s.titulo;
    dura = s.dura;
    suyo = s.va;
    pedido = -1;
    toca = tocar;
    bocina.Halla();
    if (tocar) {
      // Recien abierta dice que suena varios segundos antes de sonar: manda el sonido, no lo que diga.
      auto halla = Reloj::now();
      for (const auto t = halla; bocina.Pico() < 0.0005; Sleep(10)) {
        if (Desde(t) > (dura > 0 && bocina.volumen.size() ? 1.5 : 20)) break;
        if (HayOtra()) return "otra";
        if (Desde(halla) < 0.3) continue;
        halla = Reloj::now();
        bocina.Halla();
        Quieta(h);
        dura = QueSuena().dura;
      }
    } else {
      Toca(false);
    }
    if (dura <= 0) dura = segundos;
    Fija(0);
    if (desde > 1) Salta(desde);
    return "";
  }

  void Termina(const char* como) {
    Di(std::string(como) + "\t" + n);
    n.clear();
  }

  void Mira() {
    const Suena s = QueSuena();
    const bool acababa = dura > 0 && Va() >= dura - 2.5;
    if (!s.hay) {
      if (s.cambia) return;
      if (!Ventana()) return Termina("fallo");
      return Termina("fin");
    }
    if (s.titulo != titulo || (acababa && s.toca && s.va < 2 && suyo > 3 && pedido < 0)) {
      // La app siguio con otra por su cuenta (o la repitio): la que sigue la dice Sona.
      if (s.toca) Toca(false);
      return Termina("fin");
    }
    if (s.dura > 0) dura = s.dura;
    if (pedido >= 0) {
      if (std::abs(s.va - pedido) < 4 || Desde(salto) > 8) {
        if (std::abs(s.va - pedido) < 4) Fija(pedido);
        pedido = -1;
      } else if (Reloj::now() > insiste) {
        insiste = Reloj::now() + std::chrono::milliseconds(500);
        if (!Ve(Ventana(), pedido) && !sacudida && toca && Desde(salto) > 1) {
          // Recien abierta a veces no enseña la barra hasta que se pausa y se sigue.
          sacudida = true;
          Toca(false);
          Toca(true);
        }
      }
    } else if (std::abs(s.va - suyo) > 0.01 && std::abs(s.va + kAtraso - Va()) > 2.2) {
      Fija(s.va + kAtraso);  // adelantada desde la app, o se quedo sin red un rato
    }
    suyo = s.va;
    if (!s.cambia && s.toca != toca && !(sacudida && pedido >= 0)) {
      if (!s.toca && acababa) return Termina("fin");
      Fija(Va());
      toca = s.toca;
      Di((toca ? "sonando\t" : "pausa\t") + n);
    }
    char b[96];
    snprintf(b, sizeof(b), "%.2f\t%.0f\t%.3f", Va(), dura, toca ? bocina.Pico() : 0.0);
    Di("va\t" + n + "\t" + b);
    // La persona abrio la app a proposito: se le deja en su lugar.
    if (const HWND h = Ventana();
        !Acomodandose() && h && h == GetForegroundWindow() && Guardada(h)) {
      Devuelve(h);
    }
  }

  void Suelta() {
    n.clear();
    soltada = true;
    const HWND h = Ventana();
    if (!h) return;
    if (QueSuena().toca) Toca(false);
    bocina.Pon(1);
    if (lanzada && Guardada(h)) {
      PostMessageW(h, WM_CLOSE, 0, 0);
    } else {
      Devuelve(h);
    }
    lanzada = false;
    puesto.clear();
  }

  bool Haz(const std::vector<std::wstring>& o) {
    const std::wstring& que = o[0];
    if (que == L"adios") return false;
    if ((que == L"abre" || que == L"prepara") && PantallaCompleta()) return true;
    if (que == L"suelta") {
      Suelta();
    } else if (que == L"pon" && o.size() == 9) {
      const std::string esta = winrt::to_string(o[1]);
      n.clear();
      const std::string mal = Pon(o);
      if (mal.empty()) {
        n = esta;
        Di((toca ? "sonando\t" : "pausa\t") + n);
      } else {
        if (mal != "otra" && QueSuena().toca) Toca(false);
        Di("fallo\t" + esta + "\t" + mal);
      }
    } else if (que == L"guarda" && o.size() == 9) {
      const std::string mal = Anota(o);
      if (mal == "otra") {
        Mete(o);  // primero la cancion que se pidio
      } else {
        Di("hecho\t" + winrt::to_string(o[1]) + "\t" + mal);
      }
    } else if (que == L"abre") {
      Abre();
    } else if (que == L"prepara" && o.size() == 4) {
      const HWND h = Abre();
      if (h && puesto != o[2] && Numero(o[2]) && o[1].size() == 2 && (o[3].empty() || Numero(o[3])))
        Navega(h, o[1], o[2], o[3]);
    } else if (que == L"sigue" || que == L"pausa") {
      Toca(que == L"sigue");
    } else if (que == L"ve" && o.size() == 2) {
      Salta(_wtof(o[1].c_str()));
    } else if (que == L"vol" && o.size() == 2) {
      bocina.Pon(_wtof(o[1].c_str()));
    }
    return true;
  }
};

}  // namespace

int WINAPI wWinMain(HINSTANCE, HINSTANCE, PWSTR, int) {
  winrt::init_apartment(winrt::apartment_type::multi_threaded);
  if (FAILED(CoCreateInstance(__uuidof(CUIAutomation8), nullptr, CLSCTX_INPROC_SERVER,
                              IID_PPV_ARGS(ui.put()))))
    return 1;
  // Si la app se traba, no quedarse esperandola.
  if (const auto u2 = ui.try_as<IUIAutomation2>()) {
    u2->put_ConnectionTimeout(2000);
    u2->put_TransactionTimeout(4000);
  }
  std::thread(Lee).detach();
  Control c;
  while (true) {
    const bool acaba = c.dura > 0 && c.Va() > c.dura - 2.5;
    const DWORD espera = c.Acomodandose() ? 60 : c.n.empty() ? INFINITE : !c.toca ? 400 : acaba ? 30 : 120;
    WaitForSingleObject(hay_orden, espera);
    while (true) {
      std::vector<std::wstring> o;
      {
        std::lock_guard<std::mutex> g(candado);
        if (ordenes.empty()) break;
        o = std::move(ordenes.front());
        ordenes.pop_front();
      }
      if (!c.Haz(o)) {
        TerminateProcess(GetCurrentProcess(), 0);  // el lector sigue parado en la entrada
      }
    }
    if (c.Acomodandose()) c.Quieta(Ventana());
    if (!c.n.empty()) c.Mira();
  }
}
