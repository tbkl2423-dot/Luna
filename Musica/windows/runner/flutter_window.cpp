#include "flutter_window.h"

#include <commdlg.h>
#include <dwmapi.h>
#include <ole2.h>
#include <shellapi.h>
#include <shlobj.h>
#include <shobjidl.h>
#include <flutter/standard_method_codec.h>

#include <algorithm>
#include <array>
#include <atomic>
#include <cctype>
#include <cstring>
#include <cwctype>
#include <optional>
#include <string>
#include <vector>

#include "flutter/generated_plugin_registrant.h"

namespace {

// Inform Windows Explorer explicitly when entering or leaving borderless
// fullscreen so the taskbar (including auto-hide and Shell_TrayWnd z-order)
// restores immediately on F11 exit.
void NotifyTaskbarFullscreen(HWND hwnd, bool fullscreen) {
  ITaskbarList2* taskbar = nullptr;
  if (SUCCEEDED(::CoCreateInstance(CLSID_TaskbarList, nullptr,
                                   CLSCTX_INPROC_SERVER,
                                   IID_PPV_ARGS(&taskbar))) &&
      taskbar != nullptr) {
    if (SUCCEEDED(taskbar->HrInit())) {
      taskbar->MarkFullscreenWindow(hwnd, fullscreen ? TRUE : FALSE);
    }
    taskbar->Release();
  }
}

// Suppresses DWM maximize/restore stretch animations while toggling F11 so the
// Flutter swapchain transitions in a single atomic resize without bottom-strip
// corruption or double-blit flicker.
class ScopedDisableDwmTransitions {
 public:
  explicit ScopedDisableDwmTransitions(HWND hwnd) : hwnd_(hwnd) {
    const BOOL disable = TRUE;
    DwmSetWindowAttribute(hwnd_, DWMWA_TRANSITIONS_FORCEDISABLED, &disable,
                          sizeof(disable));
  }
  ~ScopedDisableDwmTransitions() {
    const BOOL disable = FALSE;
    DwmSetWindowAttribute(hwnd_, DWMWA_TRANSITIONS_FORCEDISABLED, &disable,
                          sizeof(disable));
  }

 private:
  HWND hwnd_;
};

void SyncChildBoundsIfNeeded(HWND parent, HWND child, const RECT& target) {
  if (!parent || !child) return;
  RECT current = {};
  if (GetWindowRect(child, &current)) {
    MapWindowPoints(HWND_DESKTOP, parent, reinterpret_cast<POINT*>(&current),
                    2);
    if (current.left == target.left && current.top == target.top &&
        current.right == target.right && current.bottom == target.bottom) {
      return;
    }
  }
  MoveWindow(child, target.left, target.top, target.right - target.left,
             target.bottom - target.top, TRUE);
}

std::string WideToUtf8(const std::wstring& wide) {
  if (wide.empty()) return {};
  const int utf8_len = ::WideCharToMultiByte(
      CP_UTF8, 0, wide.c_str(), static_cast<int>(wide.size()), nullptr, 0,
      nullptr, nullptr);
  if (utf8_len <= 0) return {};
  std::string out(static_cast<size_t>(utf8_len), '\0');
  ::WideCharToMultiByte(CP_UTF8, 0, wide.c_str(), static_cast<int>(wide.size()),
                        out.data(), utf8_len, nullptr, nullptr);
  return out;
}

std::wstring Utf8ToWide(const std::string& utf8) {
  if (utf8.empty()) return {};
  const int wide_len = ::MultiByteToWideChar(
      CP_UTF8, 0, utf8.c_str(), static_cast<int>(utf8.size()), nullptr, 0);
  if (wide_len <= 0) return {};
  std::wstring out(static_cast<size_t>(wide_len), L'\0');
  ::MultiByteToWideChar(CP_UTF8, 0, utf8.c_str(), static_cast<int>(utf8.size()),
                        out.data(), wide_len);
  return out;
}

bool IsSafeHttpsUrl(const std::string& url) {
  constexpr const char kPrefix[] = "https://";
  if (url.size() <= sizeof(kPrefix) - 1 || url.size() > 2048) return false;
  if (url.compare(0, sizeof(kPrefix) - 1, kPrefix) != 0) return false;
  for (unsigned char ch : url) {
    if (ch <= 0x20 || ch == 0x7F || ch == '"' || ch == '\'' || ch == '<' ||
        ch == '>') {
      return false;
    }
  }
  return true;
}

bool HasImageExtension(const std::wstring& path) {
  const size_t dot = path.find_last_of(L'.');
  if (dot == std::wstring::npos || dot + 1 >= path.size()) return false;
  std::wstring ext = path.substr(dot);
  std::transform(ext.begin(), ext.end(), ext.begin(),
                 [](wchar_t c) { return static_cast<wchar_t>(::towlower(c)); });
  return ext == L".png" || ext == L".jpg" || ext == L".jpeg" ||
         ext == L".jfif" || ext == L".webp" || ext == L".gif" ||
         ext == L".bmp" || ext == L".ico" || ext == L".tif" ||
         ext == L".tiff";
}

std::wstring ExtractFileExtensionLower(const std::wstring& path) {
  const size_t dot = path.find_last_of(L'.');
  if (dot == std::wstring::npos || dot + 1 >= path.size()) return {};
  std::wstring ext = path.substr(dot);
  std::transform(ext.begin(), ext.end(), ext.begin(),
                 [](wchar_t c) { return static_cast<wchar_t>(::towlower(c)); });
  return ext;
}

DWORD ChooseDropEffect(DWORD allowed) {
  if (allowed & DROPEFFECT_COPY) return DROPEFFECT_COPY;
  if (allowed & DROPEFFECT_LINK) return DROPEFFECT_LINK;
  if (allowed & DROPEFFECT_MOVE) return DROPEFFECT_MOVE;
  return DROPEFFECT_NONE;
}

std::wstring WriteBytesToDropTempFile(const uint8_t* data,
                                      size_t size,
                                      const std::wstring& ext) {
  constexpr size_t kMaxDropBytes = 32 * 1024 * 1024;
  if (!data || size == 0 || size > kMaxDropBytes) return {};

  wchar_t temp_root[MAX_PATH] = {};
  const DWORD root_len = ::GetTempPathW(MAX_PATH, temp_root);
  if (root_len == 0 || root_len >= MAX_PATH) return {};

  std::wstring dir = std::wstring(temp_root) + L"sona_drop_cache";
  ::CreateDirectoryW(dir.c_str(), nullptr);

  static std::atomic<uint64_t> counter{0};
  const uint64_t seq = ++counter;
  const std::wstring file_path =
      dir + L"\\drop_" + std::to_wstring(::GetCurrentProcessId()) + L"_" +
      std::to_wstring(::GetTickCount64()) + L"_" + std::to_wstring(seq) + ext;

  HANDLE handle = ::CreateFileW(file_path.c_str(), GENERIC_WRITE, 0, nullptr,
                                CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
  if (handle == INVALID_HANDLE_VALUE) return {};

  size_t remaining = size;
  const uint8_t* cursor = data;
  bool ok = true;
  while (remaining > 0) {
    const DWORD chunk = static_cast<DWORD>(
        std::min<size_t>(remaining, 1024 * 1024));
    DWORD written = 0;
    if (!::WriteFile(handle, cursor, chunk, &written, nullptr) ||
        written != chunk) {
      ok = false;
      break;
    }
    cursor += written;
    remaining -= written;
  }
  ::CloseHandle(handle);
  if (!ok) {
    ::DeleteFileW(file_path.c_str());
    return {};
  }
  return file_path;
}

int HexDigitValue(char ch) {
  if (ch >= '0' && ch <= '9') return ch - '0';
  if (ch >= 'a' && ch <= 'f') return ch - 'a' + 10;
  if (ch >= 'A' && ch <= 'F') return ch - 'A' + 10;
  return -1;
}

std::string PercentDecodeUtf8(const std::string& input) {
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

std::wstring DecodeFileUriToWidePath(const std::string& uri) {
  constexpr const char kPrefix[] = "file://";
  if (uri.size() <= sizeof(kPrefix) - 1) return {};
  std::string lower_prefix = uri.substr(0, sizeof(kPrefix) - 1);
  std::transform(lower_prefix.begin(), lower_prefix.end(), lower_prefix.begin(),
                 [](unsigned char c) {
                   return static_cast<char>(std::tolower(c));
                 });
  if (lower_prefix != kPrefix) return {};

  std::string rest = uri.substr(sizeof(kPrefix) - 1);
  if (rest.rfind("localhost/", 0) == 0) {
    rest = rest.substr(9);
  }
  if (rest.size() >= 3 && rest[0] == '/' &&
      std::isalpha(static_cast<unsigned char>(rest[1])) && rest[2] == ':') {
    rest = rest.substr(1);
  }
  std::string decoded = PercentDecodeUtf8(rest);
  for (char& ch : decoded) {
    if (ch == '/') ch = '\\';
  }
  return Utf8ToWide(decoded);
}

std::string UnescapeBasicHtmlEntities(std::string value) {
  size_t pos = 0;
  while ((pos = value.find("&amp;", pos)) != std::string::npos) {
    value.replace(pos, 5, "&");
    pos += 1;
  }
  return value;
}

bool IsSafeDataImageUri(const std::string& uri) {
  constexpr const char kPrefix[] = "data:image/";
  constexpr size_t kMaxDataUriBytes = 8 * 1024 * 1024;
  if (uri.size() <= sizeof(kPrefix) - 1 || uri.size() > kMaxDataUriBytes) {
    return false;
  }
  if (uri.compare(0, sizeof(kPrefix) - 1, kPrefix) != 0) return false;
  const size_t marker = uri.find(";base64,");
  return marker != std::string::npos && marker + 8 < uri.size();
}

std::string ExtractImgSrcFromHtml(const std::string& html) {
  std::string lower = html;
  std::transform(lower.begin(), lower.end(), lower.begin(),
                 [](unsigned char c) {
                   return static_cast<char>(std::tolower(c));
                 });
  size_t pos = 0;
  while ((pos = lower.find("<img", pos)) != std::string::npos) {
    const size_t tag_end = lower.find('>', pos);
    if (tag_end == std::string::npos) break;
    size_t src_pos = lower.find("src=", pos);
    if (src_pos != std::string::npos && src_pos < tag_end) {
      size_t val_start = src_pos + 4;
      while (val_start < tag_end &&
             std::isspace(static_cast<unsigned char>(html[val_start]))) {
        ++val_start;
      }
      if (val_start < tag_end) {
        char quote = 0;
        if (html[val_start] == '"' || html[val_start] == '\'') {
          quote = html[val_start];
          ++val_start;
        }
        size_t val_end = val_start;
        while (val_end < tag_end) {
          const char ch = html[val_end];
          if (quote != 0 ? (ch == quote)
                         : std::isspace(static_cast<unsigned char>(ch))) {
            break;
          }
          ++val_end;
        }
        std::string candidate =
            UnescapeBasicHtmlEntities(html.substr(val_start, val_end - val_start));
        if (IsSafeHttpsUrl(candidate) || IsSafeDataImageUri(candidate)) {
          return candidate;
        }
      }
    }
    pos = tag_end + 1;
  }
  return {};
}

std::vector<std::wstring> ExtractDroppedWidePaths(IDataObject* data_object) {
  std::vector<std::wstring> paths;
  if (!data_object) return paths;

  FORMATETC fmt = {CF_HDROP, nullptr, DVASPECT_CONTENT, -1, TYMED_HGLOBAL};
  STGMEDIUM stg = {};
  if (FAILED(data_object->GetData(&fmt, &stg))) {
    return paths;
  }

  if (stg.tymed == TYMED_HGLOBAL && stg.hGlobal != nullptr) {
    HDROP hdrop = static_cast<HDROP>(::GlobalLock(stg.hGlobal));
    if (hdrop != nullptr) {
      const UINT count = ::DragQueryFileW(hdrop, 0xFFFFFFFF, nullptr, 0);
      paths.reserve(count);
      for (UINT i = 0; i < count; ++i) {
        const UINT len = ::DragQueryFileW(hdrop, i, nullptr, 0);
        if (len == 0) continue;
        std::wstring buf(static_cast<size_t>(len), L'\0');
        if (::DragQueryFileW(hdrop, i, buf.data(), len + 1) > 0) {
          paths.push_back(std::move(buf));
        }
      }
      ::GlobalUnlock(stg.hGlobal);
    }
  }
  ::ReleaseStgMedium(&stg);
  return paths;
}

std::vector<std::wstring> ExtractVirtualFileDrops(IDataObject* data_object,
                                                  bool materialize) {
  std::vector<std::wstring> out;
  if (!data_object) return out;

  static const CLIPFORMAT cf_fgd = static_cast<CLIPFORMAT>(
      ::RegisterClipboardFormatW(CFSTR_FILEDESCRIPTORW));
  static const CLIPFORMAT cf_fc = static_cast<CLIPFORMAT>(
      ::RegisterClipboardFormatW(CFSTR_FILECONTENTS));
  if (cf_fgd == 0 || cf_fc == 0) return out;

  FORMATETC fgd_fmt = {cf_fgd, nullptr, DVASPECT_CONTENT, -1, TYMED_HGLOBAL};
  STGMEDIUM fgd_stg = {};
  if (FAILED(data_object->GetData(&fgd_fmt, &fgd_stg))) {
    return out;
  }

  std::vector<std::pair<LONG, std::wstring>> candidates;
  if (fgd_stg.tymed == TYMED_HGLOBAL && fgd_stg.hGlobal != nullptr) {
    const auto* group =
        static_cast<const FILEGROUPDESCRIPTORW*>(::GlobalLock(fgd_stg.hGlobal));
    if (group != nullptr) {
      const UINT count = std::min<UINT>(group->cItems, 16);
      for (UINT i = 0; i < count; ++i) {
        std::wstring name(group->fgd[i].cFileName);
        if (HasImageExtension(name)) {
          candidates.emplace_back(static_cast<LONG>(i), std::move(name));
        }
      }
      ::GlobalUnlock(fgd_stg.hGlobal);
    }
  }
  ::ReleaseStgMedium(&fgd_stg);

  if (candidates.empty()) return out;
  if (!materialize) {
    for (const auto& entry : candidates) {
      out.push_back(entry.second);
    }
    return out;
  }

  constexpr size_t kMaxDropBytes = 32 * 1024 * 1024;
  for (const auto& [index, name] : candidates) {
    FORMATETC fc_fmt = {cf_fc, nullptr, DVASPECT_CONTENT, index,
                        TYMED_ISTREAM | TYMED_HGLOBAL};
    STGMEDIUM fc_stg = {};
    if (FAILED(data_object->GetData(&fc_fmt, &fc_stg))) continue;

    std::vector<uint8_t> bytes;
    if (fc_stg.tymed == TYMED_ISTREAM && fc_stg.pstm != nullptr) {
      std::array<uint8_t, 65536> buf = {};
      ULONG read_bytes = 0;
      while (SUCCEEDED(fc_stg.pstm->Read(
                 buf.data(), static_cast<ULONG>(buf.size()), &read_bytes)) &&
             read_bytes > 0) {
        if (bytes.size() + read_bytes > kMaxDropBytes) {
          bytes.clear();
          break;
        }
        bytes.insert(bytes.end(), buf.begin(), buf.begin() + read_bytes);
      }
    } else if (fc_stg.tymed == TYMED_HGLOBAL && fc_stg.hGlobal != nullptr) {
      const SIZE_T sz = ::GlobalSize(fc_stg.hGlobal);
      if (sz > 0 && sz <= kMaxDropBytes) {
        const auto* ptr =
            static_cast<const uint8_t*>(::GlobalLock(fc_stg.hGlobal));
        if (ptr != nullptr) {
          bytes.assign(ptr, ptr + sz);
          ::GlobalUnlock(fc_stg.hGlobal);
        }
      }
    }
    ::ReleaseStgMedium(&fc_stg);

    if (!bytes.empty()) {
      const std::wstring ext = ExtractFileExtensionLower(name);
      const std::wstring saved = WriteBytesToDropTempFile(
          bytes.data(), bytes.size(), ext.empty() ? L".png" : ext);
      if (!saved.empty()) {
        out.push_back(saved);
        break;
      }
    }
  }
  return out;
}

std::vector<std::wstring> ExtractRawImageDrops(IDataObject* data_object,
                                               bool materialize) {
  std::vector<std::wstring> out;
  if (!data_object) return out;

  static const CLIPFORMAT cf_gif =
      static_cast<CLIPFORMAT>(::RegisterClipboardFormatW(L"GIF"));
  static const CLIPFORMAT cf_png =
      static_cast<CLIPFORMAT>(::RegisterClipboardFormatW(L"PNG"));

  const std::array<std::pair<CLIPFORMAT, const wchar_t*>, 2> direct_formats = {{
      {cf_gif, L".gif"},
      {cf_png, L".png"},
  }};

  constexpr size_t kMaxDropBytes = 32 * 1024 * 1024;
  for (const auto& [cf, ext] : direct_formats) {
    if (cf == 0) continue;
    FORMATETC fmt = {cf, nullptr, DVASPECT_CONTENT, -1, TYMED_HGLOBAL};
    if (FAILED(data_object->QueryGetData(&fmt))) continue;
    if (!materialize) {
      out.push_back(std::wstring(L"clipboard") + ext);
      return out;
    }
    STGMEDIUM stg = {};
    if (SUCCEEDED(data_object->GetData(&fmt, &stg))) {
      if (stg.tymed == TYMED_HGLOBAL && stg.hGlobal != nullptr) {
        const SIZE_T sz = ::GlobalSize(stg.hGlobal);
        if (sz > 0 && sz <= kMaxDropBytes) {
          const auto* ptr =
              static_cast<const uint8_t*>(::GlobalLock(stg.hGlobal));
          if (ptr != nullptr) {
            const std::wstring saved =
                WriteBytesToDropTempFile(ptr, static_cast<size_t>(sz), ext);
            ::GlobalUnlock(stg.hGlobal);
            if (!saved.empty()) {
              ::ReleaseStgMedium(&stg);
              out.push_back(saved);
              return out;
            }
          }
        }
      }
      ::ReleaseStgMedium(&stg);
    }
  }

  FORMATETC dib_fmt = {CF_DIB, nullptr, DVASPECT_CONTENT, -1, TYMED_HGLOBAL};
  if (SUCCEEDED(data_object->QueryGetData(&dib_fmt))) {
    if (!materialize) {
      out.push_back(L"clipboard.bmp");
      return out;
    }
    STGMEDIUM stg = {};
    if (SUCCEEDED(data_object->GetData(&dib_fmt, &stg))) {
      if (stg.tymed == TYMED_HGLOBAL && stg.hGlobal != nullptr) {
        const SIZE_T sz = ::GlobalSize(stg.hGlobal);
        if (sz >= sizeof(BITMAPINFOHEADER) &&
            sz <= kMaxDropBytes - sizeof(BITMAPFILEHEADER)) {
          const auto* dib =
              static_cast<const uint8_t*>(::GlobalLock(stg.hGlobal));
          if (dib != nullptr) {
            BITMAPINFOHEADER bih = {};
            std::memcpy(&bih, dib, sizeof(bih));
            DWORD palette_bytes = 0;
            if (bih.biBitCount <= 8) {
              const DWORD colors =
                  bih.biClrUsed != 0 ? bih.biClrUsed : (1u << bih.biBitCount);
              palette_bytes = colors * sizeof(RGBQUAD);
            } else if (bih.biCompression == BI_BITFIELDS) {
              palette_bytes = 3 * sizeof(DWORD);
            }
            const DWORD header_size =
                bih.biSize >= sizeof(BITMAPINFOHEADER) ? bih.biSize
                                                       : sizeof(BITMAPINFOHEADER);
            BITMAPFILEHEADER bfh = {};
            bfh.bfType = 0x4D42;  // 'BM'
            bfh.bfSize = static_cast<DWORD>(sizeof(BITMAPFILEHEADER) + sz);
            bfh.bfOffBits =
                sizeof(BITMAPFILEHEADER) + header_size + palette_bytes;

            std::vector<uint8_t> bmp(sizeof(BITMAPFILEHEADER) + sz);
            std::memcpy(bmp.data(), &bfh, sizeof(bfh));
            std::memcpy(bmp.data() + sizeof(bfh), dib, sz);
            ::GlobalUnlock(stg.hGlobal);

            const std::wstring saved =
                WriteBytesToDropTempFile(bmp.data(), bmp.size(), L".bmp");
            if (!saved.empty()) {
              ::ReleaseStgMedium(&stg);
              out.push_back(saved);
              return out;
            }
          }
        }
      }
      ::ReleaseStgMedium(&stg);
    }
  }

  return out;
}

std::vector<std::wstring> ExtractDroppedUrlCandidates(IDataObject* data_object) {
  std::vector<std::wstring> out;
  if (!data_object) return out;

  // 1. Prefer <img src="https://..."> from HTML Format (browsers dragging linked images/GIFs).
  static const CLIPFORMAT cf_html =
      static_cast<CLIPFORMAT>(::RegisterClipboardFormatW(L"HTML Format"));
  if (cf_html != 0) {
    FORMATETC fmt = {cf_html, nullptr, DVASPECT_CONTENT, -1, TYMED_HGLOBAL};
    STGMEDIUM stg = {};
    if (SUCCEEDED(data_object->GetData(&fmt, &stg))) {
      if (stg.tymed == TYMED_HGLOBAL && stg.hGlobal != nullptr) {
        const SIZE_T sz = ::GlobalSize(stg.hGlobal);
        if (sz > 0 && sz <= 512 * 1024) {
          const auto* raw = static_cast<const char*>(::GlobalLock(stg.hGlobal));
          if (raw != nullptr) {
            const size_t len = strnlen(raw, sz);
            const std::string img_src =
                ExtractImgSrcFromHtml(std::string(raw, len));
            ::GlobalUnlock(stg.hGlobal);
            if (!img_src.empty()) {
              ::ReleaseStgMedium(&stg);
              out.push_back(Utf8ToWide(img_src));
              return out;
            }
          }
        }
      }
      ::ReleaseStgMedium(&stg);
    }
  }

  // 2. Fallback to UniformResourceLocatorW / CF_UNICODETEXT (direct image URLs or file:/// URIs).
  static const CLIPFORMAT cf_url_w = static_cast<CLIPFORMAT>(
      ::RegisterClipboardFormatW(L"UniformResourceLocatorW"));
  const std::array<CLIPFORMAT, 2> text_formats = {cf_url_w, CF_UNICODETEXT};
  for (const CLIPFORMAT cf : text_formats) {
    if (cf == 0) continue;
    FORMATETC fmt = {cf, nullptr, DVASPECT_CONTENT, -1, TYMED_HGLOBAL};
    STGMEDIUM stg = {};
    if (FAILED(data_object->GetData(&fmt, &stg))) continue;
    std::wstring text;
    if (stg.tymed == TYMED_HGLOBAL && stg.hGlobal != nullptr) {
      const SIZE_T sz = ::GlobalSize(stg.hGlobal);
      if (sz >= sizeof(wchar_t) && sz <= 16 * 1024) {
        const auto* raw =
            static_cast<const wchar_t*>(::GlobalLock(stg.hGlobal));
        if (raw != nullptr) {
          const size_t max_chars = sz / sizeof(wchar_t);
          const size_t len = wcsnlen(raw, max_chars);
          text.assign(raw, len);
          ::GlobalUnlock(stg.hGlobal);
        }
      }
    }
    ::ReleaseStgMedium(&stg);

    const size_t first = text.find_first_not_of(L" \t\r\n");
    if (first == std::wstring::npos) continue;
    const size_t last = text.find_last_not_of(L" \t\r\n");
    text = text.substr(first, last - first + 1);
    const std::string utf8 = WideToUtf8(text);
    if (utf8.rfind("file://", 0) == 0 || utf8.rfind("FILE://", 0) == 0) {
      const std::wstring local_path = DecodeFileUriToWidePath(utf8);
      if (!local_path.empty()) {
        out.push_back(local_path);
        return out;
      }
    }
    if (IsSafeHttpsUrl(utf8)) {
      out.push_back(text);
      return out;
    }
  }
  return out;
}

bool HasSupportedDropCandidate(const std::vector<std::wstring>& candidates) {
  for (const auto& item : candidates) {
    if (HasImageExtension(item)) return true;
    const std::string utf8 = WideToUtf8(item);
    if (IsSafeHttpsUrl(utf8) || IsSafeDataImageUri(utf8)) return true;
  }
  return false;
}

std::vector<std::wstring> ExtractAllDropCandidates(IDataObject* data_object,
                                                   bool materialize) {
  // 1. Standard Windows Explorer local file paths (CF_HDROP).
  auto paths = ExtractDroppedWidePaths(data_object);
  if (!paths.empty()) return paths;

  // 2. Virtual files from Windows Photos, ZIP archives, Phone Link, OneDrive, or browsers.
  auto virtual_files = ExtractVirtualFileDrops(data_object, materialize);
  if (!virtual_files.empty()) return virtual_files;

  // 3. Browser / Discord / web image & GIF URLs (HTML <img src> / URL / file://).
  auto urls = ExtractDroppedUrlCandidates(data_object);
  if (!urls.empty()) return urls;

  // 4. Raw image payloads (PNG / GIF / DIB from Snipping Tool or image editors).
  return ExtractRawImageDrops(data_object, materialize);
}

void AllowDragDropWindowMessages(HWND hwnd) {
  if (!hwnd) return;
  constexpr UINT kWmCopyGlobalData = 0x0049;
  ::ChangeWindowMessageFilterEx(hwnd, WM_DROPFILES, MSGFLT_ALLOW, nullptr);
  ::ChangeWindowMessageFilterEx(hwnd, WM_COPYDATA, MSGFLT_ALLOW, nullptr);
  ::ChangeWindowMessageFilterEx(hwnd, kWmCopyGlobalData, MSGFLT_ALLOW, nullptr);
}

}  // namespace

class WindowFileDropTarget final : public IDropTarget {
 public:
  WindowFileDropTarget(
      HWND view_hwnd,
      flutter::MethodChannel<flutter::EncodableValue>* channel)
      : view_hwnd_(view_hwnd), channel_(channel) {}

  void SetEnabled(bool enabled) {
    enabled_ = enabled;
    if (!enabled_) {
      drag_active_ = false;
      drag_has_supported_ = false;
    }
  }

  void Detach() {
    enabled_ = false;
    drag_active_ = false;
    drag_has_supported_ = false;
    channel_ = nullptr;
    view_hwnd_ = nullptr;
  }

  // IUnknown:
  HRESULT STDMETHODCALLTYPE QueryInterface(REFIID riid,
                                           void** ppv_object) override {
    if (!ppv_object) return E_POINTER;
    if (riid == IID_IUnknown || riid == IID_IDropTarget) {
      *ppv_object = static_cast<IDropTarget*>(this);
      AddRef();
      return S_OK;
    }
    *ppv_object = nullptr;
    return E_NOINTERFACE;
  }

  ULONG STDMETHODCALLTYPE AddRef() override {
    return static_cast<ULONG>(++ref_count_);
  }

  ULONG STDMETHODCALLTYPE Release() override {
    const ULONG next = static_cast<ULONG>(--ref_count_);
    if (next == 0) {
      delete this;
    }
    return next;
  }

  // IDropTarget:
  HRESULT STDMETHODCALLTYPE DragEnter(IDataObject* data_object,
                                      DWORD /*key_state*/,
                                      POINTL pt,
                                      DWORD* effect) override {
    if (!effect) return E_INVALIDARG;
    const DWORD allowed = *effect;
    if (!enabled_ || !channel_ || !view_hwnd_) {
      drag_active_ = false;
      drag_has_supported_ = false;
      *effect = DROPEFFECT_NONE;
      return S_OK;
    }
    const auto candidates =
        ExtractAllDropCandidates(data_object, /*materialize=*/false);
    if (candidates.empty()) {
      drag_active_ = false;
      drag_has_supported_ = false;
      *effect = DROPEFFECT_NONE;
      return S_OK;
    }
    drag_active_ = true;
    drag_has_supported_ = HasSupportedDropCandidate(candidates);
    *effect =
        drag_has_supported_ ? ChooseDropEffect(allowed) : DROPEFFECT_NONE;
    last_update_tick_ = ::GetTickCount64();
    NotifyWithPaths("onFileDragEnter", pt, candidates);
    return S_OK;
  }

  HRESULT STDMETHODCALLTYPE DragOver(DWORD /*key_state*/,
                                     POINTL pt,
                                     DWORD* effect) override {
    if (!effect) return E_INVALIDARG;
    const DWORD allowed = *effect;
    if (!enabled_ || !drag_active_ || !channel_ || !view_hwnd_) {
      *effect = DROPEFFECT_NONE;
      return S_OK;
    }
    *effect =
        drag_has_supported_ ? ChooseDropEffect(allowed) : DROPEFFECT_NONE;
    const ULONGLONG now = ::GetTickCount64();
    if (now - last_update_tick_ >= 32) {
      last_update_tick_ = now;
      NotifyPoint("onFileDragUpdate", pt);
    }
    return S_OK;
  }

  HRESULT STDMETHODCALLTYPE DragLeave() override {
    drag_has_supported_ = false;
    if (drag_active_ && channel_) {
      drag_active_ = false;
      channel_->InvokeMethod("onFileDragLeave", nullptr);
    } else {
      drag_active_ = false;
    }
    return S_OK;
  }

  HRESULT STDMETHODCALLTYPE Drop(IDataObject* data_object,
                                 DWORD /*key_state*/,
                                 POINTL pt,
                                 DWORD* effect) override {
    if (!effect) return E_INVALIDARG;
    const DWORD allowed = *effect;
    drag_active_ = false;
    drag_has_supported_ = false;
    if (!enabled_ || !channel_ || !view_hwnd_) {
      *effect = DROPEFFECT_NONE;
      return S_OK;
    }
    const auto candidates =
        ExtractAllDropCandidates(data_object, /*materialize=*/true);
    if (candidates.empty()) {
      *effect = DROPEFFECT_NONE;
      return S_OK;
    }
    const bool has_supported = HasSupportedDropCandidate(candidates);
    *effect = has_supported ? ChooseDropEffect(allowed) : DROPEFFECT_NONE;
    NotifyWithPaths("onFileDrop", pt, candidates);
    return S_OK;
  }

 private:
  ~WindowFileDropTarget() = default;

  std::pair<double, double> ToLogicalPoint(POINTL pt) const {
    POINT client_pt = {pt.x, pt.y};
    if (view_hwnd_) {
      ::ScreenToClient(view_hwnd_, &client_pt);
    }
    UINT dpi = view_hwnd_ ? ::GetDpiForWindow(view_hwnd_) : 96;
    if (dpi == 0) dpi = 96;
    const double scale = static_cast<double>(dpi) / 96.0;
    return {static_cast<double>(client_pt.x) / scale,
            static_cast<double>(client_pt.y) / scale};
  }

  void NotifyPoint(const char* method, POINTL pt) {
    if (!channel_) return;
    const auto [lx, ly] = ToLogicalPoint(pt);
    flutter::EncodableMap args;
    args[flutter::EncodableValue("x")] = flutter::EncodableValue(lx);
    args[flutter::EncodableValue("y")] = flutter::EncodableValue(ly);
    channel_->InvokeMethod(
        method, std::make_unique<flutter::EncodableValue>(std::move(args)));
  }

  void NotifyWithPaths(const char* method,
                       POINTL pt,
                       const std::vector<std::wstring>& wide_paths) {
    if (!channel_) return;
    const auto [lx, ly] = ToLogicalPoint(pt);
    flutter::EncodableList encoded_paths;
    encoded_paths.reserve(wide_paths.size());
    for (const auto& p : wide_paths) {
      encoded_paths.push_back(flutter::EncodableValue(WideToUtf8(p)));
    }
    flutter::EncodableMap args;
    args[flutter::EncodableValue("x")] = flutter::EncodableValue(lx);
    args[flutter::EncodableValue("y")] = flutter::EncodableValue(ly);
    args[flutter::EncodableValue("paths")] =
        flutter::EncodableValue(std::move(encoded_paths));
    channel_->InvokeMethod(
        method, std::make_unique<flutter::EncodableValue>(std::move(args)));
  }

  std::atomic<ULONG> ref_count_{1};
  HWND view_hwnd_ = nullptr;
  flutter::MethodChannel<flutter::EncodableValue>* channel_ = nullptr;
  bool enabled_ = false;
  bool drag_active_ = false;
  bool drag_has_supported_ = false;
  ULONGLONG last_update_tick_ = 0;
};

FlutterWindow::FlutterWindow(const flutter::DartProject& project)
    : project_(project) {}

FlutterWindow::~FlutterWindow() {}

bool FlutterWindow::OnCreate() {
  if (!Win32Window::OnCreate()) {
    return false;
  }

  RECT frame = GetClientArea();

  // The size here must match the window dimensions to avoid unnecessary surface
  // creation / destruction in the startup path.
  flutter_controller_ = std::make_unique<flutter::FlutterViewController>(
      frame.right - frame.left, frame.bottom - frame.top, project_);
  // Ensure that basic setup of the controller was successful.
  if (!flutter_controller_->engine() || !flutter_controller_->view()) {
    return false;
  }
  RegisterPlugins(flutter_controller_->engine());
  SetupWindowChannel();
  SetupGoogleAuthChannel();
  SetupDiscordRpcChannel();
  SetupGlobalHotkeysChannel();
  SetChildContent(flutter_controller_->view()->GetNativeWindow());
  SetupFileDropTarget();

  flutter_controller_->engine()->SetNextFrameCallback([&]() {
    this->Show();
  });

  // Flutter can complete the first frame before the "show window" callback is
  // registered. The following call ensures a frame is pending to ensure the
  // window is shown. It is a no-op if the first frame hasn't completed yet.
  flutter_controller_->ForceRedraw();

  return true;
}

void FlutterWindow::SetupWindowChannel() {
  escritorio_channel_ =
      std::make_unique<flutter::MethodChannel<flutter::EncodableValue>>(
          flutter_controller_->engine()->messenger(), "luna/escritorio",
          &flutter::StandardMethodCodec::GetInstance());
  escritorio_channel_->SetMethodCallHandler(
      [this](const flutter::MethodCall<flutter::EncodableValue>& call,
             std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result) {
        if (call.method_name() == "encima") {
          const auto* si = std::get_if<bool>(call.arguments());
          PonEncima(si && *si);
          result->Success();
          return;
        }
        if (call.method_name() == "enfocar") {
          Enfoca();
          result->Success();
          return;
        }
        // [radio, izq, arriba, der, abajo, ...]; vacio = la ventana entera.
        std::vector<int32_t> z;
        if (const auto* corta = std::get_if<std::vector<int32_t>>(call.arguments())) {
          z = *corta;
        } else if (const auto* lista =
                       std::get_if<flutter::EncodableList>(call.arguments())) {
          for (const auto& v : *lista) {
            if (const auto* n = std::get_if<int32_t>(&v)) z.push_back(*n);
          }
        } else {
          result->NotImplemented();
          return;
        }
        HRGN region = nullptr;
        if (!z.empty()) {
          const UINT dpi = GetDpiForWindow(GetHandle());
          const auto px = [dpi](int32_t v) {
            return MulDiv(v, static_cast<int>(dpi), 96);
          };
          region = CreateRectRgn(0, 0, 0, 0);
          for (size_t i = 1; i + 3 < z.size(); i += 4) {
            HRGN parte = CreateRoundRectRgn(px(z[i]), px(z[i + 1]),
                                            px(z[i + 2]) + 1, px(z[i + 3]) + 1,
                                            px(z[0]) * 2, px(z[0]) * 2);
            CombineRgn(region, region, parte, RGN_OR);
            DeleteObject(parte);
          }
        }
        SetWindowRgn(GetHandle(), region, TRUE);
        result->Success();
      });
  meter_channel_ =
      std::make_unique<flutter::MethodChannel<flutter::EncodableValue>>(
          flutter_controller_->engine()->messenger(), "ytmusic_client/audio_meter",
          &flutter::StandardMethodCodec::GetInstance());
  meter_channel_->SetMethodCallHandler(
      [this](const flutter::MethodCall<flutter::EncodableValue>& call,
             std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result) {
        if (call.method_name() == "getAudioPeak") {
          double level = local_meter_.Read(GetCurrentProcessId());
          if (level < 0) {
            local_meter_.Stop();
            level = 0.0;
          }
          result->Success(flutter::EncodableValue(level));
        } else if (call.method_name() == "stopAudioMeter" ||
                   call.method_name() == "startAudioMeter") {
          local_meter_.Stop();
          result->Success();
        } else {
          result->NotImplemented();
        }
      });

  window_channel_ =
      std::make_unique<flutter::MethodChannel<flutter::EncodableValue>>(
          flutter_controller_->engine()->messenger(), "ytmusic_client/window",
          &flutter::StandardMethodCodec::GetInstance());

  window_channel_->SetMethodCallHandler(
      [this](const flutter::MethodCall<flutter::EncodableValue>& call,
             std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>>
                 result) {
        if (call.method_name() == "toggleFullscreen") {
          SetFullscreen(!is_fullscreen_);
          result->Success(flutter::EncodableValue(is_fullscreen_));
        } else if (call.method_name() == "setFullscreen") {
          const auto* value = std::get_if<bool>(call.arguments());
          if (!value) {
            result->Error("INVALID_ARGS", "Expected bool argument");
            return;
          }
          SetFullscreen(*value);
          result->Success(flutter::EncodableValue(is_fullscreen_));
        } else if (call.method_name() == "isFullscreen") {
          result->Success(flutter::EncodableValue(is_fullscreen_));
        } else if (call.method_name() == "pickImageFile") {
          auto picked = PickImageFile();
          if (picked.has_value()) {
            result->Success(flutter::EncodableValue(*picked));
          } else {
            result->Success();
          }
        } else if (call.method_name() == "setFileDropEnabled") {
          const auto* enabled = std::get_if<bool>(call.arguments());
          const bool active = enabled != nullptr && *enabled;
          if (drop_target_ != nullptr) {
            drop_target_->SetEnabled(active);
          }
          if (frame_drop_target_ != nullptr) {
            frame_drop_target_->SetEnabled(active);
          }
          result->Success();
        } else if (call.method_name() == "openExternalUrl") {
          const auto* url = std::get_if<std::string>(call.arguments());
          if (!url || !IsSafeHttpsUrl(*url)) {
            result->Error("INVALID_URL", "Expected a valid https:// URL");
            return;
          }
          const std::wstring wide_url = Utf8ToWide(*url);
          const HINSTANCE launched =
              ::ShellExecuteW(GetHandle(), L"open", wide_url.c_str(), nullptr,
                              nullptr, SW_SHOWNORMAL);
          const bool ok = reinterpret_cast<INT_PTR>(launched) > 32;
          result->Success(flutter::EncodableValue(ok));
        } else {
          result->NotImplemented();
        }
      });
}

void FlutterWindow::SetupGoogleAuthChannel() {
  google_auth_window_ = std::make_unique<GoogleAuthWindow>();
  google_auth_channel_ =
      std::make_unique<flutter::MethodChannel<flutter::EncodableValue>>(
          flutter_controller_->engine()->messenger(), "sona/google_auth",
          &flutter::StandardMethodCodec::GetInstance());

  google_auth_channel_->SetMethodCallHandler(
      [this](const flutter::MethodCall<flutter::EncodableValue>& call,
             std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>>
                 result) {
        if (call.method_name() == "signIn") {
          std::string title;
          if (const auto* args =
                  std::get_if<flutter::EncodableMap>(call.arguments())) {
            const auto it = args->find(flutter::EncodableValue("title"));
            if (it != args->end()) {
              if (const auto* str = std::get_if<std::string>(&it->second)) {
                title = *str;
              }
            }
          }
          google_auth_window_->Launch(GetHandle(), title, std::move(result));
        } else {
          result->NotImplemented();
        }
      });
}

void FlutterWindow::SetupDiscordRpcChannel() {
  discord_rpc_channel_ =
      std::make_unique<flutter::MethodChannel<flutter::EncodableValue>>(
          flutter_controller_->engine()->messenger(), "sona/discord_rpc",
          &flutter::StandardMethodCodec::GetInstance());

  discord_rpc_channel_->SetMethodCallHandler(
      [this](const flutter::MethodCall<flutter::EncodableValue>& call,
             std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>>
                 result) {
        auto read_string = [](const flutter::EncodableMap& map,
                              const char* key) -> std::string {
          const auto it = map.find(flutter::EncodableValue(key));
          if (it == map.end()) return {};
          const auto* str = std::get_if<std::string>(&it->second);
          return str ? *str : std::string{};
        };

        if (call.method_name() == "updateActivity") {
          const auto* args =
              std::get_if<flutter::EncodableMap>(call.arguments());
          if (!args) {
            result->Error("INVALID_ARGS", "Expected map arguments");
            return;
          }
          const std::string client_id = read_string(*args, "clientId");
          const std::string payload = read_string(*args, "payloadJson");
          if (!client_id.empty() && !payload.empty()) {
            discord_ipc_.UpdateActivity(client_id, payload);
          }
          result->Success();
        } else if (call.method_name() == "clearActivity") {
          const auto* args =
              std::get_if<flutter::EncodableMap>(call.arguments());
          if (args) {
            discord_ipc_.ClearActivity(read_string(*args, "clientId"),
                                       read_string(*args, "payloadJson"));
          } else {
            discord_ipc_.ClearActivity("", "");
          }
          result->Success();
        } else if (call.method_name() == "disconnect") {
          discord_ipc_.Disconnect();
          result->Success();
        } else if (call.method_name() == "isConnected") {
          result->Success(flutter::EncodableValue(discord_ipc_.IsConnected()));
        } else {
          result->NotImplemented();
        }
      });
}

void FlutterWindow::SetupGlobalHotkeysChannel() {
  global_hotkeys_channel_ =
      std::make_unique<flutter::MethodChannel<flutter::EncodableValue>>(
          flutter_controller_->engine()->messenger(), "sona/global_hotkeys",
          &flutter::StandardMethodCodec::GetInstance());

  global_hotkeys_channel_->SetMethodCallHandler(
      [this](const flutter::MethodCall<flutter::EncodableValue>& call,
             std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>>
                 result) {
        if (call.method_name() == "setBindings") {
          const auto* args =
              std::get_if<flutter::EncodableMap>(call.arguments());
          if (!args) {
            result->Error("INVALID_ARGS", "Expected map arguments");
            return;
          }

          bool enabled = false;
          const auto enabled_it = args->find(flutter::EncodableValue("enabled"));
          if (enabled_it != args->end()) {
            if (const auto* flag = std::get_if<bool>(&enabled_it->second)) {
              enabled = *flag;
            }
          }

          std::vector<GlobalHotkeySpec> specs;
          const auto list_it = args->find(flutter::EncodableValue("bindings"));
          if (list_it != args->end()) {
            if (const auto* raw_list =
                    std::get_if<flutter::EncodableList>(&list_it->second)) {
              specs.reserve(raw_list->size());
              for (const auto& entry : *raw_list) {
                const auto* map = std::get_if<flutter::EncodableMap>(&entry);
                if (!map) continue;
                GlobalHotkeySpec spec;
                auto read_int = [&](const char* key) -> int {
                  const auto it = map->find(flutter::EncodableValue(key));
                  if (it == map->end()) return 0;
                  if (const auto* v = std::get_if<int32_t>(&it->second)) {
                    return static_cast<int>(*v);
                  }
                  if (const auto* v64 = std::get_if<int64_t>(&it->second)) {
                    return static_cast<int>(*v64);
                  }
                  return 0;
                };
                const auto act_it = map->find(flutter::EncodableValue("action"));
                if (act_it != map->end()) {
                  if (const auto* s = std::get_if<std::string>(&act_it->second)) {
                    spec.action = *s;
                  }
                }
                spec.id = read_int("id");
                spec.modifiers = static_cast<UINT>(read_int("modifiers"));
                spec.vk_code = static_cast<UINT>(read_int("vk"));
                if (spec.id > 0 && spec.vk_code != 0 && !spec.action.empty()) {
                  specs.push_back(std::move(spec));
                }
              }
            }
          }

          const auto failed =
              global_hotkeys_.SetBindings(GetHandle(), enabled, specs);
          flutter::EncodableList failed_list;
          failed_list.reserve(failed.size());
          for (const auto& action : failed) {
            failed_list.push_back(flutter::EncodableValue(action));
          }
          flutter::EncodableMap response;
          response[flutter::EncodableValue("failedActions")] =
              flutter::EncodableValue(std::move(failed_list));
          result->Success(flutter::EncodableValue(std::move(response)));
        } else if (call.method_name() == "unregisterAll") {
          global_hotkeys_.UnregisterAll();
          result->Success();
        } else if (call.method_name() == "toggleWindowVisibility") {
          HWND hwnd = GetHandle();
          bool visible_after = true;
          if (hwnd != nullptr) {
            if (::IsWindowVisible(hwnd) && !::IsIconic(hwnd)) {
              ::ShowWindow(hwnd, SW_HIDE);
              visible_after = false;
            } else {
              if (::IsIconic(hwnd)) {
                ::ShowWindow(hwnd, SW_RESTORE);
              } else {
                ::ShowWindow(hwnd, SW_SHOW);
              }
              ::BringWindowToTop(hwnd);
              ::SetForegroundWindow(hwnd);
              visible_after = true;
            }
          }
          result->Success(flutter::EncodableValue(visible_after));
        } else {
          result->NotImplemented();
        }
      });
}

void FlutterWindow::SetupFileDropTarget() {
  if (!flutter_controller_ || !flutter_controller_->view() || !window_channel_) {
    return;
  }
  HWND view_hwnd = flutter_controller_->view()->GetNativeWindow();
  HWND frame_hwnd = GetHandle();
  if (!view_hwnd) return;

  AllowDragDropWindowMessages(view_hwnd);
  AllowDragDropWindowMessages(frame_hwnd);

  auto register_on = [&](HWND target_hwnd, WindowFileDropTarget*& slot,
                         HWND& hwnd_slot) {
    if (!target_hwnd) return;
    slot = new WindowFileDropTarget(view_hwnd, window_channel_.get());
    HRESULT hr = ::RegisterDragDrop(target_hwnd, slot);
    if (hr == DRAGDROP_E_ALREADYREGISTERED) {
      ::RevokeDragDrop(target_hwnd);
      hr = ::RegisterDragDrop(target_hwnd, slot);
    }
    if (SUCCEEDED(hr)) {
      hwnd_slot = target_hwnd;
    } else {
      slot->Detach();
      slot->Release();
      slot = nullptr;
    }
  };

  register_on(view_hwnd, drop_target_, drop_target_hwnd_);
  if (frame_hwnd != nullptr && frame_hwnd != view_hwnd) {
    register_on(frame_hwnd, frame_drop_target_, frame_drop_target_hwnd_);
  }
}

void FlutterWindow::TeardownFileDropTarget() {
  if (frame_drop_target_hwnd_ != nullptr) {
    ::RevokeDragDrop(frame_drop_target_hwnd_);
    frame_drop_target_hwnd_ = nullptr;
  }
  if (frame_drop_target_ != nullptr) {
    frame_drop_target_->Detach();
    frame_drop_target_->Release();
    frame_drop_target_ = nullptr;
  }
  if (drop_target_hwnd_ != nullptr) {
    ::RevokeDragDrop(drop_target_hwnd_);
    drop_target_hwnd_ = nullptr;
  }
  if (drop_target_ != nullptr) {
    drop_target_->Detach();
    drop_target_->Release();
    drop_target_ = nullptr;
  }
}

void FlutterWindow::SetFullscreen(bool fullscreen) {
  HWND hwnd = GetHandle();
  if (!hwnd || is_fullscreen_ == fullscreen) {
    return;
  }

  ScopedDisableDwmTransitions no_dwm_transitions(hwnd);

  if (fullscreen) {
    saved_window_placement_.length = sizeof(WINDOWPLACEMENT);
    GetWindowPlacement(hwnd, &saved_window_placement_);
    saved_was_maximized_ =
        (IsZoomed(hwnd) != FALSE) ||
        (saved_window_placement_.showCmd == SW_SHOWMAXIMIZED);
    saved_style_ = GetWindowLongPtr(hwnd, GWL_STYLE);
    saved_ex_style_ = GetWindowLongPtr(hwnd, GWL_EXSTYLE);

    MONITORINFO mi = {sizeof(MONITORINFO)};
    if (GetMonitorInfo(MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST),
                       &mi)) {
      const LONG_PTR fullscreen_style =
          (saved_style_ & ~(WS_CAPTION | WS_THICKFRAME | WS_MINIMIZEBOX |
                            WS_MAXIMIZEBOX | WS_SYSMENU | WS_MAXIMIZE)) |
          WS_POPUP;
      const LONG_PTR fullscreen_ex_style =
          saved_ex_style_ & ~(WS_EX_DLGMODALFRAME | WS_EX_WINDOWEDGE |
                              WS_EX_CLIENTEDGE | WS_EX_STATICEDGE);

      SetWindowLongPtr(hwnd, GWL_STYLE, fullscreen_style);
      SetWindowLongPtr(hwnd, GWL_EXSTYLE, fullscreen_ex_style);

      const int width = mi.rcMonitor.right - mi.rcMonitor.left;
      const int height = mi.rcMonitor.bottom - mi.rcMonitor.top;
      SetWindowPos(hwnd, HWND_TOP, mi.rcMonitor.left, mi.rcMonitor.top, width,
                   height,
                   SWP_NOOWNERZORDER | SWP_FRAMECHANGED | SWP_NOCOPYBITS |
                       SWP_SHOWWINDOW);
      NotifyTaskbarFullscreen(hwnd, true);

      if (flutter_controller_ && flutter_controller_->view()) {
        RECT full_rect = {0, 0, width, height};
        SyncChildBoundsIfNeeded(
            hwnd, flutter_controller_->view()->GetNativeWindow(), full_rect);
        flutter_controller_->ForceRedraw();
      }
      is_fullscreen_ = true;
    }
  } else {
    // Release Shell fullscreen suppression before geometry restore so Explorer
    // brings the taskbar back concurrently without a delayed bottom-strip pop.
    NotifyTaskbarFullscreen(hwnd, false);

    // Strip WS_MAXIMIZE before restoring styles so SetWindowPlacement performs
    // ONE single atomic maximize transition constrained to monitor.rcWork
    // via WM_GETMINMAXINFO (avoiding double swapchain resizes and bottom-bar
    // pixel smearing).
    const LONG_PTR restored_style = saved_style_ & ~WS_MAXIMIZE;
    SetWindowLongPtr(hwnd, GWL_STYLE, restored_style);
    SetWindowLongPtr(hwnd, GWL_EXSTYLE, saved_ex_style_);

    MONITORINFO mi = {sizeof(MONITORINFO)};
    const bool has_monitor =
        GetMonitorInfo(MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST),
                       &mi) != FALSE;

    if (saved_was_maximized_) {
      WINDOWPLACEMENT wp = saved_window_placement_;
      wp.length = sizeof(WINDOWPLACEMENT);
      wp.showCmd = SW_SHOWMAXIMIZED;
      if (has_monitor) {
        wp.ptMaxPosition = {mi.rcWork.left - mi.rcMonitor.left,
                            mi.rcWork.top - mi.rcMonitor.top};
      }
      SetWindowPlacement(hwnd, &wp);
      SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0,
                   SWP_NOMOVE | SWP_NOSIZE | SWP_NOOWNERZORDER |
                       SWP_FRAMECHANGED | SWP_NOCOPYBITS | SWP_SHOWWINDOW);

      // Defensive guard: only resize explicitly if Windows left the frame
      // covering full rcMonitor over a visible taskbar.
      if (has_monitor) {
        const RECT& work = mi.rcWork;
        const bool work_smaller_than_monitor =
            work.left != mi.rcMonitor.left || work.top != mi.rcMonitor.top ||
            work.right != mi.rcMonitor.right ||
            work.bottom != mi.rcMonitor.bottom;
        RECT actual = {};
        if (work_smaller_than_monitor && GetWindowRect(hwnd, &actual) &&
            actual.left <= mi.rcMonitor.left &&
            actual.top <= mi.rcMonitor.top &&
            actual.right >= mi.rcMonitor.right &&
            actual.bottom >= mi.rcMonitor.bottom) {
          SetWindowPos(hwnd, HWND_NOTOPMOST, work.left, work.top,
                       work.right - work.left, work.bottom - work.top,
                       SWP_NOOWNERZORDER | SWP_FRAMECHANGED | SWP_NOCOPYBITS |
                           SWP_SHOWWINDOW);
        }
      }
    } else {
      WINDOWPLACEMENT wp = saved_window_placement_;
      wp.length = sizeof(WINDOWPLACEMENT);
      if (wp.showCmd == SW_SHOWMAXIMIZED) {
        wp.showCmd = SW_SHOWNORMAL;
      }
      SetWindowPlacement(hwnd, &wp);
      SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0,
                   SWP_NOMOVE | SWP_NOSIZE | SWP_NOOWNERZORDER |
                       SWP_FRAMECHANGED | SWP_NOCOPYBITS | SWP_SHOWWINDOW);
    }

    NotifyTaskbarFullscreen(hwnd, false);

    if (flutter_controller_ && flutter_controller_->view()) {
      RECT rect = GetClientArea();
      SyncChildBoundsIfNeeded(
          hwnd, flutter_controller_->view()->GetNativeWindow(), rect);
      flutter_controller_->ForceRedraw();
    }
    RedrawWindow(hwnd, nullptr, nullptr,
                 RDW_INVALIDATE | RDW_UPDATENOW | RDW_FRAME);
    is_fullscreen_ = false;
  }
}

std::optional<std::string> FlutterWindow::PickImageFile() {
  std::array<wchar_t, 4096> file_buffer = {};
  OPENFILENAMEW ofn = {};
  ofn.lStructSize = sizeof(OPENFILENAMEW);
  ofn.hwndOwner = GetHandle();
  ofn.lpstrFilter =
      L"Image & GIF Files (*.png;*.jpg;*.jpeg;*.jfif;*.webp;*.gif;*.bmp)\0"
      L"*.png;*.jpg;*.jpeg;*.jfif;*.webp;*.gif;*.bmp\0"
      L"All Files (*.*)\0*.*\0\0";
  ofn.lpstrFile = file_buffer.data();
  ofn.nMaxFile = static_cast<DWORD>(file_buffer.size());
  ofn.Flags = OFN_PATHMUSTEXIST | OFN_FILEMUSTEXIST | OFN_NOCHANGEDIR;

  if (!GetOpenFileNameW(&ofn)) {
    return std::nullopt;
  }

  const int utf8_len = WideCharToMultiByte(
      CP_UTF8, 0, file_buffer.data(), -1, nullptr, 0, nullptr, nullptr);
  if (utf8_len <= 1) {
    return std::nullopt;
  }

  std::string utf8_path(static_cast<size_t>(utf8_len - 1), '\0');
  WideCharToMultiByte(CP_UTF8, 0, file_buffer.data(), -1, utf8_path.data(),
                      utf8_len, nullptr, nullptr);
  return utf8_path;
}

void FlutterWindow::OnDestroy() {
  TeardownFileDropTarget();
  global_hotkeys_.UnregisterAll();
  global_hotkeys_channel_ = nullptr;
  discord_ipc_.Shutdown();
  discord_rpc_channel_ = nullptr;
  local_meter_.Stop();
  meter_channel_ = nullptr;
  if (google_auth_window_) {
    google_auth_window_->Close();
    google_auth_window_ = nullptr;
  }
  google_auth_channel_ = nullptr;
  window_channel_ = nullptr;
  escritorio_channel_ = nullptr;
  if (flutter_controller_) {
    flutter_controller_ = nullptr;
  }

  Win32Window::OnDestroy();
}

LRESULT
FlutterWindow::MessageHandler(HWND hwnd, UINT const message,
                              WPARAM const wparam,
                              LPARAM const lparam) noexcept {
  // Give Flutter, including plugins, an opportunity to handle window messages.
  if (flutter_controller_) {
    std::optional<LRESULT> result =
        flutter_controller_->HandleTopLevelWindowProc(hwnd, message, wparam,
                                                      lparam);
    if (result) {
      return *result;
    }
  }

  switch (message) {
    case WM_HOTKEY: {
      const auto action = global_hotkeys_.ActionForId(static_cast<int>(wparam));
      if (action.has_value() && global_hotkeys_channel_) {
        global_hotkeys_channel_->InvokeMethod(
            "onHotkeyPressed",
            std::make_unique<flutter::EncodableValue>(*action));
        return 0;
      }
      break;
    }
    case WM_CLOSE:
      if (google_auth_window_) {
        google_auth_window_->Close();
        google_auth_window_ = nullptr;
      }
      // Drain queued WebView2/CoreMessaging STA teardown messages before
      // DestroyWindow + PostQuitMessage exit the message pump.
      for (int i = 0; i < 64; ++i) {
        MSG pending = {};
        if (!::PeekMessageW(&pending, nullptr, 0, 0, PM_REMOVE)) {
          break;
        }
        if (pending.message == WM_QUIT) {
          ::PostQuitMessage(static_cast<int>(pending.wParam));
          break;
        }
        ::TranslateMessage(&pending);
        ::DispatchMessageW(&pending);
      }
      break;
    case WM_FONTCHANGE:
      if (flutter_controller_ && flutter_controller_->engine()) {
        flutter_controller_->engine()->ReloadSystemFonts();
      }
      break;
  }

  return Win32Window::MessageHandler(hwnd, message, wparam, lparam);
}
