# Project-level configuration.
cmake_minimum_required(VERSION 3.14)
project(ytmusic_client LANGUAGES CXX)

# Luna: atlstr.h minimo, para compilar sin ATL.
include_directories(BEFORE "${CMAKE_CURRENT_SOURCE_DIR}/compat")

# The name of the executable created for the application. Change this to change
# the on-disk name of your application.
set(BINARY_NAME "LunaMusica")

# Explicitly opt in to modern CMake behaviors to avoid warnings with recent
# versions of CMake.
cmake_policy(VERSION 3.14...3.25)

# Define build configuration option.
get_property(IS_MULTICONFIG GLOBAL PROPERTY GENERATOR_IS_MULTI_CONFIG)
if(IS_MULTICONFIG)
  set(CMAKE_CONFIGURATION_TYPES "Debug;Profile;Release"
    CACHE STRING "" FORCE)
else()
  if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
    set(CMAKE_BUILD_TYPE "Debug" CACHE
      STRING "Flutter build mode" FORCE)
    set_property(CACHE CMAKE_BUILD_TYPE PROPERTY STRINGS
      "Debug" "Profile" "Release")
  endif()
endif()
# Define settings for the Profile build mode.
set(CMAKE_EXE_LINKER_FLAGS_PROFILE "${CMAKE_EXE_LINKER_FLAGS_RELEASE}")
set(CMAKE_SHARED_LINKER_FLAGS_PROFILE "${CMAKE_SHARED_LINKER_FLAGS_RELEASE}")
set(CMAKE_C_FLAGS_PROFILE "${CMAKE_C_FLAGS_RELEASE}")
set(CMAKE_CXX_FLAGS_PROFILE "${CMAKE_CXX_FLAGS_RELEASE}")

# Use Unicode for all projects.
add_definitions(-DUNICODE -D_UNICODE)

# Compilation settings that should be applied to most targets.
#
# Be cautious about adding new options here, as plugins use this function by
# default. In most cases, you should add new options to specific targets instead
# of modifying this function.
function(APPLY_STANDARD_SETTINGS TARGET)
  target_compile_features(${TARGET} PUBLIC cxx_std_17)
  target_compile_options(${TARGET} PRIVATE /W4 /WX /wd4100)
  target_compile_options(${TARGET} PRIVATE /EHsc)
  target_compile_definitions(${TARGET} PRIVATE "_HAS_EXCEPTIONS=0")
  target_compile_definitions(${TARGET} PRIVATE "$<$<CONFIG:Debug>:_DEBUG>")
endfunction()

# Flutter library and tool build rules.
set(FLUTTER_MANAGED_DIR "${CMAKE_CURRENT_SOURCE_DIR}/flutter")
add_subdirectory(${FLUTTER_MANAGED_DIR})

# Ensure nuget.exe and the Microsoft.Web.WebView2 native SDK are available
# before configuring the runner target (used by GoogleAuthWindow).
find_program(NUGET nuget)
if(NOT NUGET)
  set(_LOCAL_NUGET "${CMAKE_BINARY_DIR}/tools/nuget.exe")
  if(NOT EXISTS "${_LOCAL_NUGET}")
    file(MAKE_DIRECTORY "${CMAKE_BINARY_DIR}/tools")
    message(STATUS "Downloading nuget.exe into ${_LOCAL_NUGET} for WebView2 SDK...")
    file(DOWNLOAD
      "https://dist.nuget.org/win-x86-commandline/latest/nuget.exe"
      "${_LOCAL_NUGET}"
      STATUS _NUGET_DL_STATUS
      TLS_VERIFY ON
    )
    list(GET _NUGET_DL_STATUS 0 _NUGET_DL_CODE)
    if(NOT _NUGET_DL_CODE EQUAL 0)
      file(REMOVE "${_LOCAL_NUGET}")
      message(FATAL_ERROR "Failed to download nuget.exe: ${_NUGET_DL_STATUS}")
    endif()
  endif()
  set(NUGET "${_LOCAL_NUGET}" CACHE FILEPATH "Path to nuget.exe" FORCE)
endif()

set(SONA_WEBVIEW2_VERSION "1.0.4370.26")
set(SONA_WEBVIEW2_DIR "${CMAKE_BINARY_DIR}/packages/Microsoft.Web.WebView2")
set(SONA_WEBVIEW2_TARGETS "${SONA_WEBVIEW2_DIR}/build/native/Microsoft.Web.WebView2.targets")
if(NOT EXISTS "${SONA_WEBVIEW2_TARGETS}")
  message(STATUS "Installing Microsoft.Web.WebView2 ${SONA_WEBVIEW2_VERSION} via NuGet...")
  execute_process(
    COMMAND "${NUGET}" install Microsoft.Web.WebView2
      -Version "${SONA_WEBVIEW2_VERSION}"
      -ExcludeVersion
      -OutputDirectory "${CMAKE_BINARY_DIR}/packages"
    RESULT_VARIABLE _WV2_NUGET_RES
  )
  if(NOT _WV2_NUGET_RES EQUAL 0 OR NOT EXISTS "${SONA_WEBVIEW2_TARGETS}")
    message(FATAL_ERROR "Failed to restore Microsoft.Web.WebView2 NuGet package (${_WV2_NUGET_RES}).")
  endif()
endif()

# Application build; see runner/CMakeLists.txt.
add_subdirectory("runner")

# Generated plugin build rules, which manage building the plugins and adding
# them to the application.
include(flutter/generated_plugins.cmake)


# === Installation ===
# Support files are copied into place next to the executable, so that it can
# run in place. This is done instead of making a separate bundle (as on Linux)
# so that building and running from within Visual Studio will work.
set(BUILD_BUNDLE_DIR "$<TARGET_FILE_DIR:${BINARY_NAME}>")
# Make the "install" step default, as it's required to run.
set(CMAKE_VS_INCLUDE_INSTALL_TO_DEFAULT_BUILD 1)
if(CMAKE_INSTALL_PREFIX_INITIALIZED_TO_DEFAULT)
  set(CMAKE_INSTALL_PREFIX "${BUILD_BUNDLE_DIR}" CACHE PATH "..." FORCE)
endif()

set(INSTALL_BUNDLE_DATA_DIR "${CMAKE_INSTALL_PREFIX}/data")
set(INSTALL_BUNDLE_LIB_DIR "${CMAKE_INSTALL_PREFIX}")

install(TARGETS ${BINARY_NAME} SonaAudioMeter LunaApple sona_updater RUNTIME DESTINATION "${CMAKE_INSTALL_PREFIX}"
  COMPONENT Runtime)

install(FILES "${FLUTTER_ICU_DATA_FILE}" DESTINATION "${INSTALL_BUNDLE_DATA_DIR}"
  COMPONENT Runtime)

install(FILES "${FLUTTER_LIBRARY}" DESTINATION "${INSTALL_BUNDLE_LIB_DIR}"
  COMPONENT Runtime)

if(PLUGIN_BUNDLED_LIBRARIES)
  install(FILES "${PLUGIN_BUNDLED_LIBRARIES}"
    DESTINATION "${INSTALL_BUNDLE_LIB_DIR}"
    COMPONENT Runtime)
endif()

install(FILES "${SONA_WEBVIEW2_DIR}/build/native/x64/WebView2Loader.dll"
  DESTINATION "${INSTALL_BUNDLE_LIB_DIR}"
  COMPONENT Runtime)

# Copy the native assets provided by the hook/build.dart from all packages.
set(NATIVE_ASSETS_DIR "${PROJECT_BUILD_DIR}native_assets/windows/")
install(DIRECTORY "${NATIVE_ASSETS_DIR}"
   DESTINATION "${INSTALL_BUNDLE_LIB_DIR}"
   COMPONENT Runtime)

# Fully re-copy the assets directory on each build to avoid having stale files
# from a previous install.
set(FLUTTER_ASSET_DIR_NAME "flutter_assets")
install(CODE "
  file(REMOVE_RECURSE \"${INSTALL_BUNDLE_DATA_DIR}/${FLUTTER_ASSET_DIR_NAME}\")
  " COMPONENT Runtime)
install(DIRECTORY "${PROJECT_BUILD_DIR}/${FLUTTER_ASSET_DIR_NAME}"
  DESTINATION "${INSTALL_BUNDLE_DATA_DIR}" COMPONENT Runtime)

# Install the AOT library on non-Debug builds only.
install(FILES "${AOT_LIBRARY}" DESTINATION "${INSTALL_BUNDLE_DATA_DIR}"
  CONFIGURATIONS Profile;Release
  COMPONENT Runtime)

# Preserve the license texts alongside the desktop binaries in every bundle.
install(FILES
  "${CMAKE_CURRENT_SOURCE_DIR}/../LICENSE"
  "${CMAKE_CURRENT_SOURCE_DIR}/../NOTICE.md"
  "${CMAKE_CURRENT_SOURCE_DIR}/../assets/fonts/OFL.txt"
  DESTINATION "${INSTALL_BUNDLE_DATA_DIR}/licenses"
  COMPONENT Runtime)
