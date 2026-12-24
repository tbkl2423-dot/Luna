#ifndef RUNNER_GLOBAL_HOTKEYS_H_
#define RUNNER_GLOBAL_HOTKEYS_H_

#include <windows.h>

#include <map>
#include <optional>
#include <string>
#include <vector>

struct GlobalHotkeySpec {
  int id = 0;
  std::string action;
  UINT modifiers = 0;
  UINT vk_code = 0;
};

// Manages Win32 RegisterHotKey / UnregisterHotKey registrations tied to the
// main FlutterWindow HWND. All methods must be called on the UI thread.
class GlobalHotkeysManager {
 public:
  GlobalHotkeysManager() = default;
  ~GlobalHotkeysManager();

  GlobalHotkeysManager(const GlobalHotkeysManager&) = delete;
  GlobalHotkeysManager& operator=(const GlobalHotkeysManager&) = delete;

  // Atomically unregisters any previous bindings, then registers |specs| if
  // |enabled| is true. Returns action identifiers that Windows rejected
  // (for example, when already claimed by another application).
  std::vector<std::string> SetBindings(
      HWND hwnd,
      bool enabled,
      const std::vector<GlobalHotkeySpec>& specs);

  // Unregisters every active hotkey and clears the internal map.
  void UnregisterAll();

  // Resolves a WM_HOTKEY identifier back to its action string.
  std::optional<std::string> ActionForId(int id) const;

 private:
  HWND hwnd_ = nullptr;
  std::map<int, std::string> registered_actions_;
};

#endif  // RUNNER_GLOBAL_HOTKEYS_H_
