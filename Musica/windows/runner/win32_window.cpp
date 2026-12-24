#include "win32_window.h"

#include <commctrl.h>
#include <dwmapi.h>
#include <windowsx.h>
#include <algorithm>
#include <flutter_windows.h>

#include "resource.h"

namespace {

/// Window attribute that enables dark mode window decorations.
///
/// Redefined in case the developer's machine has a Windows SDK older than
/// version 10.0.22000.0.
/// See: https://docs.microsoft.com/windows/win32/api/dwmapi/ne-dwmapi-dwmwindowattribute
#ifndef DWMWA_USE_IMMERSIVE_DARK_MODE
#define DWMWA_USE_IMMERSIVE_DARK_MODE 20
#endif

constexpr const wchar_t kWindowClassName[] = L"LUNA_MUSICA_WINDOW";


// Keep WS_THICKFRAME for native sizing and snapping, but give Sona the
// whole window. The Flutter child covers the lower three resize edges.
int ResizeHit(HWND hwnd, LPARAM position) {
  if (!(GetWindowLongPtr(hwnd, GWL_STYLE) & WS_THICKFRAME) || IsZoomed(hwnd)) {
    return HTNOWHERE;
  }
  RECT bounds{};
  GetWindowRect(hwnd, &bounds);
  const POINT cursor{GET_X_LPARAM(position), GET_Y_LPARAM(position)};
  if (!PtInRect(&bounds, cursor)) return HTNOWHERE;

  const int edge = MulDiv(5, GetDpiForWindow(hwnd), 96);
  const LONG x = std::min(cursor.x - bounds.left, bounds.right - 1 - cursor.x);
  const LONG y = std::min(cursor.y - bounds.top, bounds.bottom - 1 - cursor.y);
  if (x >= edge && y >= edge) return HTNOWHERE;
  const bool left = cursor.x - bounds.left == x;
  const bool top = cursor.y - bounds.top == y;
  if (x < 2 * edge && y < 2 * edge) {
    if (top) return left ? HTTOPLEFT : HTTOPRIGHT;
    return left ? HTBOTTOMLEFT : HTBOTTOMRIGHT;
  }
  if (x < edge) return left ? HTLEFT : HTRIGHT;
  return top ? HTTOP : HTBOTTOM;
}

// Luna: en el escritorio solo toma el teclado cuando le dan clic. Flutter pide
// el foco por su cuenta al arrancar y se lo quitaria al programa en uso.
// Luna: el area de trabajo menos una franja arriba. Si la cubriera entera, Moon
// creeria que un programa tapa el escritorio y dejaria de dibujarlo.
RECT AreaDelEscritorio() {
  RECT r{};
  SystemParametersInfo(SPI_GETWORKAREA, 0, &r, 0);
  r.top += 12;
  return r;
}

constexpr UINT_PTR kEnciende = 0x4C55;
constexpr UINT_PTR kVigila = 0x4C56;
bool g_encima = false;
int g_sin_moon = 0;
HWND g_escritorio = nullptr;
bool g_con_clic = false;

LRESULT CALLBACK FrenaFoco(int code, WPARAM wparam, LPARAM lparam) {
  if (code == HCBT_ACTIVATE && g_escritorio &&
      reinterpret_cast<HWND>(wparam) == g_escritorio && !g_con_clic &&
      !reinterpret_cast<CBTACTIVATESTRUCT*>(lparam)->fMouse) {
    return 1;
  }
  return CallNextHookEx(nullptr, code, wparam, lparam);
}

LRESULT CALLBACK ContentProc(HWND child, UINT message, WPARAM wparam,
                             LPARAM lparam, UINT_PTR id, DWORD_PTR) {
  if (message == WM_NCHITTEST &&
      ResizeHit(GetParent(child), lparam) != HTNOWHERE) {
    return HTTRANSPARENT;
  }
  if (g_escritorio && (message == WM_LBUTTONDOWN || message == WM_RBUTTONDOWN)) {
    g_con_clic = true;
    if (GetFocus() != child) SetFocus(child);
  }
  if (message == WM_NCDESTROY) {
    RemoveWindowSubclass(child, ContentProc, id);
  }
  return DefSubclassProc(child, message, wparam, lparam);
}

struct Caption {
  explicit Caption(HWND hwnd) : dpi(GetDpiForWindow(hwnd)) {
    GetClientRect(hwnd, &bar);
    bar.bottom = (GetWindowLongPtr(hwnd, GWL_STYLE) & WS_THICKFRAME)
                     ? Px(36) : 0;
  }
  int Px(int value) const { return MulDiv(value, dpi, 96); }
  RECT Button(int index) const {
    return {bar.right - Px((index + 1) * 44), 0,
            bar.right - Px(index * 44), bar.bottom};
  }
  static constexpr int hits[] = {HTCLOSE, HTMAXBUTTON, HTMINBUTTON};
  int Hit(POINT pt) const {
    if (!PtInRect(&bar, pt)) return HTNOWHERE;
    for (int i = 0; i < 3; ++i) {
      RECT rect = Button(i);
      if (PtInRect(&rect, pt)) return hits[i];
    }
    return pt.x < Px(36) ? HTSYSMENU : HTCAPTION;
  }
  void Paint(HWND hwnd, HDC dc, int hot, int down) const {
    if (!bar.bottom) return;
    const auto fill = [&](RECT rect, COLORREF color) {
      HBRUSH solid = CreateSolidBrush(color);
      FillRect(dc, &rect, solid);
      DeleteObject(solid);
    };
    fill(bar, RGB(11,11,14));
    fill({0,bar.bottom-1,bar.right,bar.bottom}, RGB(32,32,37));
    SetBkMode(dc, TRANSPARENT);
    const bool active = GetForegroundWindow() == hwnd;
    const COLORREF ink = active ? RGB(234,234,239) : RGB(147,147,157);
    SetTextColor(dc, ink);
    if (bar.right > Px(210)) {
      DrawIconEx(dc, Px(12), Px(9), LoadIcon(GetModuleHandle(nullptr),
                 MAKEINTRESOURCE(IDI_APP_ICON)), Px(18), Px(18), 0, nullptr, DI_NORMAL);
      HFONT title = CreateFontW(-Px(13),0,0,0,FW_SEMIBOLD,0,0,0,
          DEFAULT_CHARSET,0,0,CLEARTYPE_QUALITY,0,L"Segoe UI");
      HGDIOBJ old = SelectObject(dc,title);
      RECT label{Px(38),0,bar.right-Px(132),bar.bottom};
      DrawTextW(dc,L"Sona",-1,&label,DT_SINGLELINE|DT_VCENTER);
      SelectObject(dc,old);
      DeleteObject(title);
    }
    HFONT icons = CreateFontW(-Px(11),0,0,0,FW_NORMAL,0,0,0,
        DEFAULT_CHARSET,0,0,ANTIALIASED_QUALITY,0,L"Segoe MDL2 Assets");
    HGDIOBJ previous = SelectObject(dc,icons);
    const wchar_t glyphs[] = {L'\uE8BB', IsZoomed(hwnd) ? L'\uE923' : L'\uE922', L'\uE921'};
    for (int i = 0; i < 3; ++i) {
      RECT rect = Button(i);
      if (hot == hits[i]) {
        const bool pressed = down == hot;
        fill(rect, i == 0 ? (pressed ? RGB(162, 26, 43) : RGB(207, 39, 57))
                          : (pressed ? RGB(61, 61, 68) : RGB(40, 40, 46)));
      }
      SetTextColor(dc,hot == hits[i] ? RGB(255,255,255) : ink);
      DrawTextW(dc,&glyphs[i],1,&rect,DT_CENTER|DT_SINGLELINE|DT_VCENTER);
    }
    SelectObject(dc,previous);
    DeleteObject(icons);
  }
  int dpi;
  RECT bar{};
};

// Luna: la ventana tras la que hay que ponerse para quedar justo encima del
// escritorio de Moon (o del de Windows si Moon no esta).
HWND EncimaDelEscritorio(HWND propia) {
  HWND suelo = FindWindowW(L"MoonShellSurface", L"Moon Desktop");
  if (!suelo) suelo = FindWindowW(L"Progman", nullptr);
  if (!suelo) return HWND_BOTTOM;
  // Las ventanas auxiliares propias (teclado, controles multimedia) van con ella:
  // tomarlas de referencia la subiria por encima de los programas.
  for (HWND w = GetWindow(suelo, GW_HWNDPREV); w; w = GetWindow(w, GW_HWNDPREV)) {
    if (w == propia) return propia;
    DWORD pid = 0;
    GetWindowThreadProcessId(w, &pid);
    if (pid != GetCurrentProcessId()) return w;
  }
  return HWND_TOP;
}

// The number of Win32Window objects that currently exist.
static int g_active_window_count = 0;

using EnableNonClientDpiScaling = BOOL __stdcall(HWND hwnd);

// Scale helper to convert logical scaler values to physical using passed in
// scale factor
int Scale(int source, double scale_factor) {
  return static_cast<int>(source * scale_factor);
}

// Dynamically loads the |EnableNonClientDpiScaling| from the User32 module.
// This API is only needed for PerMonitor V1 awareness mode.
void EnableFullDpiSupportIfAvailable(HWND hwnd) {
  HMODULE user32_module = LoadLibraryA("User32.dll");
  if (!user32_module) {
    return;
  }
  auto enable_non_client_dpi_scaling =
      reinterpret_cast<EnableNonClientDpiScaling*>(
          GetProcAddress(user32_module, "EnableNonClientDpiScaling"));
  if (enable_non_client_dpi_scaling != nullptr) {
    enable_non_client_dpi_scaling(hwnd);
  }
  FreeLibrary(user32_module);
}

}  // namespace

// Manages the Win32Window's window class registration.
class WindowClassRegistrar {
 public:
  ~WindowClassRegistrar() = default;

  // Returns the singleton registrar instance.
  static WindowClassRegistrar* GetInstance() {
    if (!instance_) {
      instance_ = new WindowClassRegistrar();
    }
    return instance_;
  }

  // Returns the name of the window class, registering the class if it hasn't
  // previously been registered.
  const wchar_t* GetWindowClass();

  // Unregisters the window class. Should only be called if there are no
  // instances of the window.
  void UnregisterWindowClass();

 private:
  WindowClassRegistrar() = default;

  static WindowClassRegistrar* instance_;

  bool class_registered_ = false;
};

WindowClassRegistrar* WindowClassRegistrar::instance_ = nullptr;

const wchar_t* WindowClassRegistrar::GetWindowClass() {
  if (!class_registered_) {
    WNDCLASS window_class{};
    window_class.hCursor = LoadCursor(nullptr, IDC_ARROW);
    window_class.lpszClassName = kWindowClassName;
    window_class.style = CS_HREDRAW | CS_VREDRAW | CS_DBLCLKS;
    window_class.cbClsExtra = 0;
    window_class.cbWndExtra = 0;
    window_class.hInstance = GetModuleHandle(nullptr);
    window_class.hIcon =
        LoadIcon(window_class.hInstance, MAKEINTRESOURCE(IDI_APP_ICON));
    window_class.hbrBackground = 0;
    window_class.lpszMenuName = nullptr;
    window_class.lpfnWndProc = Win32Window::WndProc;
    RegisterClass(&window_class);
    class_registered_ = true;
  }
  return kWindowClassName;
}

void WindowClassRegistrar::UnregisterWindowClass() {
  UnregisterClass(kWindowClassName, nullptr);
  class_registered_ = false;
}

Win32Window::Win32Window() {
  ++g_active_window_count;
}

Win32Window::~Win32Window() {
  --g_active_window_count;
  Destroy();
}

bool Win32Window::Create(const std::wstring& title,
                         const Point& origin,
                         const Size& size) {
  Destroy();

  const wchar_t* window_class =
      WindowClassRegistrar::GetInstance()->GetWindowClass();

  const POINT target_point = {static_cast<LONG>(origin.x),
                              static_cast<LONG>(origin.y)};
  HMONITOR monitor = MonitorFromPoint(target_point, MONITOR_DEFAULTTONEAREST);
  UINT dpi = FlutterDesktopGetDpiForMonitor(monitor);
  double scale_factor = dpi / 96.0;

  HWND window = CreateWindowEx(
      escritorio_ ? WS_EX_TOOLWINDOW : 0, window_class, title.c_str(),
      escritorio_ ? (WS_POPUP | WS_CLIPCHILDREN | WS_DISABLED)
                  : (WS_POPUP | WS_THICKFRAME | WS_SYSMENU | WS_MINIMIZEBOX |
                     WS_MAXIMIZEBOX | WS_CLIPCHILDREN),
      Scale(origin.x, scale_factor), Scale(origin.y, scale_factor),
      Scale(size.width, scale_factor), Scale(size.height, scale_factor),
      nullptr, nullptr, GetModuleHandle(nullptr), this);

  if (!window) {
    return false;
  }

  UpdateTheme(window);
  if (escritorio_) {
    const MARGINS todo{-1, -1, -1, -1};
    DwmExtendFrameIntoClientArea(window, &todo);
    g_escritorio = window;
    const RECT area = AreaDelEscritorio();
    SetWindowPos(window, nullptr, area.left, area.top, area.right - area.left,
                 area.bottom - area.top, SWP_NOZORDER | SWP_NOACTIVATE);
    SetWindowRgn(window, CreateRectRgn(0, 0, 0, 0), FALSE);
    SetWindowsHookEx(WH_CBT, FrenaFoco, nullptr, GetCurrentThreadId());
  }

  return OnCreate();
}

void Win32Window::PonEncima(bool si) {
  if (!escritorio_ || si == g_encima) return;
  if (!si) {
    // Primero deja de ser «siempre encima»; luego vuelve a su lugar.
    SetWindowPos(window_handle_, HWND_NOTOPMOST, 0, 0, 0, 0,
                 SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOSENDCHANGING);
  }
  g_encima = si;
  SetWindowPos(window_handle_, si ? HWND_TOPMOST : HWND_TOP, 0, 0, 0, 0,
               SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
}

void Win32Window::Enfoca() {
  if (!escritorio_) return;
  g_con_clic = true;
  SetForegroundWindow(window_handle_);
  if (child_content_) SetFocus(child_content_);
}

bool Win32Window::Show() {
  if (escritorio_) {
    // Apagada mientras Flutter pide el foco en sus primeros cuadros.
    SetTimer(window_handle_, kEnciende, 1500, nullptr);
    SetTimer(window_handle_, kVigila, 2000, nullptr);
    return SetWindowPos(window_handle_, HWND_BOTTOM, 0, 0, 0, 0,
                        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE |
                            SWP_SHOWWINDOW);
  }
  return ShowWindow(window_handle_, SW_SHOWNORMAL);
}

// static
LRESULT CALLBACK Win32Window::WndProc(HWND const window,
                                      UINT const message,
                                      WPARAM const wparam,
                                      LPARAM const lparam) noexcept {
  if (message == WM_NCCREATE) {
    auto window_struct = reinterpret_cast<CREATESTRUCT*>(lparam);
    SetWindowLongPtr(window, GWLP_USERDATA,
                     reinterpret_cast<LONG_PTR>(window_struct->lpCreateParams));

    auto that = static_cast<Win32Window*>(window_struct->lpCreateParams);
    EnableFullDpiSupportIfAvailable(window);
    that->window_handle_ = window;
  } else if (Win32Window* that = GetThisFromHandle(window)) {
    return that->MessageHandler(window, message, wparam, lparam);
  }

  return DefWindowProc(window, message, wparam, lparam);
}

LRESULT
Win32Window::MessageHandler(HWND hwnd,
                            UINT const message,
                            WPARAM const wparam,
                            LPARAM const lparam) noexcept {
  switch (message) {
    case WM_TIMER:
      if (wparam == kVigila) {
        // Moon se abre despues o se reinicia: la musica vuelve a quedar justo encima de su
        // escritorio. Si Moon se fue de verdad (un minuto), Sona tambien se cierra.
        g_sin_moon = FindWindowW(L"MoonShellSurface", nullptr) ? 0 : g_sin_moon + 1;
        if (g_sin_moon == 30) PostMessage(hwnd, WM_CLOSE, 0, 0);
        if (!g_encima && EncimaDelEscritorio(hwnd) != hwnd) {
          SetWindowPos(hwnd, HWND_TOP, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
        }
        return 0;
      }
      if (wparam != kEnciende) break;
      KillTimer(hwnd, kEnciende);
      EnableWindow(hwnd, TRUE);
      return 0;
    case WM_WINDOWPOSCHANGING: {
      // Recibir un clic no la sube por encima de los programas.
      auto* pos = reinterpret_cast<WINDOWPOS*>(lparam);
      if (!escritorio_ || (pos->flags & SWP_NOZORDER)) break;
      if (g_encima) {
        pos->hwndInsertAfter = HWND_TOPMOST;
        return 0;
      }
      const HWND tras = EncimaDelEscritorio(hwnd);
      if (tras == hwnd) {
        pos->flags |= SWP_NOZORDER;
      } else {
        pos->hwndInsertAfter = tras;
      }
      return 0;
    }
    case WM_DISPLAYCHANGE:
    case WM_SETTINGCHANGE:
      if (escritorio_) {
        const RECT area = AreaDelEscritorio();
        SetWindowPos(hwnd, nullptr, area.left, area.top, area.right - area.left,
                     area.bottom - area.top, SWP_NOZORDER | SWP_NOACTIVATE);
      }
      break;
    case WM_GETMINMAXINFO: {
      // A popup would otherwise maximize over the taskbar. There is no
      // non-client inset, so fit the outer window to this monitor's work area.
      if (!(GetWindowLongPtr(hwnd, GWL_STYLE) & WS_THICKFRAME)) break;
      MONITORINFO monitor{sizeof(MONITORINFO)};
      if (!GetMonitorInfo(MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST),
                          &monitor)) break;
      auto* limits = reinterpret_cast<MINMAXINFO*>(lparam);
      const RECT& work = monitor.rcWork;
      limits->ptMaxPosition = {work.left - monitor.rcMonitor.left,
                               work.top - monitor.rcMonitor.top};
      limits->ptMaxSize = {work.right - work.left, work.bottom - work.top};
      return 0;
    }
    case WM_NCCALCSIZE:
      // Sona paints every pixel, including the resize hit areas.
      return 0;
    case WM_NCHITTEST: {
      const int edge = ResizeHit(hwnd, lparam);
      if (edge != HTNOWHERE) return edge;
      Caption caption(hwnd);
      POINT pt{GET_X_LPARAM(lparam), GET_Y_LPARAM(lparam)};
      ScreenToClient(hwnd, &pt);
      const int hit = caption.Hit(pt);
      if (hit != HTNOWHERE) return hit;
      break;
    }
    case WM_ERASEBKGND: {
      // Paint obsidian black behind child_content_ (WS_CLIPCHILDREN excludes
      // Flutter) so fullscreen/resize transitions never expose stale DWM bits.
      RECT client{};
      if (GetClientRect(hwnd, &client)) {
        HBRUSH solid = CreateSolidBrush(RGB(0, 0, 0));
        FillRect(reinterpret_cast<HDC>(wparam), &client, solid);
        DeleteObject(solid);
      }
      return 1;
    }
    case WM_PAINT: {
      PAINTSTRUCT ps{};
      HDC dc = BeginPaint(hwnd, &ps);
      Caption caption(hwnd);
      caption.Paint(hwnd, dc, hovered_, pressed_);
      RECT client{};
      if (GetClientRect(hwnd, &client) && client.bottom > caption.bar.bottom) {
        RECT body{0, caption.bar.bottom, client.right, client.bottom};
        HBRUSH solid = CreateSolidBrush(RGB(0, 0, 0));
        FillRect(dc, &body, solid);
        DeleteObject(solid);
      }
      EndPaint(hwnd, &ps);
      return 0;
    }
    case WM_NCLBUTTONDBLCLK:
    case WM_NCLBUTTONDOWN:
      if (wparam == HTCLOSE || wparam == HTMAXBUTTON || wparam == HTMINBUTTON) {
        SetCapture(hwnd);
        pressed_ = hovered_ = static_cast<int>(wparam);
        InvalidateRect(hwnd, nullptr, FALSE);
        return 0;
      }
      break;
    case WM_LBUTTONUP:
      if (pressed_ != HTNOWHERE) {
        const int hit = pressed_;
        const POINT pt{GET_X_LPARAM(lparam), GET_Y_LPARAM(lparam)};
        ReleaseCapture();
        if (Caption(hwnd).Hit(pt) == hit) {
          const UINT command = hit == HTCLOSE ? SC_CLOSE :
              hit == HTMINBUTTON ? SC_MINIMIZE :
              IsZoomed(hwnd) ? SC_RESTORE : SC_MAXIMIZE;
          PostMessage(hwnd, WM_SYSCOMMAND, command, 0);
        }
        return 0;
      }
      break;
    case WM_CAPTURECHANGED:
      pressed_ = HTNOWHERE;
      [[fallthrough]];
    case WM_NCMOUSELEAVE:
    case WM_NCMOUSEMOVE:
    case WM_MOUSEMOVE: {
      Caption caption(hwnd);
      int hit = HTNOWHERE;
      if (message == WM_NCMOUSEMOVE) {
        hit = static_cast<int>(wparam);
        TRACKMOUSEEVENT track{sizeof(TRACKMOUSEEVENT), TME_NONCLIENT | TME_LEAVE, hwnd, 0};
        TrackMouseEvent(&track);
      } else if (message == WM_MOUSEMOVE && pressed_ != HTNOWHERE) {
        hit = caption.Hit({GET_X_LPARAM(lparam), GET_Y_LPARAM(lparam)});
      }
      if (hovered_ != hit) {
        hovered_ = hit;
        InvalidateRect(hwnd, &caption.bar, FALSE);
      }
      if (hit == HTCLOSE || hit == HTMINBUTTON || hit == HTMAXBUTTON) return 0;
      break;
    }
    case WM_DESTROY:
      window_handle_ = nullptr;
      Destroy();
      if (quit_on_close_) {
        PostQuitMessage(0);
      }
      return 0;

    case WM_DPICHANGED: {
      auto newRectSize = reinterpret_cast<RECT*>(lparam);
      LONG newWidth = newRectSize->right - newRectSize->left;
      LONG newHeight = newRectSize->bottom - newRectSize->top;

      SetWindowPos(hwnd, nullptr, newRectSize->left, newRectSize->top, newWidth,
                   newHeight, SWP_NOZORDER | SWP_NOACTIVATE);

      return 0;
    }
    case WM_SIZE: {
      RECT rect = GetClientArea();
      if (child_content_ != nullptr) {
        // Size and position the child window.
        MoveWindow(child_content_, rect.left, rect.top, rect.right - rect.left,
                   rect.bottom - rect.top, TRUE);
      }
      return 0;
    }

    case WM_ACTIVATE:
      if (wparam == WA_INACTIVE) g_con_clic = false;
      InvalidateRect(hwnd, nullptr, FALSE);
      if (wparam != WA_INACTIVE && child_content_ != nullptr) {
        SetFocus(child_content_);
      }
      return 0;

    case WM_DWMCOLORIZATIONCOLORCHANGED:
      UpdateTheme(hwnd);
      return 0;
  }

  return DefWindowProc(window_handle_, message, wparam, lparam);
}

void Win32Window::Destroy() {
  OnDestroy();

  if (window_handle_) {
    DestroyWindow(window_handle_);
    window_handle_ = nullptr;
  }
  if (g_active_window_count == 0) {
    WindowClassRegistrar::GetInstance()->UnregisterWindowClass();
  }
}

Win32Window* Win32Window::GetThisFromHandle(HWND const window) noexcept {
  return reinterpret_cast<Win32Window*>(
      GetWindowLongPtr(window, GWLP_USERDATA));
}

void Win32Window::SetChildContent(HWND content) {
  child_content_ = content;
  SetParent(content, window_handle_);
  SetWindowSubclass(content, ContentProc, 1, 0);
  RECT frame = GetClientArea();

  MoveWindow(content, frame.left, frame.top, frame.right - frame.left,
             frame.bottom - frame.top, true);

  // Luna: al abrirse no le quita el foco a lo que se este usando.
  if (!escritorio_) SetFocus(child_content_);
}

RECT Win32Window::GetClientArea() {
  RECT frame;
  GetClientRect(window_handle_, &frame);
  frame.top = std::min(frame.bottom, Caption(window_handle_).bar.bottom);
  return frame;
}

HWND Win32Window::GetHandle() {
  return window_handle_;
}

void Win32Window::SetQuitOnClose(bool quit_on_close) {
  quit_on_close_ = quit_on_close;
}

bool Win32Window::OnCreate() {
  // No-op; provided for subclasses.
  return true;
}

void Win32Window::OnDestroy() {
  // No-op; provided for subclasses.
}

void Win32Window::UpdateTheme(HWND const window) {
  const BOOL dark = TRUE;
  DwmSetWindowAttribute(window, DWMWA_USE_IMMERSIVE_DARK_MODE, &dark, sizeof(dark));
  // Windows 11 supports DWMWA_COLOR_NONE. Older builds still paint the
  // accent frame unless non-client rendering is explicitly disabled.
  constexpr COLORREF no_border = 0xfffffffe;
  if (FAILED(DwmSetWindowAttribute(window, 34 /* DWMWA_BORDER_COLOR */,
                                   &no_border, sizeof(no_border)))) {
    const DWMNCRENDERINGPOLICY policy = DWMNCRP_DISABLED;
    DwmSetWindowAttribute(window, DWMWA_NCRENDERING_POLICY, &policy,
                          sizeof(policy));
  }
}
