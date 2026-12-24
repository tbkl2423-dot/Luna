#ifndef RUNNER_GOOGLE_AUTH_WINDOW_H_
#define RUNNER_GOOGLE_AUTH_WINDOW_H_

#include <WebView2.h>
#include <flutter/encodable_value.h>
#include <flutter/method_result.h>
#include <windows.h>
#include <wrl.h>

#include <memory>
#include <string>

// Native Win32 + Microsoft Edge WebView2 sign-in window that loads Google's
// Account Chooser for YouTube Music, captures the resulting music.youtube.com
// cookies (including HttpOnly) plus active SESSION_INDEX / DELEGATED_SESSION_ID,
// and resolves the pending Flutter MethodChannel result on the main UI thread.
//
// IMPORTANT:
// - NEVER call PostQuitMessage(0) from this popup window.
// - NEVER call controller_->Close() or DestroyWindow() synchronously inside
//   a WebView2 COM callback; always defer teardown via PostMessageW(WM_APP+1).
class GoogleAuthWindow {
 public:
  GoogleAuthWindow();
  ~GoogleAuthWindow();

  GoogleAuthWindow(const GoogleAuthWindow&) = delete;
  GoogleAuthWindow& operator=(const GoogleAuthWindow&) = delete;

  // Opens (or focuses) the Google Sign-In window centered over |owner_hwnd|.
  void Launch(
      HWND owner_hwnd,
      const std::string& title_utf8,
      std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result);

  // Immediately closes any open sign-in window and cancels its pending result
  // (used when the parent FlutterWindow is shutting down).
  void Close();

  bool IsOpen() const { return hwnd_ != nullptr; }

 private:
  static constexpr UINT_PTR kExtractionTimerId = 101;
  static constexpr UINT kMsgDeferredClose = WM_APP + 1;
  static constexpr int kMaxExtractionRetries = 30;

  struct DeferredCompletion {
    enum class Kind { kNone, kSuccess, kCancelled, kError };

    Kind kind = Kind::kNone;
    std::string cookie_header;
    std::string auth_user;
    std::string page_id;
    std::string error_code;
    std::string error_message;
    std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result;
  };

  static LRESULT CALLBACK WndProc(HWND hwnd,
                                  UINT message,
                                  WPARAM wparam,
                                  LPARAM lparam) noexcept;
  LRESULT HandleMessage(HWND hwnd,
                        UINT message,
                        WPARAM wparam,
                        LPARAM lparam) noexcept;

  static bool EnsureWindowClassRegistered();
  static void LogStep(const wchar_t* step, const std::wstring& detail = L"");
  static void ResetLogFile();
  static std::wstring ResolveLogFilePath();
  static std::wstring Utf8ToWide(const std::string& utf8);
  static std::string WideToUtf8(const std::wstring& wide);
  static std::wstring ResolveUserDataFolder();
  static bool IsYouTubeMusicUrl(const std::wstring& url);
  static std::string ExtractAuthUserFromUrl(const std::wstring& url);
  static std::string ExtractJsonStringField(const std::string& json,
                                            const std::string& key);
  static int ExtractJsonBoolField(const std::string& json,
                                  const std::string& key);

  void InitializeWebView();
  void ClearYouTubeCookiesAndNavigate();
  void ResizeWebView();
  void ObserveNavigationUrl(const std::wstring& url, const wchar_t* event_name);
  void OnNavigationCompleted(const std::wstring& url);
  void ScheduleExtractionRetry(UINT delay_ms);
  void BeginSessionExtraction();
  void CollectCookiesAndFinish(const std::string& auth_user,
                               const std::string& page_id,
                               int logged_in_flag);

  // Schedules single-shot completion + deferred teardown via PostMessageW.
  // Safe to invoke from any WebView2 COM callback.
  void ScheduleCompletionSuccess(const std::string& cookie_header,
                                 const std::string& auth_user,
                                 const std::string& page_id);
  void ScheduleCompletionCancelled();
  void ScheduleCompletionError(const std::string& code,
                               const std::string& message);
  void PostDeferredClose();

  // Executes on the main Win32 message loop tick (outside COM callbacks).
  void PerformDeferredTeardown();
  void DispatchCompletion(DeferredCompletion completion);
  void CleanupWebViewResources();
  void RestoreOwnerFocus();

  HWND hwnd_ = nullptr;
  HWND owner_hwnd_ = nullptr;
  std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>>
      pending_result_;
  DeferredCompletion deferred_completion_;
  std::shared_ptr<bool> session_alive_;

  Microsoft::WRL::ComPtr<ICoreWebView2Environment> environment_;
  Microsoft::WRL::ComPtr<ICoreWebView2Controller> controller_;
  Microsoft::WRL::ComPtr<ICoreWebView2> webview_;

  EventRegistrationToken nav_start_token_ = {};
  bool has_nav_start_token_ = false;
  EventRegistrationToken nav_token_ = {};
  bool has_nav_token_ = false;
  EventRegistrationToken src_token_ = {};
  bool has_src_token_ = false;

  std::wstring last_music_url_;
  std::string chosen_auth_user_;
  bool forced_authuser_redirect_ = false;
  bool session_completed_ = false;
  bool teardown_posted_ = false;
  bool extraction_in_flight_ = false;
  int extraction_retries_ = 0;
};

#endif  // RUNNER_GOOGLE_AUTH_WINDOW_H_
