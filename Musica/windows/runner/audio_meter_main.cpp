#include "audio_loopback.h"

#include <algorithm>
#include <audioclient.h>
#include <audioclientactivationparams.h>
#include <mmdeviceapi.h>
#include <wrl.h>


namespace {
using namespace Microsoft::WRL;

struct Event {
  explicit Event(BOOL manual) : handle(CreateEventW(nullptr, manual, FALSE, nullptr)) {}
  ~Event() { if (handle) CloseHandle(handle); }
  Event(const Event&) = delete;
  Event& operator=(const Event&) = delete;
  HANDLE handle;
};

// COM can complete after cancellation. Own the event here and never retain
// the bridge, window, session or a pointer to the worker's stack.
class Activation final : public RuntimeClass<RuntimeClassFlags<ClassicCom>,
    IActivateAudioInterfaceCompletionHandler, FtmBase> {
 public:
  Event ready{TRUE};
  STDMETHODIMP ActivateCompleted(IActivateAudioInterfaceAsyncOperation*) override {
    SetEvent(ready.handle);
    return S_OK;
  }
};

bool WaitFor(HANDLE cancel, HANDLE owner, HANDLE ready, DWORD timeout) {
  HANDLE events[] = {cancel, owner, ready};
  return WaitForMultipleObjects(3, events, FALSE, timeout) == WAIT_OBJECT_0 + 2;
}

void Capture(AudioMeterPage* page, HANDLE cancel, HANDLE owner) {
  // Probe the virtual device itself. Never fall back to endpoint capture.
  AUDIOCLIENT_ACTIVATION_PARAMS config{};
  config.ActivationType = AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK;
  config.ProcessLoopbackParams = AUDIOCLIENT_PROCESS_LOOPBACK_PARAMS{
      page->process_id, PROCESS_LOOPBACK_MODE_INCLUDE_TARGET_PROCESS_TREE};
  PROPVARIANT args{};
  args.vt = VT_BLOB;
  args.blob.cbSize = sizeof(config);
  args.blob.pBlobData = reinterpret_cast<BYTE*>(&config);
  auto completion = Make<Activation>();
  ComPtr<IActivateAudioInterfaceAsyncOperation> operation;
  if (!completion || !completion->ready.handle ||
      FAILED(ActivateAudioInterfaceAsync(VIRTUAL_AUDIO_DEVICE_PROCESS_LOOPBACK,
          __uuidof(IAudioClient), &args, completion.Get(), &operation)) ||
      !WaitFor(cancel, owner, completion->ready.handle, 4000)) return;

  HRESULT status = E_FAIL;
  ComPtr<IUnknown> unknown;
  ComPtr<IAudioClient> client;
  if (FAILED(operation->GetActivateResult(&status, &unknown)) || FAILED(status) ||
      !unknown || FAILED(unknown.As(&client))) return;

  WAVEFORMATEX format{WAVE_FORMAT_PCM, 2, 48000, 192000, 4, 16, 0};
  constexpr DWORD flags = AUDCLNT_STREAMFLAGS_LOOPBACK |
      AUDCLNT_STREAMFLAGS_EVENTCALLBACK | AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM;
  Event packet(FALSE);
  ComPtr<IAudioCaptureClient> input;
  if (!packet.handle ||
      FAILED(client->Initialize(AUDCLNT_SHAREMODE_SHARED, flags,
                                 0, 0, &format, nullptr)) ||
      FAILED(client->SetEventHandle(packet.handle)) ||
      FAILED(client->GetService(IID_PPV_ARGS(&input))) ||
      FAILED(client->Start())) return;

  InterlockedExchange(&page->level, 0);
  AudioEnergy energy;
  UINT32 pending = 0;
  bool running = true;
  while (running && WaitFor(cancel, owner, packet.handle, INFINITE)) {
    while (WaitForSingleObject(cancel, 0) == WAIT_TIMEOUT) {
      BYTE* pcm = nullptr;
      UINT32 frames = 0;
      DWORD packet_flags = 0;
      const HRESULT hr = input->GetBuffer(&pcm, &frames, &packet_flags, nullptr, nullptr);
      if (hr == AUDCLNT_S_BUFFER_EMPTY) break;
      if (FAILED(hr)) {
        running = false;
        break;
      }
      if (packet_flags & AUDCLNT_BUFFERFLAGS_DATA_DISCONTINUITY) {
        pending = 0;
        energy = {};
      }
      // Audio time, not the worker's scheduling jitter, defines each window.
      const auto* data = (packet_flags & AUDCLNT_BUFFERFLAGS_SILENT)
          ? nullptr : reinterpret_cast<const int16_t*>(pcm);
      constexpr UINT32 window = 960;  // 20 ms of stereo frames at 48 kHz.
      for (UINT32 start = 0; start < frames;) {
        const UINT32 count = (std::min)(frames - start, window - pending);
        energy.Accumulate(data ? data + start * 2 : nullptr, count);
        start += count;
        pending += count;
        if (pending == window) {
          const double level = energy.FinishWindow();
          InterlockedExchange(&page->level, static_cast<LONG>(level * 1000000.0));
          if (energy.onset()) InterlockedIncrement(&page->onsets);
          pending = 0;
        }
      }
      if (FAILED(input->ReleaseBuffer(frames))) {
        running = false;
        break;
      }
    }
  }
  client->Stop();
}

}  // namespace

// This helper runs only for the lifetime of a visualization. On Windows
// 19045 WASAPI retained handles after repeated process-loopback starts, even
// after Stop/Reset and releasing every COM reference. Process exit reclaims
// those resources as well. The owner handle also covers unexpected app exit.
int WINAPI wWinMain(HINSTANCE, HINSTANCE, PWSTR, int) {
  const HANDLE mapping = GetStdHandle(STD_INPUT_HANDLE);
  const HANDLE cancel = GetStdHandle(STD_OUTPUT_HANDLE);
  const HANDLE owner = GetStdHandle(STD_ERROR_HANDLE);
  auto* page = static_cast<AudioMeterPage*>(
      MapViewOfFile(mapping, FILE_MAP_WRITE, 0, 0, sizeof(AudioMeterPage)));
  if (!page) return 1;
  if (page->process_id && WaitForSingleObject(cancel, 0) == WAIT_TIMEOUT &&
      WaitForSingleObject(owner, 0) == WAIT_TIMEOUT &&
      SUCCEEDED(CoInitializeEx(nullptr, COINIT_MULTITHREADED))) {
    Capture(page, cancel, owner);
    CoUninitialize();
  }
  InterlockedExchange(&page->level, -1);
  UnmapViewOfFile(page);
  return 0;
}
