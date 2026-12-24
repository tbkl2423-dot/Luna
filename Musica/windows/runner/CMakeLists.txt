cmake_minimum_required(VERSION 3.14)
project(runner LANGUAGES CXX)

# Define the application target. To change its name, change BINARY_NAME in the
# top-level CMakeLists.txt, not the value here, or `flutter run` will no longer
# work.
#
# Any new source files that you add to the application should be added here.
add_executable(${BINARY_NAME} WIN32
  "flutter_window.cpp"
  "google_auth_window.cpp"
  "google_auth_window.h"
  "audio_loopback.cpp"
  "audio_loopback.h"
  "discord_ipc.cpp"
  "discord_ipc.h"
  "global_hotkeys.cpp"
  "global_hotkeys.h"
  "main.cpp"
  "utils.cpp"
  "win32_window.cpp"
  "${FLUTTER_MANAGED_DIR}/generated_plugin_registrant.cc"
  "Runner.rc"
  "runner.exe.manifest"
)

add_executable(SonaAudioMeter WIN32 "audio_meter_main.cpp" "audio_energy.cpp")
apply_standard_settings(SonaAudioMeter)
target_compile_definitions(SonaAudioMeter PRIVATE "NOMINMAX")
target_link_libraries(SonaAudioMeter PRIVATE "ole32.lib" "mmdevapi.lib")
add_dependencies(${BINARY_NAME} SonaAudioMeter)

# Luna: el control remoto de la app de Apple Music. C++/WinRT necesita excepciones y C++20.
add_executable(LunaApple WIN32 "luna_apple_main.cpp")
target_compile_features(LunaApple PRIVATE cxx_std_20)
target_compile_options(LunaApple PRIVATE /W4 /EHsc /utf-8)
target_compile_definitions(LunaApple PRIVATE "NOMINMAX")
target_link_libraries(LunaApple PRIVATE "windowsapp.lib" "ole32.lib" "oleaut32.lib" "comsuppw.lib" "user32.lib" "shell32.lib" "uiautomationcore.lib")
add_dependencies(${BINARY_NAME} LunaApple)

add_executable(sona_updater WIN32 "sona_updater_main.cpp")
apply_standard_settings(sona_updater)
target_compile_definitions(sona_updater PRIVATE "NOMINMAX")
target_link_libraries(sona_updater PRIVATE "bcrypt.lib" "advapi32.lib" "shell32.lib")
add_dependencies(${BINARY_NAME} sona_updater)

# Apply the standard set of build settings. This can be removed for applications
# that need different build settings.
apply_standard_settings(${BINARY_NAME})


# Add preprocessor definitions for the build version.
target_compile_definitions(${BINARY_NAME} PRIVATE "FLUTTER_VERSION=\"${FLUTTER_VERSION}\"")
target_compile_definitions(${BINARY_NAME} PRIVATE "FLUTTER_VERSION_MAJOR=${FLUTTER_VERSION_MAJOR}")
target_compile_definitions(${BINARY_NAME} PRIVATE "FLUTTER_VERSION_MINOR=${FLUTTER_VERSION_MINOR}")
target_compile_definitions(${BINARY_NAME} PRIVATE "FLUTTER_VERSION_PATCH=${FLUTTER_VERSION_PATCH}")
target_compile_definitions(${BINARY_NAME} PRIVATE "FLUTTER_VERSION_BUILD=${FLUTTER_VERSION_BUILD}")

# Disable Windows macros that collide with C++ standard library functions.
target_compile_definitions(${BINARY_NAME} PRIVATE "NOMINMAX")

# Add dependency libraries and include directories. Add any application-specific
# dependencies here.
target_link_libraries(${BINARY_NAME} PRIVATE flutter flutter_wrapper_app)
target_link_libraries(${BINARY_NAME} PRIVATE "dwmapi.lib" "comctl32.lib" "comdlg32.lib" "shell32.lib" "ole32.lib")
target_link_libraries(${BINARY_NAME} PRIVATE
  "${CMAKE_BINARY_DIR}/packages/Microsoft.Web.WebView2/build/native/Microsoft.Web.WebView2.targets")
target_include_directories(${BINARY_NAME} PRIVATE "${CMAKE_SOURCE_DIR}")

# Run the Flutter tool portions of the build. This must not be removed.
add_dependencies(${BINARY_NAME} flutter_assemble)
