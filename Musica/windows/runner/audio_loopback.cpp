#include "audio_loopback.h"

#include <string>
#include <vector>

namespace {
struct ScopedHandle {
  HANDLE value = nullptr;
  ~ScopedHandle() { if (value) CloseHandle(value); }
};
}  // namespace

bool AudioLoopback::Start(DWORD process_id) {
  std::wstring path(32768, L'\0');
  const DWORD n = GetModuleFileNameW(nullptr, path.data(), static_cast<DWORD>(path.size()));
  if (!n || n >= path.size()) return false;
  path.resize(n);
  path.resize(path.find_last_of(L'\\') + 1);
  path += L"SonaAudioMeter.exe";

  SECURITY_ATTRIBUTES inherit{sizeof(SECURITY_ATTRIBUTES), nullptr, TRUE};
  ScopedHandle mapping{CreateFileMappingW(INVALID_HANDLE_VALUE, &inherit,
      PAGE_READWRITE, 0, sizeof(AudioMeterPage), nullptr)};
  if (!mapping.value) return false;
  page_ = static_cast<AudioMeterPage*>(MapViewOfFile(
      mapping.value, FILE_MAP_WRITE, 0, 0, sizeof(AudioMeterPage)));
  if (!page_) return false;
  page_->process_id = process_id;
  page_->level = 0;
  page_->onsets = 0;
  cancel_ = CreateEventW(&inherit, TRUE, FALSE, nullptr);
  ScopedHandle owner;
  if (!cancel_ || !DuplicateHandle(GetCurrentProcess(), GetCurrentProcess(),
      GetCurrentProcess(), &owner.value, SYNCHRONIZE, TRUE, 0)) return false;

  // Inherit only these three handles, never browser profiles, network,
  // console, or other unrelated handles belonging to the Flutter process.
  STARTUPINFOEXW startup{};
  startup.StartupInfo.cb = sizeof(startup);
  startup.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
  startup.StartupInfo.hStdInput = mapping.value;
  startup.StartupInfo.hStdOutput = cancel_;
  startup.StartupInfo.hStdError = owner.value;
  SIZE_T bytes = 0;
  InitializeProcThreadAttributeList(nullptr, 1, 0, &bytes);
  if (!bytes) return false;
  std::vector<BYTE> buffer(bytes);
  startup.lpAttributeList = reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(buffer.data());
  if (!InitializeProcThreadAttributeList(startup.lpAttributeList, 1, 0, &bytes)) return false;
  HANDLE allowed[] = {mapping.value, cancel_, owner.value};
  PROCESS_INFORMATION process{};
  const bool created = UpdateProcThreadAttribute(startup.lpAttributeList, 0,
      PROC_THREAD_ATTRIBUTE_HANDLE_LIST, allowed, sizeof(allowed), nullptr, nullptr) &&
      CreateProcessW(path.c_str(), nullptr, nullptr, nullptr, TRUE,
          EXTENDED_STARTUPINFO_PRESENT | CREATE_NO_WINDOW | BELOW_NORMAL_PRIORITY_CLASS,
          nullptr, nullptr, &startup.StartupInfo, &process);
  DeleteProcThreadAttributeList(startup.lpAttributeList);
  if (!created) return false;
  CloseHandle(process.hThread);
  worker_ = process.hProcess;
  return true;
}

double AudioLoopback::Read(DWORD process_id) {
  if (page_ && page_->process_id != process_id) Stop();
  if (!process_id) return -1.0;
  if (!worker_ && !Start(process_id)) {
    Stop();
    return -1.0;
  }
  if (WaitForSingleObject(worker_, 0) != WAIT_TIMEOUT) return -1.0;
  const LONG level = InterlockedCompareExchange(&page_->level, 0, 0);
  return level < 0 ? -1.0 : level / 1000000.0;
}

LONG AudioLoopback::Onsets() const {
  return page_ ? InterlockedCompareExchange(&page_->onsets, 0, 0) : 0;
}

void AudioLoopback::Stop() {
  if (cancel_) {
    SetEvent(cancel_);
    CloseHandle(cancel_);
    cancel_ = nullptr;
  }
  if (worker_) {
    // Capture sees cancellation even during async device activation.
    // Never wait indefinitely on a device driver on the Flutter UI thread.
    WaitForSingleObject(worker_, 80);
    CloseHandle(worker_);
    worker_ = nullptr;
  }
  if (page_) {
    UnmapViewOfFile(page_);
    page_ = nullptr;
  }
}
