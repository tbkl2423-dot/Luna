#pragma once

#include <windows.h>

#include <cstdint>

// Stereo PCM16, 48 kHz. Keep only filter history and accumulated power.
class AudioEnergy {
 public:
  void Accumulate(const int16_t* pcm, UINT32 frames);
  double FinishWindow();
  bool onset() const { return onset_; }

 private:
  double low_[2] = {};
  double sub_[2] = {};
  double filtered_ = 0;
  double baseline_ = 0;
  double previous_ = 0;
  double refractory_ = 0;
  bool onset_ = false;
  double power_ = 0;
  double bass_ = 0;
  uint32_t samples_ = 0;
};

// Shared by the two processes through an anonymous mapping. No PCM leaves
// the worker. Level is a fixed-point value in [0, 1000000].
struct AudioMeterPage {
  DWORD process_id;
  LONG level;
  LONG onsets;
};

class AudioLoopback {
 public:
  AudioLoopback() = default;
  ~AudioLoopback() { Stop(); }
  AudioLoopback(const AudioLoopback&) = delete;
  AudioLoopback& operator=(const AudioLoopback&) = delete;

  // Called on the runner thread. -1 means the device is unavailable.
  double Read(DWORD process_id);
  LONG Onsets() const;
  void Stop();

 private:
  bool Start(DWORD process_id);
  HANDLE cancel_ = nullptr;
  HANDLE worker_ = nullptr;
  AudioMeterPage* page_ = nullptr;
};
