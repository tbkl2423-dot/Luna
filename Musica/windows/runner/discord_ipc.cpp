#include "discord_ipc.h"

#include <algorithm>
#include <chrono>
#include <cstring>
#include <vector>

namespace {

constexpr uint32_t kOpcodeHandshake = 0;
constexpr uint32_t kOpcodeFrame = 1;
constexpr uint32_t kOpcodeClose = 2;
constexpr uint32_t kOpcodePing = 3;
constexpr uint32_t kOpcodePong = 4;

constexpr uint32_t kMaxFrameBytes = 1024 * 1024;
constexpr int kInitialBackoffMs = 2000;
constexpr int kMaxBackoffMs = 30000;

void WriteLeUint32(uint8_t* dst, uint32_t value) {
  dst[0] = static_cast<uint8_t>(value & 0xFF);
  dst[1] = static_cast<uint8_t>((value >> 8) & 0xFF);
  dst[2] = static_cast<uint8_t>((value >> 16) & 0xFF);
  dst[3] = static_cast<uint8_t>((value >> 24) & 0xFF);
}

uint32_t ReadLeUint32(const uint8_t* src) {
  return static_cast<uint32_t>(src[0]) |
         (static_cast<uint32_t>(src[1]) << 8) |
         (static_cast<uint32_t>(src[2]) << 16) |
         (static_cast<uint32_t>(src[3]) << 24);
}

bool WriteAllBytes(HANDLE pipe, const uint8_t* data, size_t size) {
  size_t written_total = 0;
  while (written_total < size) {
    const DWORD chunk = static_cast<DWORD>(
        (std::min)(size - written_total, static_cast<size_t>(65536)));
    DWORD written = 0;
    if (!::WriteFile(pipe, data + written_total, chunk, &written, nullptr) ||
        written == 0) {
      return false;
    }
    written_total += written;
  }
  return true;
}

bool ReadExactBytes(HANDLE pipe, uint8_t* dst, size_t size) {
  size_t read_total = 0;
  while (read_total < size) {
    const DWORD chunk = static_cast<DWORD>(
        (std::min)(size - read_total, static_cast<size_t>(65536)));
    DWORD got = 0;
    if (!::ReadFile(pipe, dst + read_total, chunk, &got, nullptr) || got == 0) {
      return false;
    }
    read_total += got;
  }
  return true;
}

}  // namespace

DiscordIpcClient::DiscordIpcClient() = default;

DiscordIpcClient::~DiscordIpcClient() { Shutdown(); }

bool DiscordIpcClient::IsConnected() const { return is_connected_.load(); }

std::string DiscordIpcClient::EscapeJsonString(const std::string& input) {
  std::string out;
  out.reserve(input.size() + 8);
  for (unsigned char ch : input) {
    switch (ch) {
      case '"':
        out.append("\\\"");
        break;
      case '\\':
        out.append("\\\\");
        break;
      case '\b':
        out.append("\\b");
        break;
      case '\f':
        out.append("\\f");
        break;
      case '\n':
        out.append("\\n");
        break;
      case '\r':
        out.append("\\r");
        break;
      case '\t':
        out.append("\\t");
        break;
      default:
        if (ch >= 0x20) {
          out.push_back(static_cast<char>(ch));
        }
        break;
    }
  }
  return out;
}

void DiscordIpcClient::UpdateActivity(const std::string& client_id,
                                      const std::string& payload_json) {
  if (client_id.empty() || payload_json.empty()) return;
  std::lock_guard<std::mutex> lock(mutex_);
  if (stopping_) return;
  if (!started_) {
    started_ = true;
    worker_ = std::thread(&DiscordIpcClient::WorkerLoop, this);
  }
  desired_connected_ = true;
  desired_client_id_ = client_id;
  pending_payload_ = payload_json;
  has_pending_payload_ = true;
  clear_requested_ = false;
  cv_.notify_one();
}

void DiscordIpcClient::ClearActivity(const std::string& client_id,
                                     const std::string& clear_payload_json) {
  std::lock_guard<std::mutex> lock(mutex_);
  if (stopping_ || !started_) return;
  if (!client_id.empty()) {
    desired_client_id_ = client_id;
  }
  has_pending_payload_ = false;
  pending_payload_.clear();
  clear_requested_ = true;
  clear_payload_ = clear_payload_json;
  cv_.notify_one();
}

void DiscordIpcClient::Disconnect() {
  std::lock_guard<std::mutex> lock(mutex_);
  if (!started_) return;
  desired_connected_ = false;
  has_pending_payload_ = false;
  pending_payload_.clear();
  clear_requested_ = false;
  clear_payload_.clear();
  cv_.notify_one();
}

void DiscordIpcClient::Shutdown() {
  {
    std::lock_guard<std::mutex> lock(mutex_);
    if (!started_) return;
    stopping_ = true;
    desired_connected_ = false;
    has_pending_payload_ = false;
    cv_.notify_one();
  }
  if (worker_.joinable()) {
    worker_.join();
  }
  std::lock_guard<std::mutex> lock(mutex_);
  started_ = false;
  stopping_ = false;
}

bool DiscordIpcClient::WriteFrame(uint32_t opcode,
                                  const std::string& json_payload) {
  if (pipe_ == INVALID_HANDLE_VALUE) return false;
  if (json_payload.size() > kMaxFrameBytes) return false;
  uint8_t header[8];
  WriteLeUint32(header, opcode);
  WriteLeUint32(header + 4, static_cast<uint32_t>(json_payload.size()));
  if (!WriteAllBytes(pipe_, header, sizeof(header))) return false;
  if (!json_payload.empty() &&
      !WriteAllBytes(pipe_,
                     reinterpret_cast<const uint8_t*>(json_payload.data()),
                     json_payload.size())) {
    return false;
  }
  return true;
}

bool DiscordIpcClient::ReadFrame(uint32_t* out_opcode,
                                 std::string* out_payload) {
  if (pipe_ == INVALID_HANDLE_VALUE) return false;
  uint8_t header[8];
  if (!ReadExactBytes(pipe_, header, sizeof(header))) return false;
  const uint32_t opcode = ReadLeUint32(header);
  const uint32_t length = ReadLeUint32(header + 4);
  if (length > kMaxFrameBytes) return false;

  std::string body(length, '\0');
  if (length > 0 &&
      !ReadExactBytes(pipe_, reinterpret_cast<uint8_t*>(body.data()), length)) {
    return false;
  }
  if (out_opcode) *out_opcode = opcode;
  if (out_payload) *out_payload = std::move(body);
  return true;
}

bool DiscordIpcClient::DrainIncomingFrames() {
  if (pipe_ == INVALID_HANDLE_VALUE) return false;
  while (true) {
    DWORD available = 0;
    if (!::PeekNamedPipe(pipe_, nullptr, 0, nullptr, &available, nullptr)) {
      return false;
    }
    if (available < 8) {
      return true;
    }
    uint32_t opcode = 0;
    std::string payload;
    if (!ReadFrame(&opcode, &payload)) {
      return false;
    }
    if (opcode == kOpcodeClose) {
      return false;
    }
    if (opcode == kOpcodePing) {
      if (!WriteFrame(kOpcodePong, payload)) {
        return false;
      }
    }
  }
}

void DiscordIpcClient::ClosePipeLocked(bool send_close_frame) {
  if (pipe_ != INVALID_HANDLE_VALUE) {
    if (send_close_frame) {
      WriteFrame(kOpcodeClose, "{}");
    }
    ::CloseHandle(pipe_);
    pipe_ = INVALID_HANDLE_VALUE;
  }
  connected_client_id_.clear();
  is_connected_.store(false);
}

bool DiscordIpcClient::EnsureConnected(const std::string& client_id) {
  if (pipe_ != INVALID_HANDLE_VALUE && connected_client_id_ == client_id) {
    if (DrainIncomingFrames()) {
      return true;
    }
    ClosePipeLocked(/*send_close_frame=*/false);
  } else if (pipe_ != INVALID_HANDLE_VALUE) {
    ClosePipeLocked(/*send_close_frame=*/true);
  }

  for (int i = 0; i < 10; ++i) {
    const std::wstring pipe_name =
        L"\\\\.\\pipe\\discord-ipc-" + std::to_wstring(i);
    HANDLE candidate = ::CreateFileW(
        pipe_name.c_str(), GENERIC_READ | GENERIC_WRITE, 0, nullptr,
        OPEN_EXISTING, 0, nullptr);
    if (candidate == INVALID_HANDLE_VALUE) {
      continue;
    }

    DWORD mode = PIPE_READMODE_BYTE;
    ::SetNamedPipeHandleState(candidate, &mode, nullptr, nullptr);
    pipe_ = candidate;

    const std::string handshake =
        std::string("{\"v\":1,\"client_id\":\"") +
        EscapeJsonString(client_id) + "\"}";
    if (!WriteFrame(kOpcodeHandshake, handshake)) {
      ClosePipeLocked(/*send_close_frame=*/false);
      continue;
    }

    // Wait briefly (up to 1s) for Discord's READY handshake response without
    // hanging forever on a wedged pipe.
    bool got_reply = false;
    for (int wait_iter = 0; wait_iter < 40; ++wait_iter) {
      DWORD avail = 0;
      if (!::PeekNamedPipe(pipe_, nullptr, 0, nullptr, &avail, nullptr)) {
        break;
      }
      if (avail >= 8) {
        uint32_t op = 0;
        std::string reply;
        if (ReadFrame(&op, &reply) && op == kOpcodeFrame) {
          got_reply = true;
        }
        break;
      }
      ::Sleep(25);
    }

    if (got_reply) {
      connected_client_id_ = client_id;
      is_connected_.store(true);
      return true;
    }
    ClosePipeLocked(/*send_close_frame=*/false);
  }

  return false;
}

void DiscordIpcClient::WorkerLoop() {
  int backoff_ms = kInitialBackoffMs;
  std::string last_sent_payload;

  while (true) {
    bool stopping = false;
    bool desired = false;
    std::string client_id;
    bool has_payload = false;
    std::string payload;
    bool do_clear = false;
    std::string clear_payload;

    {
      std::unique_lock<std::mutex> lock(mutex_);
      if (!stopping_ && !has_pending_payload_ && !clear_requested_) {
        const auto wait_time =
            is_connected_.load()
                ? std::chrono::milliseconds(1500)
                : (desired_connected_ ? std::chrono::milliseconds(backoff_ms)
                                      : std::chrono::milliseconds(5000));
        cv_.wait_for(lock, wait_time, [&]() {
          return stopping_ || has_pending_payload_ || clear_requested_ ||
                 (!desired_connected_ && is_connected_.load());
        });
      }
      stopping = stopping_;
      desired = desired_connected_;
      client_id = desired_client_id_;
      has_payload = has_pending_payload_;
      if (has_payload) {
        payload = pending_payload_;
        has_pending_payload_ = false;
      }
      do_clear = clear_requested_;
      if (do_clear) {
        clear_payload = clear_payload_;
        clear_requested_ = false;
      }
    }

    if (stopping) {
      if (pipe_ != INVALID_HANDLE_VALUE && !clear_payload.empty()) {
        WriteFrame(kOpcodeFrame, clear_payload);
      }
      ClosePipeLocked(/*send_close_frame=*/true);
      return;
    }

    if (!desired) {
      last_sent_payload.clear();
      if (pipe_ != INVALID_HANDLE_VALUE) {
        if (do_clear && !clear_payload.empty()) {
          WriteFrame(kOpcodeFrame, clear_payload);
        }
        ClosePipeLocked(/*send_close_frame=*/true);
      }
      backoff_ms = kInitialBackoffMs;
      continue;
    }

    if (do_clear) {
      last_sent_payload.clear();
      if (pipe_ != INVALID_HANDLE_VALUE) {
        if (!clear_payload.empty() && !WriteFrame(kOpcodeFrame, clear_payload)) {
          ClosePipeLocked(/*send_close_frame=*/false);
        } else if (!DrainIncomingFrames()) {
          ClosePipeLocked(/*send_close_frame=*/false);
        }
      }
      continue;
    }

    if (has_payload) {
      last_sent_payload = payload;
    }

    if (client_id.empty()) {
      continue;
    }

    if (!EnsureConnected(client_id)) {
      backoff_ms = (std::min)(backoff_ms * 2, kMaxBackoffMs);
      continue;
    }

    // Connected cleanly: reset exponential backoff and send latest activity.
    const bool just_reconnected = backoff_ms > kInitialBackoffMs;
    backoff_ms = kInitialBackoffMs;

    if (has_payload || (just_reconnected && !last_sent_payload.empty())) {
      if (!WriteFrame(kOpcodeFrame, last_sent_payload) ||
          !DrainIncomingFrames()) {
        ClosePipeLocked(/*send_close_frame=*/false);
        backoff_ms = (std::min)(backoff_ms * 2, kMaxBackoffMs);
      }
    } else if (!DrainIncomingFrames()) {
      ClosePipeLocked(/*send_close_frame=*/false);
    }
  }
}
