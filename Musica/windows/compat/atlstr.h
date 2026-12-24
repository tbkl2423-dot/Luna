// Las Build Tools de esta PC no traen ATL y un complemento (flutter_secure_storage_windows) solo usa de ahi estas dos
// conversiones de texto. Mismo comportamiento: pagina de codigos del sistema.
#pragma once
#include <windows.h>
#include <string>

class CA2W {
 public:
  explicit CA2W(const char* texto) {
    if (texto == nullptr) return;
    const int n = ::MultiByteToWideChar(CP_ACP, 0, texto, -1, nullptr, 0);
    if (n <= 0) return;
    valor_.resize(static_cast<size_t>(n));
    ::MultiByteToWideChar(CP_ACP, 0, texto, -1, valor_.data(), n);
    m_psz = valor_.data();
  }
  CA2W(const CA2W&) = delete;
  CA2W& operator=(const CA2W&) = delete;
  operator LPWSTR() const { return m_psz; }
  LPWSTR m_psz = nullptr;

 private:
  std::wstring valor_;
};

class CW2A {
 public:
  explicit CW2A(const wchar_t* texto) {
    if (texto == nullptr) return;
    const int n = ::WideCharToMultiByte(CP_ACP, 0, texto, -1, nullptr, 0, nullptr, nullptr);
    if (n <= 0) return;
    valor_.resize(static_cast<size_t>(n));
    ::WideCharToMultiByte(CP_ACP, 0, texto, -1, valor_.data(), n, nullptr, nullptr);
    m_psz = valor_.data();
  }
  CW2A(const CW2A&) = delete;
  CW2A& operator=(const CW2A&) = delete;
  operator LPSTR() const { return m_psz; }
  LPSTR m_psz = nullptr;

 private:
  std::string valor_;
};
