#include "audio_loopback.h"

#include <algorithm>
#include <cmath>

void AudioEnergy::Accumulate(const int16_t* pcm, UINT32 frames) {
  // Independent one-pole 150 Hz filters avoid phase cancellation in stereo.
  constexpr double alpha = 0.019443443853743;
  for (UINT32 i = 0; i < frames * 2; ++i) {
    const double sample = pcm ? pcm[i] / 32768.0 : 0.0;
    double& low = low_[i & 1];
    low += alpha * (sample - low);
    double& sub = sub_[i & 1];
    sub += alpha * (low - sub);
    filtered_ += sub * sub;
    power_ += sample * sample;
    bass_ += low * low;
  }
  samples_ += frames * 2;
}

double AudioEnergy::FinishWindow() {
  onset_ = false;
  if (!samples_) return 0;
  const double rms = std::sqrt(power_ / samples_);
  const double low = std::sqrt(bass_ / samples_);
  // Compare bass attacks to both the previous window and a slower
  // envelope. A steady tone and loud upper harmonics should not retrigger.
  const double seconds = samples_ / 96000.0;
  const double bass = std::sqrt(filtered_ / samples_);
  refractory_ = std::max(0.0, refractory_ - seconds);
  onset_ = refractory_ == 0 && bass > 0.0015 && bass > rms * .18 &&
           bass > baseline_ * 1.42 && bass > previous_ * 1.14;
  if (onset_) refractory_ = .165;
  baseline_ += (bass - baseline_) * (1.0 - std::exp(-seconds / .185));
  previous_ = bass;
  filtered_ = 0;
  samples_ = 0;
  power_ = bass_ = 0;
  // Ignore the conversion noise floor of silent PCM16 packets.
  if (rms < 0.0001) return 0;
  return std::min(1.0, 1.55 * rms + 3.2 * low);
}
