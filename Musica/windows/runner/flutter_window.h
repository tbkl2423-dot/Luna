#ifndef RUNNER_FLUTTER_WINDOW_H_
#define RUNNER_FLUTTER_WINDOW_H_

#include <flutter/dart_project.h>
#include <flutter/encodable_value.h>
#include <flutter/flutter_view_controller.h>
#include <flutter/method_channel.h>

#include <memory>
#include <optional>
#include <string>

#include "google_auth_window.h"
#include "audio_loopback.h"
#include "discord_ipc.h"
#include "global_hotkeys.h"
#include "win32_window.h"

class WindowFileDropTarget;

// A window that does nothing but host a Flutter view.
class FlutterWindow : public Win32Window {
 public:
  // Creates a new FlutterWindow hosting a Flutter view running |project|.
  explicit FlutterWindow(const flutter::DartProject& project);
  virtual ~FlutterWindow();

 protected:
  // Win32Window:
  bool OnCreate() override;
  void OnDestroy() override;
  LRESULT MessageHandler(HWND window, UINT const message, WPARAM const wparam,
                         LPARAM const lparam) noexcept override;

 private:
  void SetupWindowChannel();
  void SetupGoogleAuthChannel();
  void SetupDiscordRpcChannel();
  void SetupGlobalHotkeysChannel();
  void SetupFileDropTarget();
  void TeardownFileDropTarget();
  void SetFullscreen(bool fullscreen);
  std::optional<std::string> PickImageFile();

  // The project to run.
  flutter::DartProject project_;

  // The Flutter instance hosted by this window.
  std::unique_ptr<flutter::FlutterViewController> flutter_controller_;

  // Native window control channel (F11 borderless fullscreen toggle).
  std::unique_ptr<flutter::MethodChannel<flutter::EncodableValue>>
      window_channel_;
  std::unique_ptr<flutter::MethodChannel<flutter::EncodableValue>>
      meter_channel_;
  AudioLoopback local_meter_;
  std::unique_ptr<flutter::MethodChannel<flutter::EncodableValue>>
      escritorio_channel_;

  // Native WebView2 Google Account Chooser & Sign-In channel.
  std::unique_ptr<flutter::MethodChannel<flutter::EncodableValue>>
      google_auth_channel_;
  std::unique_ptr<GoogleAuthWindow> google_auth_window_;

  // Native Win32 Named Pipe Discord Rich Presence channel.
  std::unique_ptr<flutter::MethodChannel<flutter::EncodableValue>>
      discord_rpc_channel_;
  DiscordIpcClient discord_ipc_;

  // Native Win32 RegisterHotKey global shortcuts channel.
  std::unique_ptr<flutter::MethodChannel<flutter::EncodableValue>>
      global_hotkeys_channel_;
  GlobalHotkeysManager global_hotkeys_;

  // Native OLE IDropTarget for dragging local/browser images & GIFs into Sona dialogs.
  HWND drop_target_hwnd_ = nullptr;
  WindowFileDropTarget* drop_target_ = nullptr;
  HWND frame_drop_target_hwnd_ = nullptr;
  WindowFileDropTarget* frame_drop_target_ = nullptr;

  bool is_fullscreen_ = false;
  bool saved_was_maximized_ = false;
  WINDOWPLACEMENT saved_window_placement_ = {sizeof(WINDOWPLACEMENT)};
  LONG_PTR saved_style_ = 0;
  LONG_PTR saved_ex_style_ = 0;
};

#endif  // RUNNER_FLUTTER_WINDOW_H_
