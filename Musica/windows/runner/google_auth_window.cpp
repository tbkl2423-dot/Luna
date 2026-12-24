#include "google_auth_window.h"

#include <dwmapi.h>
#include <shlobj.h>

#include <algorithm>
#include <array>
#include <cwctype>
#include <fstream>

#include "resource.h"

namespace {

#ifndef DWMWA_USE_IMMERSIVE_DARK_MODE
#define DWMWA_USE_IMMERSIVE_DARK_MODE 20
#endif

#ifndef DWMWA_CAPTION_COLOR
#define DWMWA_CAPTION_COLOR 35
#endif

constexpr const wchar_t kGoogleAuthWindowClass[] = L"SONA_GOOGLE_AUTH_WINDOW";
constexpr const wchar_t kDefaultTitle[] =
    L"Sona \u2014 Sign in with Google";
constexpr const wchar_t kGoogleAccountChooserUrl[] =
    L"https://accounts.google.com/AccountChooser"
    L"?ltmpl=music&service=youtube&uilel=3"
    L"&continue=https%3A%2F%2Fwww.youtube.com%2Fsignin"
    L"%3Faction_handle_signin%3Dtrue%26app%3Ddesktop"
    L"%26next%3Dhttps%253A%252F%252Fmusic.youtube.com%252F";
constexpr const wchar_t kMusicCookieTargetUrl[] = L"https://music.youtube.com";

constexpr int kLogicalWidth = 520;
constexpr int kLogicalHeight = 680;

constexpr const wchar_t kSessionProbeScript[] =
    L"(function(){"
    L"try{"
    L"var c=window.ytcfg;"
    L"var li=(c&&c.get)?c.get('LOGGED_IN'):null;"
    L"var idx=(c&&c.get)?c.get('SESSION_INDEX'):null;"
    L"var pid=(c&&c.get)?c.get('DELEGATED_SESSION_ID'):null;"
    L"return JSON.stringify({"
    L"loggedIn:(typeof li==='boolean')?li:null,"
    L"authUser:(idx!==undefined&&idx!==null)?String(idx):'',"
    L"pageId:(pid!==undefined&&pid!==null)?String(pid):''"
    L"});"
    L"}catch(e){return '{}';}"
    L"})();";

HBRUSH g_dark_bg_brush = nullptr;

std::wstring ToLowerWide(const std::wstring& input) {
  std::wstring out = input;
  std::transform(out.begin(), out.end(), out.begin(),
                 [](wchar_t ch) { return static_cast<wchar_t>(towlower(ch)); });
  return out;
}

bool EqualsIgnoreCaseAscii(const std::string& a, const char* b) {
  size_t i = 0;
  for (; i < a.size() && b[i] != '\0'; ++i) {
    char ca = a[i];
    char cb = b[i];
    if (ca >= 'A' && ca <= 'Z') ca = static_cast<char>(ca - 'A' + 'a');
    if (cb >= 'A' && cb <= 'Z') cb = static_cast<char>(cb - 'A' + 'a');
    if (ca != cb) return false;
  }
  return i == a.size() && b[i] == '\0';
}

bool IsAllDigitsAscii(const std::string& s) {
  return !s.empty() && std::all_of(s.begin(), s.end(), [](unsigned char c) {
           return c >= '0' && c <= '9';
         });
}

int HexDigitValue(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'a' && c <= 'f') return c - 'a' + 10;
  if (c >= 'A' && c <= 'F') return c - 'A' + 10;
  return -1;
}

std::string UrlDecodeOnce(const std::string& input) {
  std::string out;
  out.reserve(input.size());
  for (size_t i = 0; i < input.size(); ++i) {
    if (input[i] == '%' && i + 2 < input.size()) {
      const int hi = HexDigitValue(input[i + 1]);
      const int lo = HexDigitValue(input[i + 2]);
      if (hi >= 0 && lo >= 0) {
        out.push_back(static_cast<char>((hi << 4) | lo));
        i += 2;
        continue;
      }
    }
    out.push_back(input[i]);
  }
  return out;
}

std::string ExtractAuthUserFromUtf8(const std::string& utf8, int depth) {
  if (utf8.empty() || depth > 2) return {};
  const size_t q_pos = utf8.find('?');
  if (q_pos != std::string::npos) {
    size_t pos = q_pos + 1;
    size_t frag = utf8.find('#', pos);
    const size_t limit = (frag == std::string::npos) ? utf8.size() : frag;
    std::string nested_match;
    while (pos < limit) {
      size_t amp = utf8.find('&', pos);
      if (amp == std::string::npos || amp > limit) amp = limit;
      const std::string pair = utf8.substr(pos, amp - pos);
      const size_t eq = pair.find('=');
      if (eq != std::string::npos) {
        const std::string key = pair.substr(0, eq);
        const std::string val = pair.substr(eq + 1);
        if (EqualsIgnoreCaseAscii(key, "authuser") ||
            EqualsIgnoreCaseAscii(key, "sessionindex")) {
          if (IsAllDigitsAscii(val)) {
            return val;
          }
        } else if (nested_match.empty() &&
                   (EqualsIgnoreCaseAscii(key, "continue") ||
                    EqualsIgnoreCaseAscii(key, "next") ||
                    EqualsIgnoreCaseAscii(key, "followup"))) {
          const std::string decoded = UrlDecodeOnce(val);
          nested_match = ExtractAuthUserFromUtf8(decoded, depth + 1);
        }
      }
      pos = amp + 1;
    }
    if (!nested_match.empty()) {
      return nested_match;
    }
  }
  const size_t u_pos = utf8.find("/u/");
  if (u_pos != std::string::npos) {
    size_t start = u_pos + 3;
    size_t end = start;
    while (end < utf8.size() && utf8[end] >= '0' && utf8[end] <= '9') {
      ++end;
    }
    if (end > start) {
      return utf8.substr(start, end - start);
    }
  }
  return {};
}

// Strips query strings and fragments so diagnostic logs only ever record
// scheme + host + path (never tokens, session parameters, or cookies).
std::wstring SanitizeUrlHostPath(const std::wstring& url) {
  size_t cut = url.find_first_of(L"?#");
  std::wstring clean = (cut == std::wstring::npos) ? url : url.substr(0, cut);
  if (clean.size() > 120) {
    clean.resize(120);
  }
  return clean;
}

// Unescapes a JSON string literal returned by ExecuteScript (which wraps a
// string result in outer quotes and escapes inner quotes/backslashes).
std::string UnwrapExecuteScriptJsonString(const std::string& raw) {
  if (raw.size() < 2 || raw.front() != '"' || raw.back() != '"') {
    return raw;
  }
  std::string out;
  out.reserve(raw.size() - 2);
  for (size_t i = 1; i + 1 < raw.size(); ++i) {
    if (raw[i] == '\\' && i + 2 < raw.size()) {
      const char next = raw[++i];
      switch (next) {
        case '"':
          out.push_back('"');
          break;
        case '\\':
          out.push_back('\\');
          break;
        case '/':
          out.push_back('/');
          break;
        case 'n':
          out.push_back('\n');
          break;
        case 'r':
          out.push_back('\r');
          break;
        case 't':
          out.push_back('\t');
          break;
        default:
          out.push_back(next);
          break;
      }
    } else {
      out.push_back(raw[i]);
    }
  }
  return out;
}

}  // namespace

GoogleAuthWindow::GoogleAuthWindow() = default;

GoogleAuthWindow::~GoogleAuthWindow() {
  Close();
}

std::wstring GoogleAuthWindow::ResolveLogFilePath() {
  PWSTR local_app_data = nullptr;
  std::wstring base;
  if (SUCCEEDED(SHGetKnownFolderPath(FOLDERID_LocalAppData, 0, nullptr,
                                     &local_app_data)) &&
      local_app_data != nullptr) {
    base.assign(local_app_data);
    CoTaskMemFree(local_app_data);
  }
  if (base.empty()) return {};
  while (!base.empty() && (base.back() == L'\\' || base.back() == L'/')) {
    base.pop_back();
  }
  const std::wstring sona_dir = base + L"\\LunaMusica";
  CreateDirectoryW(sona_dir.c_str(), nullptr);
  const std::wstring logs_dir = sona_dir + L"\\Logs";
  CreateDirectoryW(logs_dir.c_str(), nullptr);
  return logs_dir + L"\\google_auth.log";
}

void GoogleAuthWindow::ResetLogFile() {
  const std::wstring path = ResolveLogFilePath();
  if (path.empty()) return;
  std::ofstream out(path, std::ios::out | std::ios::trunc | std::ios::binary);
  (void)out;
}

void GoogleAuthWindow::LogStep(const wchar_t* step,
                               const std::wstring& detail) {
  std::wstring line = L"[SonaGoogleAuth] ";
  line += step;
  if (!detail.empty()) {
    line += L" ";
    line += detail;
  }
  line += L"\r\n";
  OutputDebugStringW(line.c_str());

  const std::wstring path = ResolveLogFilePath();
  if (!path.empty()) {
    std::ofstream out(path, std::ios::out | std::ios::app | std::ios::binary);
    if (out.is_open()) {
      const std::string utf8 = WideToUtf8(line);
      out.write(utf8.data(), static_cast<std::streamsize>(utf8.size()));
    }
  }
}

bool GoogleAuthWindow::EnsureWindowClassRegistered() {
  static bool registered = false;
  if (registered) {
    return true;
  }
  if (!g_dark_bg_brush) {
    g_dark_bg_brush = CreateSolidBrush(RGB(14, 14, 18));
  }
  WNDCLASSEXW wc = {};
  wc.cbSize = sizeof(WNDCLASSEXW);
  wc.style = CS_HREDRAW | CS_VREDRAW;
  wc.lpfnWndProc = GoogleAuthWindow::WndProc;
  wc.hInstance = GetModuleHandleW(nullptr);
  wc.hIcon = LoadIconW(wc.hInstance, MAKEINTRESOURCEW(IDI_APP_ICON));
  wc.hIconSm = wc.hIcon;
  wc.hCursor = LoadCursorW(nullptr, IDC_ARROW);
  wc.hbrBackground = g_dark_bg_brush;
  wc.lpszClassName = kGoogleAuthWindowClass;
  if (RegisterClassExW(&wc) == 0 &&
      GetLastError() != ERROR_CLASS_ALREADY_EXISTS) {
    return false;
  }
  registered = true;
  return true;
}

std::wstring GoogleAuthWindow::Utf8ToWide(const std::string& utf8) {
  if (utf8.empty()) return {};
  const int needed = MultiByteToWideChar(
      CP_UTF8, 0, utf8.data(), static_cast<int>(utf8.size()), nullptr, 0);
  if (needed <= 0) return {};
  std::wstring out(static_cast<size_t>(needed), L'\0');
  MultiByteToWideChar(CP_UTF8, 0, utf8.data(), static_cast<int>(utf8.size()),
                      out.data(), needed);
  return out;
}

std::string GoogleAuthWindow::WideToUtf8(const std::wstring& wide) {
  if (wide.empty()) return {};
  const int needed = WideCharToMultiByte(
      CP_UTF8, 0, wide.data(), static_cast<int>(wide.size()), nullptr, 0,
      nullptr, nullptr);
  if (needed <= 0) return {};
  std::string out(static_cast<size_t>(needed), '\0');
  WideCharToMultiByte(CP_UTF8, 0, wide.data(), static_cast<int>(wide.size()),
                      out.data(), needed, nullptr, nullptr);
  return out;
}

std::wstring GoogleAuthWindow::ResolveUserDataFolder() {
  PWSTR local_app_data = nullptr;
  std::wstring base;
  if (SUCCEEDED(SHGetKnownFolderPath(FOLDERID_LocalAppData, 0, nullptr,
                                     &local_app_data)) &&
      local_app_data != nullptr) {
    base.assign(local_app_data);
    CoTaskMemFree(local_app_data);
  }
  if (base.empty()) {
    wchar_t temp_dir[MAX_PATH] = {};
    const DWORD len = GetTempPathW(MAX_PATH, temp_dir);
    if (len > 0 && len < MAX_PATH) {
      base.assign(temp_dir, len);
    }
  }
  while (!base.empty() && (base.back() == L'\\' || base.back() == L'/')) {
    base.pop_back();
  }
  const std::wstring sona_dir = base + L"\\LunaMusica";
  CreateDirectoryW(sona_dir.c_str(), nullptr);
  const std::wstring profile_dir = sona_dir + L"\\GoogleSignInProfile";
  CreateDirectoryW(profile_dir.c_str(), nullptr);
  return profile_dir;
}

bool GoogleAuthWindow::IsYouTubeMusicUrl(const std::wstring& url) {
  const std::wstring lower = ToLowerWide(url);
  const std::wstring prefix = L"https://music.youtube.com";
  if (lower.rfind(prefix, 0) != 0) {
    return false;
  }
  if (lower.size() == prefix.size()) {
    return true;
  }
  const wchar_t boundary = lower[prefix.size()];
  return boundary == L'/' || boundary == L'?' || boundary == L'#';
}

std::string GoogleAuthWindow::ExtractAuthUserFromUrl(const std::wstring& url) {
  return ExtractAuthUserFromUtf8(WideToUtf8(url), 0);
}

std::string GoogleAuthWindow::ExtractJsonStringField(const std::string& json,
                                                     const std::string& key) {
  const std::string needle = "\"" + key + "\":\"";
  const size_t pos = json.find(needle);
  if (pos == std::string::npos) return {};
  const size_t start = pos + needle.size();
  const size_t end = json.find('"', start);
  if (end == std::string::npos) return {};
  return json.substr(start, end - start);
}

int GoogleAuthWindow::ExtractJsonBoolField(const std::string& json,
                                           const std::string& key) {
  const std::string needle = "\"" + key + "\":";
  const size_t pos = json.find(needle);
  if (pos == std::string::npos) return -1;
  const size_t start = pos + needle.size();
  if (json.compare(start, 4, "true") == 0) return 1;
  if (json.compare(start, 5, "false") == 0) return 0;
  return -1;
}

void GoogleAuthWindow::Launch(
    HWND owner_hwnd,
    const std::string& title_utf8,
    std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result) {
  if (hwnd_ != nullptr && IsWindow(hwnd_)) {
    SetForegroundWindow(hwnd_);
    result->Error("ALREADY_IN_PROGRESS",
                  "Google sign-in window is already open.");
    return;
  }

  if (!EnsureWindowClassRegistered()) {
    result->Error("WINDOW_REGISTER_FAILED",
                  "Could not register Google sign-in window class.");
    return;
  }

  owner_hwnd_ = owner_hwnd;
  pending_result_ = std::move(result);
  deferred_completion_ = DeferredCompletion{};
  session_alive_ = std::make_shared<bool>(true);
  last_music_url_.clear();
  chosen_auth_user_.clear();
  forced_authuser_redirect_ = false;
  session_completed_ = false;
  teardown_posted_ = false;
  extraction_in_flight_ = false;
  extraction_retries_ = 0;
  has_nav_start_token_ = false;
  has_nav_token_ = false;
  has_src_token_ = false;
  ResetLogFile();

  // Compute DPI-aware 520x680 dimensions centered over the main Sona window.
  UINT dpi = 96;
  if (owner_hwnd != nullptr) {
    dpi = GetDpiForWindow(owner_hwnd);
    if (dpi == 0) dpi = 96;
  }
  int width = MulDiv(kLogicalWidth, static_cast<int>(dpi), 96);
  int height = MulDiv(kLogicalHeight, static_cast<int>(dpi), 96);

  MONITORINFO mi = {};
  mi.cbSize = sizeof(MONITORINFO);
  HMONITOR monitor =
      owner_hwnd != nullptr
          ? MonitorFromWindow(owner_hwnd, MONITOR_DEFAULTTONEAREST)
          : MonitorFromPoint(POINT{0, 0}, MONITOR_DEFAULTTOPRIMARY);
  RECT work_area = {0, 0, 1280, 800};
  if (GetMonitorInfoW(monitor, &mi)) {
    work_area = mi.rcWork;
  }

  const int max_w =
      std::max(360, static_cast<int>(work_area.right - work_area.left) - 48);
  const int max_h =
      std::max(440, static_cast<int>(work_area.bottom - work_area.top) - 48);
  width = std::min(width, max_w);
  height = std::min(height, max_h);

  int x = work_area.left + ((work_area.right - work_area.left) - width) / 2;
  int y = work_area.top + ((work_area.bottom - work_area.top) - height) / 2;
  RECT owner_rect = {};
  if (owner_hwnd != nullptr && GetWindowRect(owner_hwnd, &owner_rect)) {
    x = owner_rect.left + ((owner_rect.right - owner_rect.left) - width) / 2;
    y = owner_rect.top + ((owner_rect.bottom - owner_rect.top) - height) / 2;
    x = std::clamp(x, static_cast<int>(work_area.left),
                   static_cast<int>(work_area.right) - width);
    y = std::clamp(y, static_cast<int>(work_area.top),
                   static_cast<int>(work_area.bottom) - height);
  }

  std::wstring title = Utf8ToWide(title_utf8);
  if (title.empty()) {
    title = kDefaultTitle;
  }

  hwnd_ = CreateWindowExW(WS_EX_APPWINDOW, kGoogleAuthWindowClass,
                          title.c_str(), WS_OVERLAPPEDWINDOW, x, y, width,
                          height, owner_hwnd, nullptr,
                          GetModuleHandleW(nullptr), this);
  if (!hwnd_) {
    ScheduleCompletionError("WINDOW_CREATE_FAILED",
                            "Failed to create Google sign-in window.");
    return;
  }

  LogStep(L"window_created");

  BOOL use_dark = TRUE;
  DwmSetWindowAttribute(hwnd_, DWMWA_USE_IMMERSIVE_DARK_MODE, &use_dark,
                        sizeof(use_dark));
  COLORREF dark_caption = RGB(14, 14, 18);
  DwmSetWindowAttribute(hwnd_, DWMWA_CAPTION_COLOR, &dark_caption,
                        sizeof(dark_caption));

  ShowWindow(hwnd_, SW_SHOWNORMAL);
  UpdateWindow(hwnd_);
  SetForegroundWindow(hwnd_);

  InitializeWebView();
}

void GoogleAuthWindow::InitializeWebView() {
  const std::wstring user_data_folder = ResolveUserDataFolder();
  auto alive = session_alive_;

  const HRESULT hr = CreateCoreWebView2EnvironmentWithOptions(
      nullptr, user_data_folder.c_str(), nullptr,
      Microsoft::WRL::Callback<
          ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler>(
          [this, alive](HRESULT env_hr,
                        ICoreWebView2Environment* env) -> HRESULT {
            if (!*alive || session_completed_ || !hwnd_ || !IsWindow(hwnd_)) {
              return S_OK;
            }
            if (FAILED(env_hr) || env == nullptr) {
              ScheduleCompletionError(
                  "WEBVIEW2_UNAVAILABLE",
                  "Microsoft Edge WebView2 Runtime failed to initialize.");
              return S_OK;
            }
            environment_ = env;

            const HRESULT ctrl_hr = env->CreateCoreWebView2Controller(
                hwnd_,
                Microsoft::WRL::Callback<
                    ICoreWebView2CreateCoreWebView2ControllerCompletedHandler>(
                    [this, alive](HRESULT res,
                                  ICoreWebView2Controller* controller)
                        -> HRESULT {
                      if (!*alive || session_completed_ || !hwnd_ ||
                          !IsWindow(hwnd_)) {
                        return S_OK;
                      }
                      if (FAILED(res) || controller == nullptr) {
                        ScheduleCompletionError(
                            "WEBVIEW2_CONTROLLER_FAILED",
                            "Failed to create WebView2 controller.");
                        return S_OK;
                      }
                      controller_ = controller;
                      Microsoft::WRL::ComPtr<ICoreWebView2Controller2>
                          controller2;
                      if (SUCCEEDED(controller_.As(&controller2)) &&
                          controller2) {
                        controller2->put_DefaultBackgroundColor(
                            COREWEBVIEW2_COLOR{255, 14, 14, 18});
                      }
                      controller_->get_CoreWebView2(&webview_);
                      if (!webview_) {
                        ScheduleCompletionError(
                            "WEBVIEW2_MISSING",
                            "Failed to acquire CoreWebView2 instance.");
                        return S_OK;
                      }

                      // Keep default standard Edge/Chromium User-Agent
                      // untouched.
                      Microsoft::WRL::ComPtr<ICoreWebView2Settings> settings;
                      if (SUCCEEDED(webview_->get_Settings(&settings)) &&
                          settings) {
                        settings->put_IsStatusBarEnabled(FALSE);
                        settings->put_AreDevToolsEnabled(FALSE);
                        settings->put_AreDefaultContextMenusEnabled(TRUE);
                      }

                      ResizeWebView();
                      controller_->put_IsVisible(TRUE);

                      if (SUCCEEDED(webview_->add_NavigationStarting(
                              Microsoft::WRL::Callback<
                                  ICoreWebView2NavigationStartingEventHandler>(
                                  [this, alive](
                                      ICoreWebView2*,
                                      ICoreWebView2NavigationStartingEventArgs*
                                          args) -> HRESULT {
                                    if (!*alive || session_completed_ ||
                                        args == nullptr) {
                                      return S_OK;
                                    }
                                    LPWSTR uri = nullptr;
                                    if (SUCCEEDED(args->get_Uri(&uri)) &&
                                        uri != nullptr) {
                                      std::wstring target(uri);
                                      CoTaskMemFree(uri);
                                      ObserveNavigationUrl(target,
                                                           L"nav_start");
                                    }
                                    return S_OK;
                                  })
                                  .Get(),
                              &nav_start_token_))) {
                        has_nav_start_token_ = true;
                      }

                      if (SUCCEEDED(webview_->add_NavigationCompleted(
                              Microsoft::WRL::Callback<
                                  ICoreWebView2NavigationCompletedEventHandler>(
                                  [this, alive](
                                      ICoreWebView2* sender,
                                      ICoreWebView2NavigationCompletedEventArgs*
                                          args) -> HRESULT {
                                    if (!*alive || session_completed_ ||
                                        sender == nullptr) {
                                      return S_OK;
                                    }
                                    BOOL succeeded = FALSE;
                                    if (args != nullptr) {
                                      args->get_IsSuccess(&succeeded);
                                    }
                                    if (!succeeded) {
                                      return S_OK;
                                    }
                                    LPWSTR uri = nullptr;
                                    if (SUCCEEDED(sender->get_Source(&uri)) &&
                                        uri != nullptr) {
                                      std::wstring current(uri);
                                      CoTaskMemFree(uri);
                                      ObserveNavigationUrl(current,
                                                           L"nav_done");
                                      OnNavigationCompleted(current);
                                    }
                                    return S_OK;
                                  })
                                  .Get(),
                              &nav_token_))) {
                        has_nav_token_ = true;
                      }

                      if (SUCCEEDED(webview_->add_SourceChanged(
                              Microsoft::WRL::Callback<
                                  ICoreWebView2SourceChangedEventHandler>(
                                  [this, alive](
                                      ICoreWebView2* sender,
                                      ICoreWebView2SourceChangedEventArgs*)
                                      -> HRESULT {
                                    if (!*alive || session_completed_ ||
                                        sender == nullptr) {
                                      return S_OK;
                                    }
                                    LPWSTR uri = nullptr;
                                    if (SUCCEEDED(sender->get_Source(&uri)) &&
                                        uri != nullptr) {
                                      std::wstring current(uri);
                                      CoTaskMemFree(uri);
                                      ObserveNavigationUrl(current,
                                                           L"source_changed");
                                    }
                                    return S_OK;
                                  })
                                  .Get(),
                              &src_token_))) {
                        has_src_token_ = true;
                      }

                      LogStep(L"webview_ready");
                      ClearYouTubeCookiesAndNavigate();
                      return S_OK;
                    })
                    .Get());

            if (FAILED(ctrl_hr)) {
              ScheduleCompletionError(
                  "WEBVIEW2_CONTROLLER_FAILED",
                  "CreateCoreWebView2Controller call failed.");
            }
            return S_OK;
          })
          .Get());

  if (FAILED(hr)) {
    ScheduleCompletionError(
        "WEBVIEW2_UNAVAILABLE",
        "Microsoft Edge WebView2 Runtime is not available.");
  }
}

void GoogleAuthWindow::ClearYouTubeCookiesAndNavigate() {
  if (session_completed_ || !webview_ || !session_alive_ || !*session_alive_) {
    return;
  }
  Microsoft::WRL::ComPtr<ICoreWebView2_2> webview2;
  Microsoft::WRL::ComPtr<ICoreWebView2CookieManager> cookie_manager;
  if (FAILED(webview_.As(&webview2)) || !webview2 ||
      FAILED(webview2->get_CookieManager(&cookie_manager)) || !cookie_manager) {
    webview_->Navigate(kGoogleAccountChooserUrl);
    return;
  }

  // Clear ONLY YouTube-domain cookies so stale previous-account YouTube
  // sessions (SAPISID / LOGIN_INFO / SESSION_INDEX) cannot hijack the chosen
  // account, while preserving accounts.google.com cookies so the Google
  // Account Chooser still lists all remembered Google accounts.
  static constexpr std::array<const wchar_t*, 3> kYouTubeOrigins = {
      L"https://music.youtube.com",
      L"https://www.youtube.com",
      L"https://accounts.youtube.com",
  };
  auto alive = session_alive_;
  auto pending = std::make_shared<int>(static_cast<int>(kYouTubeOrigins.size()));
  auto deleted_total = std::make_shared<UINT>(0);

  for (const wchar_t* origin : kYouTubeOrigins) {
    const HRESULT hr = cookie_manager->GetCookies(
        origin,
        Microsoft::WRL::Callback<ICoreWebView2GetCookiesCompletedHandler>(
            [this, alive, cookie_manager, pending, deleted_total](
                HRESULT res, ICoreWebView2CookieList* list) -> HRESULT {
              if (!*alive || session_completed_ || !webview_) {
                return S_OK;
              }
              if (SUCCEEDED(res) && list != nullptr) {
                UINT count = 0;
                list->get_Count(&count);
                for (UINT i = 0; i < count; ++i) {
                  Microsoft::WRL::ComPtr<ICoreWebView2Cookie> cookie;
                  if (SUCCEEDED(list->GetValueAtIndex(i, &cookie)) && cookie) {
                    cookie_manager->DeleteCookie(cookie.Get());
                    ++(*deleted_total);
                  }
                }
              }
              --(*pending);
              if (*pending == 0) {
                LogStep(L"youtube_cookies_cleared",
                        L"count=" + std::to_wstring(*deleted_total));
                webview_->Navigate(kGoogleAccountChooserUrl);
              }
              return S_OK;
            })
            .Get());
    if (FAILED(hr)) {
      --(*pending);
      if (*pending == 0) {
        webview_->Navigate(kGoogleAccountChooserUrl);
      }
    }
  }
}

void GoogleAuthWindow::ResizeWebView() {
  if (!controller_ || !hwnd_ || session_completed_) return;
  RECT bounds = {};
  if (GetClientRect(hwnd_, &bounds)) {
    controller_->put_Bounds(bounds);
  }
}

void GoogleAuthWindow::ObserveNavigationUrl(const std::wstring& url,
                                            const wchar_t* event_name) {
  if (session_completed_ || url.empty()) {
    return;
  }
  const std::string parsed_auth = ExtractAuthUserFromUrl(url);
  if (!parsed_auth.empty()) {
    chosen_auth_user_ = parsed_auth;
  }
  std::wstring detail = SanitizeUrlHostPath(url);
  if (!parsed_auth.empty()) {
    detail += L" authuser=" + Utf8ToWide(parsed_auth);
  }
  LogStep(event_name, detail);
}

void GoogleAuthWindow::OnNavigationCompleted(const std::wstring& url) {
  if (session_completed_ || !IsYouTubeMusicUrl(url)) {
    return;
  }
  const bool first_music_hit = last_music_url_.empty();
  last_music_url_ = url;
  if (first_music_hit) {
    LogStep(L"navigated_music_yt",
            L"chosenAuthUser=" + Utf8ToWide(chosen_auth_user_));
  }
  if (!extraction_in_flight_) {
    extraction_retries_ = 0;
    BeginSessionExtraction();
  }
}

void GoogleAuthWindow::ScheduleExtractionRetry(UINT delay_ms) {
  if (session_completed_ || !hwnd_ || !IsWindow(hwnd_)) return;
  KillTimer(hwnd_, kExtractionTimerId);
  SetTimer(hwnd_, kExtractionTimerId, delay_ms, nullptr);
}

void GoogleAuthWindow::BeginSessionExtraction() {
  if (session_completed_ || !webview_ || !session_alive_ || !*session_alive_) {
    return;
  }
  extraction_in_flight_ = true;
  auto alive = session_alive_;
  const std::string url_auth_user = ExtractAuthUserFromUrl(last_music_url_);
  if (!url_auth_user.empty()) {
    chosen_auth_user_ = url_auth_user;
  }

  const HRESULT hr = webview_->ExecuteScript(
      kSessionProbeScript,
      Microsoft::WRL::Callback<ICoreWebView2ExecuteScriptCompletedHandler>(
          [this, alive](HRESULT res,
                        LPCWSTR result_object_as_json) -> HRESULT {
            if (!*alive || session_completed_ || !webview_) {
              return S_OK;
            }
            std::string parsed_auth;
            std::string page_id;
            int logged_in_flag = -1;
            if (SUCCEEDED(res) && result_object_as_json != nullptr) {
              const std::string raw = WideToUtf8(result_object_as_json);
              const std::string unwrapped = UnwrapExecuteScriptJsonString(raw);
              parsed_auth = ExtractJsonStringField(unwrapped, "authUser");
              page_id = ExtractJsonStringField(unwrapped, "pageId");
              logged_in_flag = ExtractJsonBoolField(unwrapped, "loggedIn");
            }
            LogStep(L"ytcfg_probe",
                    L"loggedIn=" + std::to_wstring(logged_in_flag) +
                        L" sessionIndex=" + Utf8ToWide(parsed_auth) +
                        L" chosenAuthUser=" + Utf8ToWide(chosen_auth_user_) +
                        L" hasPageId=" +
                        std::wstring(page_id.empty() ? L"0" : L"1"));

            // If ytcfg explicitly reports NOT logged in, keep window open so
            // the user can finish signing in.
            if (logged_in_flag == 0) {
              extraction_in_flight_ = false;
              return S_OK;
            }

            // Wait for ytcfg to finish initializing on music.youtube.com
            // instead of falling back blindly to authUser="0".
            if (logged_in_flag == -1) {
              extraction_in_flight_ = false;
              if (extraction_retries_ < kMaxExtractionRetries) {
                ++extraction_retries_;
                ScheduleExtractionRetry(250);
              }
              return S_OK;
            }

            // Self-healing guard: if Google's redirect chain explicitly
            // carried a chosen authuser (e.g. "1") but music.youtube.com
            // landed on a different SESSION_INDEX (e.g. "0"), force a single
            // reload onto `https://music.youtube.com/?authuser=<chosen>`.
            if (!chosen_auth_user_.empty() && !parsed_auth.empty() &&
                parsed_auth != chosen_auth_user_ &&
                !forced_authuser_redirect_) {
              forced_authuser_redirect_ = true;
              extraction_in_flight_ = false;
              extraction_retries_ = 0;
              LogStep(L"authuser_mismatch_redirect",
                      L"sessionIndex=" + Utf8ToWide(parsed_auth) +
                          L" -> chosen=" + Utf8ToWide(chosen_auth_user_));
              const std::wstring target =
                  L"https://music.youtube.com/?authuser=" +
                  Utf8ToWide(chosen_auth_user_);
              webview_->Navigate(target.c_str());
              return S_OK;
            }

            std::string final_auth_user = !parsed_auth.empty()
                                              ? parsed_auth
                                              : (!chosen_auth_user_.empty()
                                                     ? chosen_auth_user_
                                                     : std::string("0"));
            CollectCookiesAndFinish(final_auth_user, page_id, logged_in_flag);
            return S_OK;
          })
          .Get());

  if (FAILED(hr)) {
    extraction_in_flight_ = false;
    if (extraction_retries_ < kMaxExtractionRetries) {
      ++extraction_retries_;
      ScheduleExtractionRetry(250);
    }
  }
}

void GoogleAuthWindow::CollectCookiesAndFinish(const std::string& auth_user,
                                               const std::string& page_id,
                                               int logged_in_flag) {
  if (session_completed_ || !webview_ || !session_alive_ || !*session_alive_) {
    return;
  }
  Microsoft::WRL::ComPtr<ICoreWebView2_2> webview2;
  if (FAILED(webview_.As(&webview2)) || !webview2) {
    extraction_in_flight_ = false;
    ScheduleCompletionError(
        "WEBVIEW2_COOKIES_UNAVAILABLE",
        "ICoreWebView2_2 cookie manager interface is unavailable.");
    return;
  }
  Microsoft::WRL::ComPtr<ICoreWebView2CookieManager> cookie_manager;
  if (FAILED(webview2->get_CookieManager(&cookie_manager)) || !cookie_manager) {
    extraction_in_flight_ = false;
    ScheduleCompletionError("WEBVIEW2_COOKIES_UNAVAILABLE",
                            "Could not access WebView2 cookie manager.");
    return;
  }

  auto alive = session_alive_;
  const HRESULT hr = cookie_manager->GetCookies(
      kMusicCookieTargetUrl,
      Microsoft::WRL::Callback<ICoreWebView2GetCookiesCompletedHandler>(
          [this, alive, auth_user, page_id, logged_in_flag](
              HRESULT res, ICoreWebView2CookieList* cookie_list) -> HRESULT {
            if (!*alive || session_completed_) {
              return S_OK;
            }
            extraction_in_flight_ = false;
            if (FAILED(res) || cookie_list == nullptr) {
              if (extraction_retries_ < kMaxExtractionRetries) {
                ++extraction_retries_;
                ScheduleExtractionRetry(350);
              }
              return S_OK;
            }

            UINT count = 0;
            cookie_list->get_Count(&count);
            std::string header;
            bool has_sapisid = false;
            for (UINT i = 0; i < count; ++i) {
              Microsoft::WRL::ComPtr<ICoreWebView2Cookie> cookie;
              if (FAILED(cookie_list->GetValueAtIndex(i, &cookie)) || !cookie) {
                continue;
              }
              LPWSTR name_w = nullptr;
              LPWSTR value_w = nullptr;
              cookie->get_Name(&name_w);
              cookie->get_Value(&value_w);
              if (name_w != nullptr && value_w != nullptr) {
                const std::string name = WideToUtf8(name_w);
                const std::string value = WideToUtf8(value_w);
                if (!name.empty() && !value.empty()) {
                  if (!header.empty()) {
                    header += "; ";
                  }
                  header += name;
                  header += '=';
                  header += value;
                  if (name == "SAPISID" || name == "__Secure-3PAPISID" ||
                      name == "__Secure-1PAPISID") {
                    has_sapisid = true;
                  }
                }
              }
              if (name_w != nullptr) CoTaskMemFree(name_w);
              if (value_w != nullptr) CoTaskMemFree(value_w);
            }

            // Require both a valid SAPISID signing cookie AND confirmed
            // LOGGED_IN === true from music.youtube.com ytcfg.
            if (!has_sapisid || logged_in_flag != 1) {
              if (logged_in_flag != 0 &&
                  extraction_retries_ < kMaxExtractionRetries) {
                ++extraction_retries_;
                ScheduleExtractionRetry(250);
              }
              return S_OK;
            }

            LogStep(L"cookies_captured",
                    L"count=" + std::to_wstring(count) + L" authUser=" +
                        Utf8ToWide(auth_user) + L" hasPageId=" +
                        std::wstring(page_id.empty() ? L"0" : L"1"));
            // CRITICAL: Never close controller_ or destroy hwnd_ synchronously
            // inside this WebView2 COM callback; schedule deferred teardown on
            // the next Win32 message-loop tick to prevent EmbeddedBrowserWebView
            // use-after-free crashes (0xc0000005).
            ScheduleCompletionSuccess(header, auth_user, page_id);
            return S_OK;
          })
          .Get());

  if (FAILED(hr)) {
    extraction_in_flight_ = false;
  }
}

void GoogleAuthWindow::ScheduleCompletionSuccess(
    const std::string& cookie_header,
    const std::string& auth_user,
    const std::string& page_id) {
  if (session_completed_) return;
  session_completed_ = true;
  if (session_alive_) {
    *session_alive_ = false;
  }
  extraction_in_flight_ = false;

  deferred_completion_ = DeferredCompletion{};
  deferred_completion_.kind = DeferredCompletion::Kind::kSuccess;
  deferred_completion_.cookie_header = cookie_header;
  deferred_completion_.auth_user = auth_user;
  deferred_completion_.page_id = page_id;
  deferred_completion_.result = std::move(pending_result_);

  PostDeferredClose();
}

void GoogleAuthWindow::ScheduleCompletionCancelled() {
  if (session_completed_) return;
  session_completed_ = true;
  if (session_alive_) {
    *session_alive_ = false;
  }
  extraction_in_flight_ = false;

  deferred_completion_ = DeferredCompletion{};
  deferred_completion_.kind = DeferredCompletion::Kind::kCancelled;
  deferred_completion_.result = std::move(pending_result_);
  LogStep(L"sign_in_cancelled");

  PostDeferredClose();
}

void GoogleAuthWindow::ScheduleCompletionError(const std::string& code,
                                               const std::string& message) {
  if (session_completed_) return;
  session_completed_ = true;
  if (session_alive_) {
    *session_alive_ = false;
  }
  extraction_in_flight_ = false;

  deferred_completion_ = DeferredCompletion{};
  deferred_completion_.kind = DeferredCompletion::Kind::kError;
  deferred_completion_.error_code = code;
  deferred_completion_.error_message = message;
  deferred_completion_.result = std::move(pending_result_);
  LogStep(L"sign_in_error", Utf8ToWide(code));

  PostDeferredClose();
}

void GoogleAuthWindow::PostDeferredClose() {
  if (teardown_posted_) return;
  if (hwnd_ != nullptr && IsWindow(hwnd_)) {
    teardown_posted_ = true;
    if (PostMessageW(hwnd_, kMsgDeferredClose, 0, 0) != 0) {
      return;
    }
    teardown_posted_ = false;
  }
  // Fallback if window does not exist (e.g. CreateWindowExW failed).
  PerformDeferredTeardown();
}

void GoogleAuthWindow::PerformDeferredTeardown() {
  LogStep(L"deferred_close_start");
  auto completion = std::move(deferred_completion_);
  deferred_completion_ = DeferredCompletion{};

  CleanupWebViewResources();

  HWND window = hwnd_;
  if (window != nullptr && IsWindow(window)) {
    ShowWindow(window, SW_HIDE);
    DestroyWindow(window);
  }
  hwnd_ = nullptr;

  RestoreOwnerFocus();
  DispatchCompletion(std::move(completion));
}

void GoogleAuthWindow::DispatchCompletion(DeferredCompletion completion) {
  if (!completion.result) {
    return;
  }
  switch (completion.kind) {
    case DeferredCompletion::Kind::kSuccess: {
      flutter::EncodableMap payload;
      payload[flutter::EncodableValue("cookieHeader")] =
          flutter::EncodableValue(completion.cookie_header);
      payload[flutter::EncodableValue("authUser")] = flutter::EncodableValue(
          completion.auth_user.empty() ? std::string("0")
                                       : completion.auth_user);
      if (!completion.page_id.empty()) {
        payload[flutter::EncodableValue("pageId")] =
            flutter::EncodableValue(completion.page_id);
      }
      LogStep(L"result_sent", L"kind=success");
      completion.result->Success(flutter::EncodableValue(payload));
      break;
    }
    case DeferredCompletion::Kind::kError:
      LogStep(L"result_sent", L"kind=error");
      completion.result->Error(completion.error_code, completion.error_message);
      break;
    case DeferredCompletion::Kind::kCancelled:
    case DeferredCompletion::Kind::kNone:
      LogStep(L"result_sent", L"kind=cancelled");
      completion.result->Success();
      break;
  }
}

void GoogleAuthWindow::CleanupWebViewResources() {
  if (session_alive_) {
    *session_alive_ = false;
  }
  extraction_in_flight_ = false;
  if (hwnd_ != nullptr && IsWindow(hwnd_)) {
    KillTimer(hwnd_, kExtractionTimerId);
  }
  if (webview_) {
    if (has_nav_start_token_) {
      webview_->remove_NavigationStarting(nav_start_token_);
      has_nav_start_token_ = false;
    }
    if (has_nav_token_) {
      webview_->remove_NavigationCompleted(nav_token_);
      has_nav_token_ = false;
    }
    if (has_src_token_) {
      webview_->remove_SourceChanged(src_token_);
      has_src_token_ = false;
    }
  }
  if (controller_) {
    controller_->put_IsVisible(FALSE);
    controller_->Close();
    controller_.Reset();
  }
  webview_.Reset();
  environment_.Reset();
}

void GoogleAuthWindow::RestoreOwnerFocus() {
  if (owner_hwnd_ != nullptr && IsWindow(owner_hwnd_)) {
    SetForegroundWindow(owner_hwnd_);
  }
}

void GoogleAuthWindow::Close() {
  session_completed_ = true;
  teardown_posted_ = true;
  auto completion = std::move(deferred_completion_);
  deferred_completion_ = DeferredCompletion{};
  if (!completion.result && pending_result_) {
    completion.kind = DeferredCompletion::Kind::kCancelled;
    completion.result = std::move(pending_result_);
  }

  CleanupWebViewResources();

  HWND window = hwnd_;
  if (window != nullptr && IsWindow(window)) {
    DestroyWindow(window);
  }
  hwnd_ = nullptr;

  DispatchCompletion(std::move(completion));
}

LRESULT CALLBACK GoogleAuthWindow::WndProc(HWND hwnd,
                                           UINT message,
                                           WPARAM wparam,
                                           LPARAM lparam) noexcept {
  GoogleAuthWindow* self = nullptr;
  if (message == WM_NCCREATE) {
    auto* cs = reinterpret_cast<CREATESTRUCTW*>(lparam);
    self = static_cast<GoogleAuthWindow*>(cs->lpCreateParams);
    SetWindowLongPtrW(hwnd, GWLP_USERDATA, reinterpret_cast<LONG_PTR>(self));
  } else {
    self = reinterpret_cast<GoogleAuthWindow*>(
        GetWindowLongPtrW(hwnd, GWLP_USERDATA));
  }

  if (self != nullptr) {
    return self->HandleMessage(hwnd, message, wparam, lparam);
  }
  return DefWindowProcW(hwnd, message, wparam, lparam);
}

LRESULT GoogleAuthWindow::HandleMessage(HWND hwnd,
                                        UINT message,
                                        WPARAM wparam,
                                        LPARAM lparam) noexcept {
  switch (message) {
    case WM_SIZE:
      ResizeWebView();
      return 0;
    case WM_TIMER:
      if (wparam == kExtractionTimerId) {
        KillTimer(hwnd, kExtractionTimerId);
        if (!session_completed_ && !extraction_in_flight_ &&
            !last_music_url_.empty()) {
          BeginSessionExtraction();
        }
        return 0;
      }
      break;
    case kMsgDeferredClose:
      PerformDeferredTeardown();
      return 0;
    case WM_CLOSE:
      // Hide immediately for snappy UX, then perform WebView2 + HWND teardown
      // via kMsgDeferredClose so in-flight COM callbacks unwind cleanly.
      // NEVER call PostQuitMessage(0) here!
      ShowWindow(hwnd, SW_HIDE);
      ScheduleCompletionCancelled();
      return 0;
    case WM_NCDESTROY: {
      SetWindowLongPtrW(hwnd, GWLP_USERDATA, 0);
      hwnd_ = nullptr;
      LogStep(L"popup_destroyed");
      // Safety net if destroyed externally without going through
      // PerformDeferredTeardown. NEVER call PostQuitMessage(0)!
      if (pending_result_) {
        DeferredCompletion fallback;
        fallback.kind = DeferredCompletion::Kind::kCancelled;
        fallback.result = std::move(pending_result_);
        CleanupWebViewResources();
        RestoreOwnerFocus();
        DispatchCompletion(std::move(fallback));
      }
      return 0;
    }
    default:
      break;
  }
  return DefWindowProcW(hwnd, message, wparam, lparam);
}
