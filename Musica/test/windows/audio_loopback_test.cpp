// Link with audio_loopback.cpp, audio_energy.cpp and ole32.lib next to SonaAudioMeter.exe.
#include "audio_loopback.h"

#include <cassert>
#include <cmath>
#include <cstdio>

double Tone(double frequency) {
  AudioEnergy energy;
  for (int i = 0; i < 4800; ++i) {
    const double angle = 6.283185307179586 * frequency * i / 48000.0;
    const int16_t sample = static_cast<int16_t>(4500 * std::sin(angle));
    const int16_t stereo[] = {sample, static_cast<int16_t>(-sample)};
    energy.Accumulate(stereo, 1);
  }
  return energy.FinishWindow();
}

// Feed the same 20 ms windows as the capture helper, with opposite
// channel polarity to catch accidental mono cancellation.
int Attacks(double frequency, int period, int duration) {
  AudioEnergy meter;
  int beats = 0;
  for (int frame = 0; frame < 200; ++frame) {
    if (frame % period < duration) {
      for (int i = 0; i < 960; ++i) {
        const double angle = 6.283185307179586 * frequency *
            (frame * 960 + i) / 48000.0;
        const auto sample = static_cast<int16_t>(1800 * std::sin(angle));
        const int16_t stereo[] = {sample, static_cast<int16_t>(-sample)};
        meter.Accumulate(stereo, 1);
      }
    } else {
      meter.Accumulate(nullptr, 960);
    }
    meter.FinishWindow();
    if (meter.onset()) ++beats;
  }
  return beats;
}

int main() {
  assert(Attacks(60, 25, 5) == 8);
  assert(Attacks(60, 20, 4) == 10);
  assert(Attacks(60, 200, 200) == 1);
  assert(Attacks(3500, 25, 5) == 0);
  assert(Attacks(60, 5, 2) == 20);
  std::puts("120/150 BPM, sustained bass, treble and double-trigger checks OK");
  AudioEnergy energy;
  energy.Accumulate(nullptr, 480);
  assert(energy.FinishWindow() == 0);
  const int16_t dither[] = {1, -1};
  energy.Accumulate(dither, 1);
  assert(energy.FinishWindow() == 0);
  const double bass = Tone(60);
  const double high = Tone(3500);
  assert(high > 0.1 && bass > 2 * high && bass < 1);
  const int16_t loud[] = {32767, -32768};
  energy.Accumulate(loud, 1);
  assert(energy.FinishWindow() == 1.0);
  assert(energy.FinishWindow() == 0.0);
  std::printf("60 Hz %.3f, 3500 Hz %.3f, silence and saturation OK\n", bass, high);

  assert(GetFileAttributesW(L"SonaAudioMeter.exe") != INVALID_FILE_ATTRIBUTES);
  assert(SUCCEEDED(CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED)));
  AudioLoopback meter;
  assert(meter.Read(0) < 0);
  // Target this silent test process only. Other applications must never leak in.
  const DWORD pid = GetCurrentProcessId();
  for (int i = 0; i < 10; ++i) {
    meter.Read(pid);
    Sleep(2);
    meter.Stop();
  }
  meter.Read(pid);
  Sleep(4500);  // Beyond the activation timeout.
  const double result = meter.Read(pid);
  assert(result <= 0);
  assert(meter.Onsets() == 0);
  meter.Stop();
  meter.Stop();
  std::puts(result < 0 ? "Unsupported/unavailable: clean fallback" :
                         "Process loopback active: silent target isolated");
  // Warm up COM before comparing, then allow asynchronous completions to drain.
  Sleep(500);
  DWORD before = 0;
  DWORD after = 0;
  assert(GetProcessHandleCount(GetCurrentProcess(), &before));
  for (int i = 0; i < 30; ++i) {
    meter.Read(pid);
    Sleep(60);
    meter.Stop();
  }
  Sleep(500);
  assert(GetProcessHandleCount(GetCurrentProcess(), &after));
  std::printf("Process handles before/after 30 cycles: %lu/%lu\n", before, after);
  assert(after == before);
  CoUninitialize();
  return 0;
}
