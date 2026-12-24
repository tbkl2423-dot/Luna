// Native, dependency-free rollback-safe patch updater for Sona (Windows x64).
//
// Invoked from a temporary copy (%TEMP%\sona_updater_<version>.exe) so it never
// holds open locks inside the Sona installation directory.
//
// Required CLI arguments:
//   --pid <sona_pid>
//   --install-dir <path>
//   --staging-dir <path>
//   --manifest <path>
//   --relaunch <exe_path>
//   --version <version>
//
// Optional CLI arguments:
//   --log-file <path>
//   --lock-timeout-ms <ms>
//   --pid-timeout-ms <ms>
//   --skip-registry
//   --no-relaunch

#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif

#include <windows.h>
#include <bcrypt.h>
#include <shellapi.h>

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <cwctype>
#include <map>
#include <set>
#include <string>
#include <vector>

namespace {

// ---------------------------------------------------------------------------
// RAII Win32 / CNG handle wrappers (compatible with _HAS_EXCEPTIONS=0)
// ---------------------------------------------------------------------------

struct ScopedHandle {
  HANDLE h = INVALID_HANDLE_VALUE;
  ScopedHandle() = default;
  explicit ScopedHandle(HANDLE handle) : h(handle) {}
  ~ScopedHandle() { Reset(); }
  ScopedHandle(const ScopedHandle&) = delete;
  ScopedHandle& operator=(const ScopedHandle&) = delete;
  void Reset(HANDLE next = INVALID_HANDLE_VALUE) {
    if (h != nullptr && h != INVALID_HANDLE_VALUE) {
      ::CloseHandle(h);
    }
    h = next;
  }
  bool Valid() const { return h != nullptr && h != INVALID_HANDLE_VALUE; }
};

struct ScopedFindHandle {
  HANDLE h = INVALID_HANDLE_VALUE;
  explicit ScopedFindHandle(HANDLE handle) : h(handle) {}
  ~ScopedFindHandle() {
    if (h != INVALID_HANDLE_VALUE) {
      ::FindClose(h);
    }
  }
  ScopedFindHandle(const ScopedFindHandle&) = delete;
  ScopedFindHandle& operator=(const ScopedFindHandle&) = delete;
};

struct ScopedRegKey {
  HKEY key = nullptr;
  ~ScopedRegKey() {
    if (key != nullptr) {
      ::RegCloseKey(key);
    }
  }
};

struct ScopedAlgHandle {
  BCRYPT_ALG_HANDLE h = nullptr;
  ~ScopedAlgHandle() {
    if (h != nullptr) {
      ::BCryptCloseAlgorithmProvider(h, 0);
    }
  }
};

struct ScopedHashHandle {
  BCRYPT_HASH_HANDLE h = nullptr;
  ~ScopedHashHandle() {
    if (h != nullptr) {
      ::BCryptDestroyHash(h);
    }
  }
};

// ---------------------------------------------------------------------------
// String & Path helpers
// ---------------------------------------------------------------------------

std::wstring Utf8ToWide(const std::string& utf8) {
  if (utf8.empty()) return {};
  const int needed = ::MultiByteToWideChar(
      CP_UTF8, MB_ERR_INVALID_CHARS, utf8.data(),
      static_cast<int>(utf8.size()), nullptr, 0);
  if (needed <= 0) return {};
  std::wstring out(static_cast<size_t>(needed), L'\0');
  ::MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, utf8.data(),
                        static_cast<int>(utf8.size()), out.data(), needed);
  return out;
}

std::string WideToUtf8(const std::wstring& wide) {
  if (wide.empty()) return {};
  const int needed = ::WideCharToMultiByte(
      CP_UTF8, 0, wide.data(), static_cast<int>(wide.size()), nullptr, 0,
      nullptr, nullptr);
  if (needed <= 0) return {};
  std::string out(static_cast<size_t>(needed), '\0');
  ::WideCharToMultiByte(CP_UTF8, 0, wide.data(), static_cast<int>(wide.size()),
                        out.data(), needed, nullptr, nullptr);
  return out;
}

std::wstring ToLowerWide(const std::wstring& input) {
  std::wstring out = input;
  for (wchar_t& ch : out) {
    ch = static_cast<wchar_t>(::towlower(ch));
  }
  return out;
}

std::string ToLowerAscii(const std::string& input) {
  std::string out = input;
  for (char& ch : out) {
    if (ch >= 'A' && ch <= 'Z') {
      ch = static_cast<char>(ch - 'A' + 'a');
    }
  }
  return out;
}

bool StartsWithIgnoreCase(const std::wstring& value,
                          const std::wstring& prefix) {
  if (value.size() < prefix.size()) return false;
  for (size_t i = 0; i < prefix.size(); ++i) {
    if (::towlower(value[i]) != ::towlower(prefix[i])) return false;
  }
  return true;
}

bool EqualsIgnoreCase(const std::wstring& a, const std::wstring& b) {
  if (a.size() != b.size()) return false;
  for (size_t i = 0; i < a.size(); ++i) {
    if (::towlower(a[i]) != ::towlower(b[i])) return false;
  }
  return true;
}

std::wstring TrimTrailingSlashes(const std::wstring& path) {
  std::wstring out = path;
  for (wchar_t& ch : out) {
    if (ch == L'/') ch = L'\\';
  }
  while (out.size() > 3 && out.back() == L'\\') {
    out.pop_back();
  }
  return out;
}

std::wstring JoinPath(const std::wstring& base, const std::wstring& rel) {
  if (base.empty()) return rel;
  if (rel.empty()) return base;
  std::wstring left = TrimTrailingSlashes(base);
  std::wstring right = rel;
  for (wchar_t& ch : right) {
    if (ch == L'/') ch = L'\\';
  }
  while (!right.empty() && right.front() == L'\\') {
    right.erase(right.begin());
  }
  if (!left.empty() && left.back() == L'\\') {
    return left + right;
  }
  return left + L"\\" + right;
}

std::wstring ParentDirectory(const std::wstring& path) {
  const size_t pos = path.find_last_of(L"\\/");
  if (pos == std::wstring::npos) return {};
  if (pos == 2 && path.size() >= 3 && path[1] == L':') {
    return path.substr(0, 3);
  }
  return path.substr(0, pos);
}

std::wstring FullPathOf(const std::wstring& raw) {
  if (raw.empty()) return {};
  const DWORD needed = ::GetFullPathNameW(raw.c_str(), 0, nullptr, nullptr);
  if (needed == 0) return TrimTrailingSlashes(raw);
  std::wstring buf(static_cast<size_t>(needed), L'\0');
  const DWORD written =
      ::GetFullPathNameW(raw.c_str(), needed, buf.data(), nullptr);
  if (written == 0) return TrimTrailingSlashes(raw);
  buf.resize(static_cast<size_t>(written));
  return TrimTrailingSlashes(buf);
}

bool ValidateAndNormalizeRelativePath(const std::wstring& raw,
                                      std::wstring* out_backslash,
                                      std::string* out_slash) {
  if (raw.empty()) return false;
  if (raw.front() == L'/' || raw.front() == L'\\') return false;
  if (raw.find(L':') != std::wstring::npos) return false;

  std::wstring normalized;
  normalized.reserve(raw.size());
  size_t start = 0;
  while (start <= raw.size()) {
    size_t end = raw.find_first_of(L"\\/", start);
    if (end == std::wstring::npos) end = raw.size();
    const std::wstring seg = raw.substr(start, end - start);
    if (seg.empty() || seg == L"." || seg == L"..") return false;
    if (seg.back() == L'.' || seg.back() == L' ') return false;
    for (wchar_t ch : seg) {
      if (ch < 0x20 || ch == L'<' || ch == L'>' || ch == L'"' || ch == L'|' ||
          ch == L'?' || ch == L'*' || ch == L':') {
        return false;
      }
    }
    if (!normalized.empty()) normalized.push_back(L'\\');
    normalized.append(seg);
    if (end == raw.size()) break;
    start = end + 1;
  }
  if (normalized.empty()) return false;
  if (out_backslash) *out_backslash = normalized;
  if (out_slash) {
    std::string utf8 = WideToUtf8(normalized);
    for (char& ch : utf8) {
      if (ch == '\\') ch = '/';
    }
    *out_slash = utf8;
  }
  return true;
}

bool IsHexSha256(const std::string& s) {
  if (s.size() != 64) return false;
  for (char ch : s) {
    const bool ok = (ch >= '0' && ch <= '9') || (ch >= 'a' && ch <= 'f') ||
                    (ch >= 'A' && ch <= 'F');
    if (!ok) return false;
  }
  return true;
}

// ---------------------------------------------------------------------------
// File system utilities
// ---------------------------------------------------------------------------

bool PathExists(const std::wstring& path) {
  return ::GetFileAttributesW(path.c_str()) != INVALID_FILE_ATTRIBUTES;
}

bool IsDirectory(const std::wstring& path) {
  const DWORD attrs = ::GetFileAttributesW(path.c_str());
  return attrs != INVALID_FILE_ATTRIBUTES &&
         (attrs & FILE_ATTRIBUTE_DIRECTORY) != 0;
}

bool IsFile(const std::wstring& path) {
  const DWORD attrs = ::GetFileAttributesW(path.c_str());
  return attrs != INVALID_FILE_ATTRIBUTES &&
         (attrs & FILE_ATTRIBUTE_DIRECTORY) == 0;
}

bool HasReparsePointInChain(const std::wstring& path) {
  std::wstring current = FullPathOf(path);
  while (!current.empty()) {
    const DWORD attrs = ::GetFileAttributesW(current.c_str());
    if (attrs != INVALID_FILE_ATTRIBUTES &&
        (attrs & FILE_ATTRIBUTE_REPARSE_POINT) != 0) {
      return true;
    }
    const std::wstring parent = ParentDirectory(current);
    if (parent.empty() || parent == current) break;
    current = parent;
  }
  return false;
}

bool EnsureDirectoriesExist(const std::wstring& dir) {
  if (dir.empty()) return false;
  const std::wstring clean = TrimTrailingSlashes(dir);
  if (IsDirectory(clean)) return true;

  const std::wstring parent = ParentDirectory(clean);
  if (!parent.empty() && parent != clean) {
    if (!EnsureDirectoriesExist(parent)) return false;
  }
  if (::CreateDirectoryW(clean.c_str(), nullptr)) {
    return true;
  }
  const DWORD err = ::GetLastError();
  return err == ERROR_ALREADY_EXISTS && IsDirectory(clean);
}

bool EnsureParentDirs(const std::wstring& file_path) {
  const std::wstring parent = ParentDirectory(file_path);
  if (parent.empty()) return true;
  return EnsureDirectoriesExist(parent);
}

bool IsTransientLockError(DWORD err) {
  return err == ERROR_SHARING_VIOLATION || err == ERROR_LOCK_VIOLATION ||
         err == ERROR_ACCESS_DENIED || err == ERROR_USER_MAPPED_FILE;
}

bool MoveWithRetry(const std::wstring& src, const std::wstring& dst,
                   DWORD timeout_ms, DWORD* out_err) {
  const ULONGLONG start = ::GetTickCount64();
  while (true) {
    if (::MoveFileExW(src.c_str(), dst.c_str(), MOVEFILE_REPLACE_EXISTING)) {
      if (out_err) *out_err = ERROR_SUCCESS;
      return true;
    }
    const DWORD err = ::GetLastError();
    if (!IsTransientLockError(err) ||
        (::GetTickCount64() - start) >= timeout_ms) {
      if (out_err) *out_err = err;
      return false;
    }
    ::Sleep(150);
  }
}

bool CopyWithRetry(const std::wstring& src, const std::wstring& dst,
                   DWORD timeout_ms, DWORD* out_err) {
  const ULONGLONG start = ::GetTickCount64();
  while (true) {
    if (::CopyFileW(src.c_str(), dst.c_str(), FALSE)) {
      if (out_err) *out_err = ERROR_SUCCESS;
      return true;
    }
    const DWORD err = ::GetLastError();
    if (!IsTransientLockError(err) ||
        (::GetTickCount64() - start) >= timeout_ms) {
      if (out_err) *out_err = err;
      return false;
    }
    ::Sleep(150);
  }
}

bool DeleteFileWithRetry(const std::wstring& path, DWORD timeout_ms,
                         DWORD* out_err) {
  if (!PathExists(path)) {
    if (out_err) *out_err = ERROR_SUCCESS;
    return true;
  }
  const ULONGLONG start = ::GetTickCount64();
  while (true) {
    ::SetFileAttributesW(path.c_str(), FILE_ATTRIBUTE_NORMAL);
    if (::DeleteFileW(path.c_str())) {
      if (out_err) *out_err = ERROR_SUCCESS;
      return true;
    }
    const DWORD err = ::GetLastError();
    if (err == ERROR_FILE_NOT_FOUND || err == ERROR_PATH_NOT_FOUND) {
      if (out_err) *out_err = ERROR_SUCCESS;
      return true;
    }
    if (!IsTransientLockError(err) ||
        (::GetTickCount64() - start) >= timeout_ms) {
      if (out_err) *out_err = err;
      return false;
    }
    ::Sleep(150);
  }
}

bool RemoveDirectoryRecursive(const std::wstring& dir, DWORD timeout_ms = 3000) {
  const DWORD attrs = ::GetFileAttributesW(dir.c_str());
  if (attrs == INVALID_FILE_ATTRIBUTES) return true;
  if ((attrs & FILE_ATTRIBUTE_REPARSE_POINT) != 0) {
    return ::RemoveDirectoryW(dir.c_str()) != FALSE;
  }
  if ((attrs & FILE_ATTRIBUTE_DIRECTORY) == 0) {
    return DeleteFileWithRetry(dir, timeout_ms, nullptr);
  }

  bool ok = true;
  const std::wstring pattern = JoinPath(dir, L"*");
  WIN32_FIND_DATAW fd{};
  ScopedFindHandle find(::FindFirstFileW(pattern.c_str(), &fd));
  if (find.h != INVALID_HANDLE_VALUE) {
    do {
      if (::wcscmp(fd.cFileName, L".") == 0 ||
          ::wcscmp(fd.cFileName, L"..") == 0) {
        continue;
      }
      const std::wstring child = JoinPath(dir, fd.cFileName);
      if ((fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) != 0) {
        if (!RemoveDirectoryRecursive(child, timeout_ms)) ok = false;
      } else {
        if (!DeleteFileWithRetry(child, timeout_ms, nullptr)) ok = false;
      }
    } while (::FindNextFileW(find.h, &fd));
  }

  const ULONGLONG start = ::GetTickCount64();
  while (true) {
    if (::RemoveDirectoryW(dir.c_str())) return ok;
    const DWORD err = ::GetLastError();
    if (err == ERROR_FILE_NOT_FOUND || err == ERROR_PATH_NOT_FOUND) return ok;
    if (!IsTransientLockError(err) ||
        (::GetTickCount64() - start) >= timeout_ms) {
      return false;
    }
    ::Sleep(150);
  }
}

bool ReadFileToString(const std::wstring& path, std::string* out_data,
                      size_t max_bytes = 8 * 1024 * 1024) {
  ScopedHandle file(::CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ,
                                  nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL,
                                  nullptr));
  if (!file.Valid()) return false;

  LARGE_INTEGER size{};
  if (!::GetFileSizeEx(file.h, &size) || size.QuadPart < 0 ||
      static_cast<uint64_t>(size.QuadPart) > max_bytes) {
    return false;
  }
  out_data->resize(static_cast<size_t>(size.QuadPart));
  size_t total = 0;
  while (total < out_data->size()) {
    const DWORD chunk = static_cast<DWORD>(
        (std::min)(out_data->size() - total, static_cast<size_t>(65536)));
    DWORD read = 0;
    if (!::ReadFile(file.h, out_data->data() + total, chunk, &read, nullptr)) {
      return false;
    }
    if (read == 0) break;
    total += read;
  }
  out_data->resize(total);
  return true;
}

bool WriteStringToFile(const std::wstring& path, const std::string& data) {
  if (!EnsureParentDirs(path)) return false;
  ScopedHandle file(::CreateFileW(path.c_str(), GENERIC_WRITE, 0, nullptr,
                                  CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL,
                                  nullptr));
  if (!file.Valid()) return false;
  size_t total = 0;
  while (total < data.size()) {
    const DWORD chunk = static_cast<DWORD>(
        (std::min)(data.size() - total, static_cast<size_t>(65536)));
    DWORD written = 0;
    if (!::WriteFile(file.h, data.data() + total, chunk, &written, nullptr) ||
        written == 0) {
      return false;
    }
    total += written;
  }
  return true;
}

// ---------------------------------------------------------------------------
// Timestamped diagnostics logger
// ---------------------------------------------------------------------------

class UpdaterLogger {
 public:
  explicit UpdaterLogger(std::wstring log_path)
      : log_path_(std::move(log_path)) {
    if (log_path_.empty()) {
      log_path_ = DefaultLogPath();
    }
    EnsureParentDirs(log_path_);
  }

  void Log(const std::string& level, const std::string& message) const {
    SYSTEMTIME st{};
    ::GetSystemTime(&st);
    char prefix[64];
    std::snprintf(prefix, sizeof(prefix),
                  "%04u-%02u-%02uT%02u:%02u:%02u.%03uZ [%s] ",
                  st.wYear, st.wMonth, st.wDay, st.wHour, st.wMinute,
                  st.wSecond, st.wMilliseconds, level.c_str());
    std::string line = std::string(prefix) + message + "\r\n";

    ScopedHandle file(::CreateFileW(
        log_path_.c_str(), FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE,
        nullptr, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr));
    if (!file.Valid()) return;
    DWORD written = 0;
    ::WriteFile(file.h, line.data(), static_cast<DWORD>(line.size()), &written,
                nullptr);
  }

  void Info(const std::string& message) const { Log("INFO", message); }
  void Warn(const std::string& message) const { Log("WARN", message); }
  void Error(const std::string& message) const { Log("ERROR", message); }

  const std::wstring& path() const { return log_path_; }

 private:
  static std::wstring DefaultLogPath() {
    wchar_t buf[32768];
    const DWORD len =
        ::GetEnvironmentVariableW(L"LOCALAPPDATA", buf, _countof(buf));
    if (len > 0 && len < _countof(buf)) {
      return JoinPath(std::wstring(buf, len), L"Sona\\logs\\updater.log");
    }
    const DWORD tmp = ::GetTempPathW(_countof(buf), buf);
    if (tmp > 0 && tmp < _countof(buf)) {
      return JoinPath(std::wstring(buf, tmp), L"Sona\\updater.log");
    }
    return L"updater.log";
  }

  std::wstring log_path_;
};

// ---------------------------------------------------------------------------
// Windows CNG (bcrypt.h) SHA-256 computation
// ---------------------------------------------------------------------------

bool ComputeFileSha256AndSize(const std::wstring& path,
                              std::string* out_hex_lower,
                              uint64_t* out_size,
                              DWORD* out_win32_err) {
  ScopedHandle file(::CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ,
                                  nullptr, OPEN_EXISTING,
                                  FILE_FLAG_SEQUENTIAL_SCAN, nullptr));
  if (!file.Valid()) {
    if (out_win32_err) *out_win32_err = ::GetLastError();
    return false;
  }

  ScopedAlgHandle alg;
  if (::BCryptOpenAlgorithmProvider(&alg.h, BCRYPT_SHA256_ALGORITHM, nullptr,
                                    0) != 0) {
    if (out_win32_err) *out_win32_err = ERROR_INTERNAL_ERROR;
    return false;
  }

  DWORD obj_len = 0;
  DWORD cb_data = 0;
  if (::BCryptGetProperty(alg.h, BCRYPT_OBJECT_LENGTH,
                          reinterpret_cast<PUCHAR>(&obj_len), sizeof(obj_len),
                          &cb_data, 0) != 0) {
    if (out_win32_err) *out_win32_err = ERROR_INTERNAL_ERROR;
    return false;
  }

  DWORD hash_len = 0;
  if (::BCryptGetProperty(alg.h, BCRYPT_HASH_LENGTH,
                          reinterpret_cast<PUCHAR>(&hash_len), sizeof(hash_len),
                          &cb_data, 0) != 0 ||
      hash_len != 32) {
    if (out_win32_err) *out_win32_err = ERROR_INTERNAL_ERROR;
    return false;
  }

  std::vector<UCHAR> hash_obj(obj_len);
  ScopedHashHandle hash;
  if (::BCryptCreateHash(alg.h, &hash.h, hash_obj.data(), obj_len, nullptr, 0,
                         0) != 0) {
    if (out_win32_err) *out_win32_err = ERROR_INTERNAL_ERROR;
    return false;
  }

  std::vector<UCHAR> buf(65536);
  uint64_t total_size = 0;
  while (true) {
    DWORD read = 0;
    if (!::ReadFile(file.h, buf.data(), static_cast<DWORD>(buf.size()), &read,
                    nullptr)) {
      if (out_win32_err) *out_win32_err = ::GetLastError();
      return false;
    }
    if (read == 0) break;
    total_size += read;
    if (::BCryptHashData(hash.h, buf.data(), read, 0) != 0) {
      if (out_win32_err) *out_win32_err = ERROR_INTERNAL_ERROR;
      return false;
    }
  }

  UCHAR digest[32]{};
  if (::BCryptFinishHash(hash.h, digest, sizeof(digest), 0) != 0) {
    if (out_win32_err) *out_win32_err = ERROR_INTERNAL_ERROR;
    return false;
  }

  static constexpr char kHex[] = "0123456789abcdef";
  std::string hex;
  hex.reserve(64);
  for (UCHAR b : digest) {
    hex.push_back(kHex[(b >> 4) & 0x0F]);
    hex.push_back(kHex[b & 0x0F]);
  }
  if (out_hex_lower) *out_hex_lower = std::move(hex);
  if (out_size) *out_size = total_size;
  if (out_win32_err) *out_win32_err = ERROR_SUCCESS;
  return true;
}

// ---------------------------------------------------------------------------
// Minimal dependency-free JSON parser (no exceptions)
// ---------------------------------------------------------------------------

struct JsonValue {
  enum class Type { Null, Bool, Int, Double, String, Array, Object };

  Type type = Type::Null;
  bool bool_val = false;
  int64_t int_val = 0;
  double double_val = 0.0;
  std::string str_val;
  std::vector<JsonValue> array_val;
  std::map<std::string, JsonValue> object_val;

  const JsonValue* Get(const std::string& key) const {
    if (type != Type::Object) return nullptr;
    auto it = object_val.find(key);
    return it == object_val.end() ? nullptr : &it->second;
  }
};

class JsonParser {
 public:
  explicit JsonParser(const std::string& input) : s_(input) {}

  bool Parse(JsonValue* out) {
    // Strip optional UTF-8 BOM.
    if (s_.size() >= 3 && static_cast<unsigned char>(s_[0]) == 0xEF &&
        static_cast<unsigned char>(s_[1]) == 0xBB &&
        static_cast<unsigned char>(s_[2]) == 0xBF) {
      pos_ = 3;
    }
    SkipWs();
    if (!ParseValue(out, 0)) return false;
    SkipWs();
    return pos_ == s_.size();
  }

 private:
  static constexpr int kMaxDepth = 32;

  void SkipWs() {
    while (pos_ < s_.size()) {
      const char c = s_[pos_];
      if (c == ' ' || c == '\t' || c == '\r' || c == '\n') {
        ++pos_;
      } else {
        break;
      }
    }
  }

  bool ParseValue(JsonValue* out, int depth) {
    if (depth > kMaxDepth || pos_ >= s_.size()) return false;
    SkipWs();
    if (pos_ >= s_.size()) return false;
    const char c = s_[pos_];
    if (c == '{') return ParseObject(out, depth + 1);
    if (c == '[') return ParseArray(out, depth + 1);
    if (c == '"') {
      out->type = JsonValue::Type::String;
      return ParseString(&out->str_val);
    }
    if (c == 't' && s_.compare(pos_, 4, "true") == 0) {
      pos_ += 4;
      out->type = JsonValue::Type::Bool;
      out->bool_val = true;
      return true;
    }
    if (c == 'f' && s_.compare(pos_, 5, "false") == 0) {
      pos_ += 5;
      out->type = JsonValue::Type::Bool;
      out->bool_val = false;
      return true;
    }
    if (c == 'n' && s_.compare(pos_, 4, "null") == 0) {
      pos_ += 4;
      out->type = JsonValue::Type::Null;
      return true;
    }
    if (c == '-' || (c >= '0' && c <= '9')) {
      return ParseNumber(out);
    }
    return false;
  }

  bool ParseObject(JsonValue* out, int depth) {
    if (pos_ >= s_.size() || s_[pos_] != '{') return false;
    ++pos_;
    out->type = JsonValue::Type::Object;
    out->object_val.clear();
    SkipWs();
    if (pos_ < s_.size() && s_[pos_] == '}') {
      ++pos_;
      return true;
    }
    while (pos_ < s_.size()) {
      SkipWs();
      std::string key;
      if (!ParseString(&key)) return false;
      SkipWs();
      if (pos_ >= s_.size() || s_[pos_] != ':') return false;
      ++pos_;
      JsonValue val;
      if (!ParseValue(&val, depth)) return false;
      out->object_val[std::move(key)] = std::move(val);
      SkipWs();
      if (pos_ >= s_.size()) return false;
      if (s_[pos_] == ',') {
        ++pos_;
        continue;
      }
      if (s_[pos_] == '}') {
        ++pos_;
        return true;
      }
      return false;
    }
    return false;
  }

  bool ParseArray(JsonValue* out, int depth) {
    if (pos_ >= s_.size() || s_[pos_] != '[') return false;
    ++pos_;
    out->type = JsonValue::Type::Array;
    out->array_val.clear();
    SkipWs();
    if (pos_ < s_.size() && s_[pos_] == ']') {
      ++pos_;
      return true;
    }
    while (pos_ < s_.size()) {
      JsonValue item;
      if (!ParseValue(&item, depth)) return false;
      out->array_val.push_back(std::move(item));
      SkipWs();
      if (pos_ >= s_.size()) return false;
      if (s_[pos_] == ',') {
        ++pos_;
        continue;
      }
      if (s_[pos_] == ']') {
        ++pos_;
        return true;
      }
      return false;
    }
    return false;
  }

  static void AppendUtf8(std::string* out, uint32_t cp) {
    if (cp <= 0x7F) {
      out->push_back(static_cast<char>(cp));
    } else if (cp <= 0x7FF) {
      out->push_back(static_cast<char>(0xC0 | ((cp >> 6) & 0x1F)));
      out->push_back(static_cast<char>(0x80 | (cp & 0x3F)));
    } else if (cp <= 0xFFFF) {
      out->push_back(static_cast<char>(0xE0 | ((cp >> 12) & 0x0F)));
      out->push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
      out->push_back(static_cast<char>(0x80 | (cp & 0x3F)));
    } else if (cp <= 0x10FFFF) {
      out->push_back(static_cast<char>(0xF0 | ((cp >> 18) & 0x07)));
      out->push_back(static_cast<char>(0x80 | ((cp >> 12) & 0x3F)));
      out->push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
      out->push_back(static_cast<char>(0x80 | (cp & 0x3F)));
    }
  }

  bool ParseHex4(uint16_t* out) {
    if (pos_ + 4 > s_.size()) return false;
    uint16_t v = 0;
    for (int i = 0; i < 4; ++i) {
      const char c = s_[pos_++];
      v = static_cast<uint16_t>(v << 4);
      if (c >= '0' && c <= '9') {
        v = static_cast<uint16_t>(v | (c - '0'));
      } else if (c >= 'a' && c <= 'f') {
        v = static_cast<uint16_t>(v | (c - 'a' + 10));
      } else if (c >= 'A' && c <= 'F') {
        v = static_cast<uint16_t>(v | (c - 'A' + 10));
      } else {
        return false;
      }
    }
    *out = v;
    return true;
  }

  bool ParseString(std::string* out) {
    if (pos_ >= s_.size() || s_[pos_] != '"') return false;
    ++pos_;
    out->clear();
    while (pos_ < s_.size()) {
      const char c = s_[pos_++];
      if (c == '"') return true;
      if (static_cast<unsigned char>(c) < 0x20) return false;
      if (c != '\\') {
        out->push_back(c);
        continue;
      }
      if (pos_ >= s_.size()) return false;
      const char esc = s_[pos_++];
      switch (esc) {
        case '"':
        case '\\':
        case '/':
          out->push_back(esc);
          break;
        case 'b':
          out->push_back('\b');
          break;
        case 'f':
          out->push_back('\f');
          break;
        case 'n':
          out->push_back('\n');
          break;
        case 'r':
          out->push_back('\r');
          break;
        case 't':
          out->push_back('\t');
          break;
        case 'u': {
          uint16_t u1 = 0;
          if (!ParseHex4(&u1)) return false;
          uint32_t cp = u1;
          if (u1 >= 0xD800 && u1 <= 0xDBFF) {
            if (pos_ + 2 > s_.size() || s_[pos_] != '\\' ||
                s_[pos_ + 1] != 'u') {
              return false;
            }
            pos_ += 2;
            uint16_t u2 = 0;
            if (!ParseHex4(&u2) || u2 < 0xDC00 || u2 > 0xDFFF) return false;
            cp = 0x10000 + ((static_cast<uint32_t>(u1 - 0xD800) << 10) |
                            static_cast<uint32_t>(u2 - 0xDC00));
          }
          AppendUtf8(out, cp);
          break;
        }
        default:
          return false;
      }
    }
    return false;
  }

  bool ParseNumber(JsonValue* out) {
    const size_t start = pos_;
    if (s_[pos_] == '-') ++pos_;
    if (pos_ >= s_.size()) return false;
    if (s_[pos_] == '0') {
      ++pos_;
    } else if (s_[pos_] >= '1' && s_[pos_] <= '9') {
      while (pos_ < s_.size() && s_[pos_] >= '0' && s_[pos_] <= '9') ++pos_;
    } else {
      return false;
    }
    bool is_float = false;
    if (pos_ < s_.size() && s_[pos_] == '.') {
      is_float = true;
      ++pos_;
      if (pos_ >= s_.size() || s_[pos_] < '0' || s_[pos_] > '9') return false;
      while (pos_ < s_.size() && s_[pos_] >= '0' && s_[pos_] <= '9') ++pos_;
    }
    if (pos_ < s_.size() && (s_[pos_] == 'e' || s_[pos_] == 'E')) {
      is_float = true;
      ++pos_;
      if (pos_ < s_.size() && (s_[pos_] == '+' || s_[pos_] == '-')) ++pos_;
      if (pos_ >= s_.size() || s_[pos_] < '0' || s_[pos_] > '9') return false;
      while (pos_ < s_.size() && s_[pos_] >= '0' && s_[pos_] <= '9') ++pos_;
    }
    const std::string token = s_.substr(start, pos_ - start);
    if (!is_float) {
      char* end = nullptr;
      const long long parsed = std::strtoll(token.c_str(), &end, 10);
      if (end != token.c_str() + token.size()) return false;
      out->type = JsonValue::Type::Int;
      out->int_val = static_cast<int64_t>(parsed);
      return true;
    }
    char* end = nullptr;
    const double parsed = std::strtod(token.c_str(), &end);
    if (end != token.c_str() + token.size()) return false;
    out->type = JsonValue::Type::Double;
    out->double_val = parsed;
    return true;
  }

  const std::string& s_;
  size_t pos_ = 0;
};

// ---------------------------------------------------------------------------
// Manifest & CLI arguments
// ---------------------------------------------------------------------------

struct PatchFileSpec {
  std::wstring rel_path;
  std::string rel_path_slash;
  std::string expected_sha256;
  uint64_t expected_size = 0;
};

struct UpdaterArgs {
  DWORD pid = 0;
  std::wstring install_dir;
  std::wstring staging_dir;
  std::wstring manifest_path;
  std::wstring relaunch_exe;
  std::wstring version;
  std::wstring log_file;
  DWORD pid_timeout_ms = 15000;
  DWORD lock_timeout_ms = 10000;
  bool skip_registry = false;
  bool no_relaunch = false;
};

bool ParseUint32(const std::wstring& s, DWORD* out) {
  if (s.empty()) return false;
  wchar_t* end = nullptr;
  const unsigned long val = ::wcstoul(s.c_str(), &end, 10);
  if (end != s.c_str() + s.size()) return false;
  *out = static_cast<DWORD>(val);
  return true;
}

bool ParseCommandLine(UpdaterArgs* out) {
  int argc = 0;
  LPWSTR* argv = ::CommandLineToArgvW(::GetCommandLineW(), &argc);
  if (!argv) return false;

  bool ok = true;
  for (int i = 1; i < argc; ++i) {
    const std::wstring flag = argv[i];
    auto next_value = [&](std::wstring* target) -> bool {
      if (i + 1 >= argc) return false;
      *target = argv[++i];
      return true;
    };
    if (flag == L"--pid") {
      std::wstring val;
      if (!next_value(&val) || !ParseUint32(val, &out->pid)) ok = false;
    } else if (flag == L"--install-dir") {
      if (!next_value(&out->install_dir)) ok = false;
    } else if (flag == L"--staging-dir") {
      if (!next_value(&out->staging_dir)) ok = false;
    } else if (flag == L"--manifest") {
      if (!next_value(&out->manifest_path)) ok = false;
    } else if (flag == L"--relaunch") {
      if (!next_value(&out->relaunch_exe)) ok = false;
    } else if (flag == L"--version") {
      if (!next_value(&out->version)) ok = false;
    } else if (flag == L"--log-file") {
      if (!next_value(&out->log_file)) ok = false;
    } else if (flag == L"--pid-timeout-ms") {
      std::wstring val;
      if (!next_value(&val) || !ParseUint32(val, &out->pid_timeout_ms)) {
        ok = false;
      }
    } else if (flag == L"--lock-timeout-ms") {
      std::wstring val;
      if (!next_value(&val) || !ParseUint32(val, &out->lock_timeout_ms)) {
        ok = false;
      }
    } else if (flag == L"--skip-registry") {
      out->skip_registry = true;
    } else if (flag == L"--no-relaunch") {
      out->no_relaunch = true;
    } else {
      ok = false;
    }
  }
  ::LocalFree(argv);

  if (!ok) return false;
  if (out->install_dir.empty() || out->staging_dir.empty() ||
      out->manifest_path.empty() || out->relaunch_exe.empty() ||
      out->version.empty()) {
    return false;
  }
  out->install_dir = FullPathOf(out->install_dir);
  out->staging_dir = FullPathOf(out->staging_dir);
  out->manifest_path = FullPathOf(out->manifest_path);
  out->relaunch_exe = FullPathOf(out->relaunch_exe);
  return true;
}

bool LoadPatchManifest(const std::wstring& manifest_path,
                       std::vector<PatchFileSpec>* out_files,
                       std::string* out_error) {
  std::string raw;
  if (!ReadFileToString(manifest_path, &raw)) {
    *out_error = "Failed to read manifest file.";
    return false;
  }
  JsonValue root;
  JsonParser parser(raw);
  if (!parser.Parse(&root) || root.type != JsonValue::Type::Object) {
    *out_error = "Manifest JSON is malformed.";
    return false;
  }
  const JsonValue* schema = root.Get("schemaVersion");
  if (!schema || schema->type != JsonValue::Type::Int || schema->int_val != 1) {
    *out_error = "Unsupported manifest schemaVersion.";
    return false;
  }
  const JsonValue* patch_files = root.Get("patchFiles");
  if (!patch_files || patch_files->type != JsonValue::Type::Object ||
      patch_files->object_val.empty()) {
    *out_error = "Manifest patchFiles map is missing or empty.";
    return false;
  }

  out_files->clear();
  std::set<std::wstring> seen_lower;
  bool has_sona_exe = false;
  bool has_app_so = false;

  for (const auto& kv : patch_files->object_val) {
    const std::wstring wide_key = Utf8ToWide(kv.first);
    std::wstring rel_backslash;
    std::string rel_slash;
    if (!ValidateAndNormalizeRelativePath(wide_key, &rel_backslash,
                                          &rel_slash)) {
      *out_error = "Unsafe relative path in manifest patchFiles: " + kv.first;
      return false;
    }
    const std::wstring lower = ToLowerWide(rel_backslash);
    if (!seen_lower.insert(lower).second) {
      *out_error = "Duplicate patchFiles entry: " + kv.first;
      return false;
    }
    if (kv.second.type != JsonValue::Type::Object) {
      *out_error = "Invalid patchFiles entry object for: " + kv.first;
      return false;
    }
    const JsonValue* sha = kv.second.Get("sha256");
    const JsonValue* size = kv.second.Get("size");
    if (!sha || sha->type != JsonValue::Type::String ||
        !IsHexSha256(sha->str_val) || !size ||
        size->type != JsonValue::Type::Int || size->int_val < 0) {
      *out_error = "Invalid sha256 or size in patchFiles for: " + kv.first;
      return false;
    }

    if (lower == L"sona.exe") has_sona_exe = true;
    if (lower == L"data\\app.so") has_app_so = true;

    PatchFileSpec spec;
    spec.rel_path = std::move(rel_backslash);
    spec.rel_path_slash = std::move(rel_slash);
    spec.expected_sha256 = ToLowerAscii(sha->str_val);
    spec.expected_size = static_cast<uint64_t>(size->int_val);
    out_files->push_back(std::move(spec));
  }

  if (!has_sona_exe || !has_app_so) {
    *out_error = "Manifest patchFiles missing Sona.exe or data/app.so.";
    return false;
  }
  return true;
}

// ---------------------------------------------------------------------------
// Process lifecycle & file lock waiting
// ---------------------------------------------------------------------------

bool WaitForPidExit(DWORD pid, DWORD timeout_ms, const UpdaterLogger& logger) {
  if (pid == 0 || pid == ::GetCurrentProcessId()) return true;
  ScopedHandle proc(::OpenProcess(SYNCHRONIZE, FALSE, pid));
  if (!proc.Valid()) {
    const DWORD err = ::GetLastError();
    if (err == ERROR_INVALID_PARAMETER) {
      logger.Info("Parent PID already exited before updater attached.");
      return true;
    }
    logger.Warn("OpenProcess failed with error " + std::to_string(err) +
                "; continuing to file lock verification.");
    return true;
  }

  const DWORD wait_res = ::WaitForSingleObject(proc.h, timeout_ms);
  if (wait_res == WAIT_OBJECT_0) {
    logger.Info("Parent PID exited cleanly.");
    // Allow kernel memory-mapped sections (fonts/AOT image) to unmap.
    ::Sleep(250);
    return true;
  }
  logger.Error("Timed out waiting for parent PID " + std::to_string(pid) +
               " to exit (result=" + std::to_string(wait_res) + ").");
  return false;
}

bool CanOpenExclusiveWrite(const std::wstring& path, DWORD* out_err) {
  if (!IsFile(path)) {
    if (out_err) *out_err = ERROR_SUCCESS;
    return true;
  }
  ScopedHandle file(::CreateFileW(path.c_str(), GENERIC_READ | GENERIC_WRITE, 0,
                                  nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL,
                                  nullptr));
  if (file.Valid()) {
    if (out_err) *out_err = ERROR_SUCCESS;
    return true;
  }
  if (out_err) *out_err = ::GetLastError();
  return false;
}

bool WaitForPatchLocksReleased(const std::wstring& install_dir,
                               const std::vector<PatchFileSpec>& patch_files,
                               DWORD timeout_ms,
                               const UpdaterLogger& logger) {
  std::vector<std::wstring> targets;
  targets.push_back(JoinPath(install_dir, L"Sona.exe"));
  targets.push_back(JoinPath(install_dir, L"data\\app.so"));
  for (const auto& spec : patch_files) {
    const std::wstring lower = ToLowerWide(spec.rel_path);
    if (lower.size() > 4 &&
        lower.compare(lower.size() - 4, 4, L".exe") == 0 &&
        lower != L"sona.exe") {
      targets.push_back(JoinPath(install_dir, spec.rel_path));
    }
  }

  const ULONGLONG start = ::GetTickCount64();
  while (true) {
    std::wstring blocked;
    DWORD last_err = ERROR_SUCCESS;
    for (const auto& target : targets) {
      if (!CanOpenExclusiveWrite(target, &last_err)) {
        blocked = target;
        break;
      }
    }
    if (blocked.empty()) {
      return true;
    }
    if ((::GetTickCount64() - start) >= timeout_ms) {
      logger.Error("Write lock remained held on " + WideToUtf8(blocked) +
                   " (win32=" + std::to_string(last_err) + ").");
      return false;
    }
    ::Sleep(150);
  }
}

// ---------------------------------------------------------------------------
// Rollback-safe update engine
// ---------------------------------------------------------------------------

struct RollbackState {
  std::wstring install_dir;
  std::wstring backup_dir;
  bool backed_up_flutter_assets = false;
  bool created_flutter_assets = false;
  std::vector<std::wstring> backed_up_files;
  std::vector<std::wstring> written_files;
};

bool PerformRollback(const RollbackState& state, const UpdaterLogger& logger) {
  logger.Warn("Starting rollback from " + WideToUtf8(state.backup_dir));
  bool all_restored = true;

  // 1. Remove newly installed flutter_assets directory if touched.
  const std::wstring installed_assets =
      JoinPath(state.install_dir, L"data\\flutter_assets");
  if ((state.created_flutter_assets || state.backed_up_flutter_assets) &&
      PathExists(installed_assets)) {
    if (!RemoveDirectoryRecursive(installed_assets, 5000)) {
      logger.Error("Rollback could not remove partial flutter_assets dir.");
      all_restored = false;
    }
  }

  // 2. Delete newly written non-flutter_assets files.
  for (auto it = state.written_files.rbegin(); it != state.written_files.rend();
       ++it) {
    if (StartsWithIgnoreCase(*it, L"data\\flutter_assets\\")) continue;
    const std::wstring dst = JoinPath(state.install_dir, *it);
    DWORD err = ERROR_SUCCESS;
    if (!DeleteFileWithRetry(dst, 5000, &err)) {
      logger.Error("Rollback failed to delete written file " +
                   WideToUtf8(*it) + " (win32=" + std::to_string(err) + ").");
      all_restored = false;
    }
  }

  // 3. Restore backed-up flutter_assets wholesale.
  if (state.backed_up_flutter_assets) {
    const std::wstring backup_assets =
        JoinPath(state.backup_dir, L"data\\flutter_assets");
    EnsureParentDirs(installed_assets);
    DWORD err = ERROR_SUCCESS;
    if (!MoveWithRetry(backup_assets, installed_assets, 5000, &err)) {
      logger.Error("Rollback failed to restore flutter_assets (win32=" +
                   std::to_string(err) + ").");
      all_restored = false;
    }
  }

  // 4. Restore individual backed-up files in reverse order.
  for (auto it = state.backed_up_files.rbegin();
       it != state.backed_up_files.rend(); ++it) {
    const std::wstring src = JoinPath(state.backup_dir, *it);
    const std::wstring dst = JoinPath(state.install_dir, *it);
    EnsureParentDirs(dst);
    DWORD err = ERROR_SUCCESS;
    if (!MoveWithRetry(src, dst, 5000, &err)) {
      logger.Error("Rollback failed to restore " + WideToUtf8(*it) +
                   " (win32=" + std::to_string(err) + ").");
      all_restored = false;
    }
  }

  if (all_restored) {
    RemoveDirectoryRecursive(state.backup_dir, 3000);
    logger.Info("Rollback completed cleanly; original installation restored.");
  } else {
    logger.Error("Rollback encountered errors; backup preserved at " +
                 WideToUtf8(state.backup_dir));
  }
  return all_restored;
}

bool ApplyPatchAtomically(const UpdaterArgs& args,
                          const std::vector<PatchFileSpec>& patch_files,
                          const UpdaterLogger& logger) {
  RollbackState rb;
  rb.install_dir = args.install_dir;
  rb.backup_dir = JoinPath(args.install_dir, L".update_backup");

  if (PathExists(rb.backup_dir)) {
    logger.Warn("Removing leftover .update_backup directory before apply.");
    if (!RemoveDirectoryRecursive(rb.backup_dir, 3000)) {
      logger.Error("Could not clear existing .update_backup directory.");
      return false;
    }
  }
  if (!EnsureDirectoriesExist(rb.backup_dir)) {
    logger.Error("Could not create .update_backup directory.");
    return false;
  }

  // Phase 1: Backup existing patch-scoped files & data\flutter_assets.
  const std::wstring install_assets =
      JoinPath(args.install_dir, L"data\\flutter_assets");
  if (IsDirectory(install_assets)) {
    const std::wstring backup_assets =
        JoinPath(rb.backup_dir, L"data\\flutter_assets");
    if (!EnsureParentDirs(backup_assets)) {
      logger.Error("Failed to prepare backup directory for flutter_assets.");
      PerformRollback(rb, logger);
      return false;
    }
    DWORD err = ERROR_SUCCESS;
    if (!MoveWithRetry(install_assets, backup_assets, args.lock_timeout_ms,
                       &err)) {
      logger.Error("Failed to move data\\flutter_assets to backup (win32=" +
                   std::to_string(err) + ").");
      PerformRollback(rb, logger);
      return false;
    }
    rb.backed_up_flutter_assets = true;
  }

  for (const auto& spec : patch_files) {
    if (StartsWithIgnoreCase(spec.rel_path, L"data\\flutter_assets\\")) {
      continue;
    }
    const std::wstring existing = JoinPath(args.install_dir, spec.rel_path);
    if (!IsFile(existing)) continue;
    const std::wstring backup_target = JoinPath(rb.backup_dir, spec.rel_path);
    if (!EnsureParentDirs(backup_target)) {
      logger.Error("Failed to create backup parent dirs for " +
                   spec.rel_path_slash);
      PerformRollback(rb, logger);
      return false;
    }
    DWORD err = ERROR_SUCCESS;
    if (!MoveWithRetry(existing, backup_target, args.lock_timeout_ms, &err)) {
      logger.Error("Failed to move existing file to backup: " +
                   spec.rel_path_slash + " (win32=" + std::to_string(err) +
                   ").");
      PerformRollback(rb, logger);
      return false;
    }
    rb.backed_up_files.push_back(spec.rel_path);
  }

  // Phase 2: Copy every staged patch file into install_dir.
  // Because data\flutter_assets was moved aside wholesale and only files listed
  // in manifest.patchFiles are copied back, stale flutter_assets files are
  // automatically removed on success and restored intact on rollback.
  for (const auto& spec : patch_files) {
    const std::wstring src = JoinPath(args.staging_dir, spec.rel_path);
    const std::wstring dst = JoinPath(args.install_dir, spec.rel_path);
    if (!IsFile(src)) {
      logger.Error("Staged patch file missing: " + spec.rel_path_slash);
      PerformRollback(rb, logger);
      return false;
    }
    if (!EnsureParentDirs(dst)) {
      logger.Error("Failed to create destination parent dirs for " +
                   spec.rel_path_slash);
      PerformRollback(rb, logger);
      return false;
    }
    if (StartsWithIgnoreCase(spec.rel_path, L"data\\flutter_assets\\")) {
      rb.created_flutter_assets = true;
    }
    DWORD err = ERROR_SUCCESS;
    if (!CopyWithRetry(src, dst, args.lock_timeout_ms, &err)) {
      logger.Error("Failed to copy staged file " + spec.rel_path_slash +
                   " (win32=" + std::to_string(err) + ").");
      PerformRollback(rb, logger);
      return false;
    }
    rb.written_files.push_back(spec.rel_path);
  }

  // Phase 3: Verify SHA-256 and exact byte size of every installed patch file
  // (including Sona.exe, data\app.so, and all flutter_assets) via Windows CNG.
  for (const auto& spec : patch_files) {
    const std::wstring dst = JoinPath(args.install_dir, spec.rel_path);
    std::string actual_sha;
    uint64_t actual_size = 0;
    DWORD err = ERROR_SUCCESS;
    if (!ComputeFileSha256AndSize(dst, &actual_sha, &actual_size, &err)) {
      logger.Error("Hash computation failed for " + spec.rel_path_slash +
                   " (win32=" + std::to_string(err) + ").");
      PerformRollback(rb, logger);
      return false;
    }
    if (actual_size != spec.expected_size ||
        actual_sha != spec.expected_sha256) {
      logger.Error("Integrity mismatch for " + spec.rel_path_slash +
                   ": expected size=" + std::to_string(spec.expected_size) +
                   " sha256=" + spec.expected_sha256 +
                   ", actual size=" + std::to_string(actual_size) +
                   " sha256=" + actual_sha);
      PerformRollback(rb, logger);
      return false;
    }
  }

  logger.Info("Verified " + std::to_string(patch_files.size()) +
              " patched files with SHA-256.");

  // Phase 4: Clean up backup directory on success.
  if (!RemoveDirectoryRecursive(rb.backup_dir, 3000)) {
    logger.Warn("Could not fully delete .update_backup after successful apply.");
  }
  return true;
}

// ---------------------------------------------------------------------------
// Best-effort post-update registration & file-list sync
// ---------------------------------------------------------------------------

void UpdateUninstallRegistryBestEffort(const std::wstring& install_dir,
                                       const std::wstring& version,
                                       const UpdaterLogger& logger) {
  static constexpr const wchar_t* kSubkeys[] = {
      L"Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Sona",
      L"Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\"
      L"{8B58AFD3-2BD8-4B03-AEB7-16EF5B4C5B54}_is1",
  };
  const std::wstring expected_dir = FullPathOf(install_dir);

  for (const wchar_t* subkey : kSubkeys) {
    ScopedRegKey reg;
    const LONG open_res = ::RegOpenKeyExW(
        HKEY_CURRENT_USER, subkey, 0, KEY_QUERY_VALUE | KEY_SET_VALUE, &reg.key);
    if (open_res != ERROR_SUCCESS) continue;

    // Only update DisplayVersion if InstallLocation matches this install_dir
    // (or if InstallLocation is not recorded on the key).
    wchar_t loc_buf[32768]{};
    DWORD loc_bytes = sizeof(loc_buf) - sizeof(wchar_t);
    DWORD loc_type = 0;
    const LONG query_res =
        ::RegQueryValueExW(reg.key, L"InstallLocation", nullptr, &loc_type,
                           reinterpret_cast<LPBYTE>(loc_buf), &loc_bytes);
    if (query_res == ERROR_SUCCESS &&
        (loc_type == REG_SZ || loc_type == REG_EXPAND_SZ)) {
      const std::wstring reg_dir = FullPathOf(loc_buf);
      if (!reg_dir.empty() && !EqualsIgnoreCase(reg_dir, expected_dir)) {
        continue;
      }
    }

    const DWORD val_bytes =
        static_cast<DWORD>((version.size() + 1) * sizeof(wchar_t));
    const LONG set_res = ::RegSetValueExW(
        reg.key, L"DisplayVersion", 0, REG_SZ,
        reinterpret_cast<const BYTE*>(version.c_str()), val_bytes);
    if (set_res == ERROR_SUCCESS) {
      logger.Info("Updated HKCU DisplayVersion in " + WideToUtf8(subkey));
    }
  }
}

void UpdateInstalledFilesListBestEffort(
    const std::wstring& install_dir,
    const std::vector<PatchFileSpec>& patch_files,
    const UpdaterLogger& logger) {
  const std::wstring list_path =
      JoinPath(install_dir, L"Sona-InstalledFiles.txt");
  if (!IsFile(list_path)) return;

  std::string raw;
  if (!ReadFileToString(list_path, &raw)) return;

  std::vector<std::wstring> kept;
  std::set<std::wstring> seen;

  size_t pos = 0;
  while (pos < raw.size()) {
    size_t nl = raw.find('\n', pos);
    if (nl == std::string::npos) nl = raw.size();
    std::string line = raw.substr(pos, nl - pos);
    while (!line.empty() && (line.back() == '\r' || line.back() == ' ')) {
      line.pop_back();
    }
    pos = nl + 1;
    if (line.empty()) continue;

    std::wstring wide = Utf8ToWide(line);
    for (wchar_t& ch : wide) {
      if (ch == L'/') ch = L'\\';
    }
    // Drop old flutter_assets lines; current manifest patchFiles will repopulate.
    if (StartsWithIgnoreCase(wide, L"data\\flutter_assets\\")) continue;
    const std::wstring lower = ToLowerWide(wide);
    if (seen.insert(lower).second) {
      kept.push_back(std::move(wide));
    }
  }

  for (const auto& spec : patch_files) {
    const std::wstring lower = ToLowerWide(spec.rel_path);
    if (seen.insert(lower).second) {
      kept.push_back(spec.rel_path);
    }
  }

  std::string out;
  for (const auto& entry : kept) {
    out.append(WideToUtf8(entry));
    out.append("\r\n");
  }
  if (WriteStringToFile(list_path, out)) {
    logger.Info("Updated Sona-InstalledFiles.txt.");
  }
}

// ---------------------------------------------------------------------------
// Detached relaunch
// ---------------------------------------------------------------------------

std::wstring QuoteArg(const std::wstring& arg) {
  if (arg.empty()) return L"\"\"";
  if (arg.find_first_of(L" \t\"") == std::wstring::npos) return arg;
  std::wstring out = L"\"";
  size_t backslashes = 0;
  for (wchar_t ch : arg) {
    if (ch == L'\\') {
      ++backslashes;
    } else if (ch == L'"') {
      out.append(backslashes * 2 + 1, L'\\');
      out.push_back(L'"');
      backslashes = 0;
    } else {
      if (backslashes > 0) {
        out.append(backslashes, L'\\');
        backslashes = 0;
      }
      out.push_back(ch);
    }
  }
  if (backslashes > 0) {
    out.append(backslashes * 2, L'\\');
  }
  out.push_back(L'"');
  return out;
}

bool LaunchDetached(const std::wstring& exe_path,
                    const std::wstring& arg_flag,
                    const std::wstring& working_dir,
                    const UpdaterLogger& logger) {
  std::wstring cmd = QuoteArg(exe_path);
  if (!arg_flag.empty()) {
    cmd.push_back(L' ');
    cmd.append(QuoteArg(arg_flag));
  }
  std::vector<wchar_t> mutable_cmd(cmd.begin(), cmd.end());
  mutable_cmd.push_back(L'\0');

  STARTUPINFOW si{};
  si.cb = sizeof(si);
  PROCESS_INFORMATION pi{};
  const BOOL started = ::CreateProcessW(
      exe_path.c_str(), mutable_cmd.data(), nullptr, nullptr, FALSE,
      CREATE_DEFAULT_ERROR_MODE, nullptr, working_dir.c_str(), &si, &pi);
  if (!started) {
    logger.Error("CreateProcessW failed for " + WideToUtf8(exe_path) +
                 " (win32=" + std::to_string(::GetLastError()) + ").");
    return false;
  }
  logger.Info("Relaunched " + WideToUtf8(exe_path) + " with " +
              WideToUtf8(arg_flag) + " (pid=" + std::to_string(pi.dwProcessId) +
              ").");
  ::CloseHandle(pi.hThread);
  ::CloseHandle(pi.hProcess);
  return true;
}

}  // namespace

int WINAPI wWinMain(HINSTANCE, HINSTANCE, PWSTR, int) {
  UpdaterArgs args;
  if (!ParseCommandLine(&args)) {
    UpdaterLogger fallback_logger(args.log_file);
    fallback_logger.Error("Invalid or incomplete command-line arguments.");
    return 2;
  }

  UpdaterLogger logger(args.log_file);
  logger.Info("sona_updater started: version=" + WideToUtf8(args.version) +
              " pid=" + std::to_string(args.pid) +
              " install_dir=" + WideToUtf8(args.install_dir));

  auto finish_failure = [&]() -> int {
    if (!args.no_relaunch && IsFile(args.relaunch_exe)) {
      LaunchDetached(args.relaunch_exe, L"--update-patch-failed",
                     args.install_dir, logger);
    }
    return 1;
  };

  // Reject symlinked / junctioned install or staging roots.
  if (HasReparsePointInChain(args.install_dir) ||
      HasReparsePointInChain(args.staging_dir)) {
    logger.Error("Refusing to patch through a reparse point / symlink.");
    return finish_failure();
  }
  if (!IsDirectory(args.install_dir) || !IsDirectory(args.staging_dir)) {
    logger.Error("Install directory or staging directory does not exist.");
    return finish_failure();
  }

  std::vector<PatchFileSpec> patch_files;
  std::string manifest_error;
  if (!LoadPatchManifest(args.manifest_path, &patch_files, &manifest_error)) {
    logger.Error("Manifest load failed: " + manifest_error);
    return finish_failure();
  }
  logger.Info("Loaded manifest with " + std::to_string(patch_files.size()) +
              " patch file(s).");

  if (!WaitForPidExit(args.pid, args.pid_timeout_ms, logger)) {
    return finish_failure();
  }

  if (!WaitForPatchLocksReleased(args.install_dir, patch_files,
                                 args.lock_timeout_ms, logger)) {
    return finish_failure();
  }

  if (!ApplyPatchAtomically(args, patch_files, logger)) {
    return finish_failure();
  }

  if (!args.skip_registry) {
    UpdateUninstallRegistryBestEffort(args.install_dir, args.version, logger);
  }
  UpdateInstalledFilesListBestEffort(args.install_dir, patch_files, logger);

  // Clean up staging directory (and companion manifest in the same temp folder)
  // after verified apply.
  const std::wstring staging_parent = ParentDirectory(args.staging_dir);
  const std::wstring manifest_parent = ParentDirectory(args.manifest_path);
  if (!RemoveDirectoryRecursive(args.staging_dir, 3000)) {
    logger.Warn("Could not fully remove staging directory: " +
                WideToUtf8(args.staging_dir));
  }
  if (!staging_parent.empty() &&
      EqualsIgnoreCase(staging_parent, manifest_parent)) {
    DeleteFileWithRetry(args.manifest_path, 1500, nullptr);
    ::RemoveDirectoryW(staging_parent.c_str());
  }

  logger.Info("Fast patch applied cleanly -> v" + WideToUtf8(args.version));

  if (!args.no_relaunch && IsFile(args.relaunch_exe)) {
    LaunchDetached(args.relaunch_exe, L"--updated-to=" + args.version,
                   args.install_dir, logger);
  }
  return 0;
}
