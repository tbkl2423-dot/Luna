#include "global_hotkeys.h"

namespace {

constexpr UINT kAllowedModifiersMask =
    MOD_ALT | MOD_CONTROL | MOD_SHIFT | MOD_WIN;

}  // namespace

GlobalHotkeysManager::~GlobalHotkeysManager() { UnregisterAll(); }

std::vector<std::string> GlobalHotkeysManager::SetBindings(
    HWND hwnd,
    bool enabled,
    const std::vector<GlobalHotkeySpec>& specs) {
  UnregisterAll();
  hwnd_ = hwnd;

  std::vector<std::string> failed_actions;
  if (!enabled || hwnd_ == nullptr) {
    return failed_actions;
  }

  for (const auto& spec : specs) {
    if (spec.id <= 0 || spec.vk_code == 0 || spec.action.empty()) {
      continue;
    }
    const UINT sanitized_mods =
        (spec.modifiers & kAllowedModifiersMask) | MOD_NOREPEAT;
    if (::RegisterHotKey(hwnd_, spec.id, sanitized_mods, spec.vk_code) != 0) {
      registered_actions_[spec.id] = spec.action;
    } else {
      failed_actions.push_back(spec.action);
    }
  }
  return failed_actions;
}

void GlobalHotkeysManager::UnregisterAll() {
  if (hwnd_ != nullptr) {
    for (const auto& entry : registered_actions_) {
      ::UnregisterHotKey(hwnd_, entry.first);
    }
  }
  registered_actions_.clear();
}

std::optional<std::string> GlobalHotkeysManager::ActionForId(int id) const {
  const auto it = registered_actions_.find(id);
  if (it == registered_actions_.end()) {
    return std::nullopt;
  }
  return it->second;
}
