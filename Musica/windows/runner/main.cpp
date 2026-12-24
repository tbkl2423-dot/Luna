#include <flutter/dart_project.h>
#include <flutter/flutter_view_controller.h>
#include <ole2.h>
#include <windows.h>

#include "flutter_window.h"
#include "utils.h"

int APIENTRY wWinMain(_In_ HINSTANCE instance, _In_opt_ HINSTANCE prev,
                      _In_ wchar_t *command_line, _In_ int show_command) {
  // Attach to console when present (e.g., 'flutter run') or create a
  // new console when running with a debugger.
  if (!::AttachConsole(ATTACH_PARENT_PROCESS) && ::IsDebuggerPresent()) {
    CreateAndAttachConsole();
  }

  // Initialize OLE/COM STA so native file drag-and-drop (IDropTarget) and
  // WebView2/plugins work on the UI thread.
  ::OleInitialize(nullptr);

  flutter::DartProject project(L"data");

  std::vector<std::string> command_line_arguments =
      GetCommandLineArguments();

  // Luna: las piezas sueltas sobre el escritorio de Moon.
  bool escritorio = false;
  for (const auto& arg : command_line_arguments) {
    if (arg == "--escritorio") escritorio = true;
  }

  // Una sola en el escritorio: dos sonarian a la vez.
  if (escritorio) {
    ::CreateMutexW(nullptr, FALSE, L"Local\\LunaMusicaEscritorio");
    if (::GetLastError() == ERROR_ALREADY_EXISTS) {
      ::OleUninitialize();
      return EXIT_SUCCESS;
    }
  }

  project.set_dart_entrypoint_arguments(std::move(command_line_arguments));

  {
    FlutterWindow window(project);
    window.SetEscritorio(escritorio);
    Win32Window::Point origin(10, 10);
    Win32Window::Size size(1280, 720);
    if (!window.Create(L"Luna Musica", origin, size)) {
      ::OleUninitialize();
      return EXIT_FAILURE;
    }
    window.SetQuitOnClose(true);

    ::MSG msg;
    while (::GetMessage(&msg, nullptr, 0, 0)) {
      ::TranslateMessage(&msg);
      ::DispatchMessage(&msg);
    }
  }

  ::OleUninitialize();
  return EXIT_SUCCESS;
}
