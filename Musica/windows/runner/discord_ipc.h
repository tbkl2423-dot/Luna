#ifndef RUNNER_DISCORD_IPC_H_
#define RUNNER_DISCORD_IPC_H_

#include <windows.h>

#include <atomic>
#include <condition_variable>
#include <cstdint>
#include <mutex>
#include <string>
#include <thread>

// Lightweight Win32 Named Pipe client for Discord local IPC
// (\\.\pipe\discord-ipc-0..9) with zero external SDK DLL dependencies.
// All pipe I/O and reconnect backoff happen on a single worker thread so the
// Win32 / Flutter UI thread never blocks even when Discord is closed or hung.
class DiscordIpcClient {
 public:
  DiscordIpcClient();
  ~DiscordIpcClient();

  DiscordIpcClient(const DiscordIpcClient&) = delete;
  DiscordIpcClient& operator=(const DiscordIpcClient&) = delete;

  void UpdateActivity(const std::string& client_id,
                      const std::string& payload_json);
  void ClearActivity(const std::string& client_id,
                     const std::string& clear_payload_json);
  void Disconnect();
  void Shutdown();
  bool IsConnected() const;

 private:
  void WorkerLoop();
  bool EnsureConnected(const std::string& client_id);
  void ClosePipeLocked(bool send_close_frame);
  bool WriteFrame(uint32_t opcode, const std::string& json_payload);
  bool ReadFrame(uint32_t* out_opcode, std::string* out_payload);
  bool DrainIncomingFrames();
  static std::string EscapeJsonString(const std::string& input);

  mutable std::mutex mutex_;
  std::condition_variable cv_;
  std::thread worker_;
  bool started_ = false;
  bool stopping_ = false;

  bool desired_connected_ = false;
  std::string desired_client_id_;
  std::string pending_payload_;
  bool has_pending_payload_ = false;
  bool clear_requested_ = false;
  std::string clear_payload_;

  HANDLE pipe_ = INVALID_HANDLE_VALUE;
  std::string connected_client_id_;
  std::atomic<bool> is_connected_{false};
};

#endif  // RUNNER_DISCORD_IPC_H_
