@echo off
setlocal
cd /d "%~dp0..\.." || exit /b 1
set "ROOT=%CD%"
set "METER=%ROOT%\build\windows\x64\runner\Release\SonaAudioMeter.exe"
if not exist "%METER%" (
  echo Build the Release runner first with flutter build windows.
  exit /b 1
)
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
for /f "tokens=*" %%V in ('"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath') do set "VSDIR=%%V"
if not defined VSDIR exit /b 1
call "%VSDIR%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
if not exist "%ROOT%\build\meter-test" mkdir "%ROOT%\build\meter-test"
cd /d "%ROOT%\build\meter-test" || exit /b 1
copy /y "%METER%" . >nul || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /WX /DNOMINMAX /I"%ROOT%\windows\runner" ^
  "%ROOT%\windows\runner\audio_loopback.cpp" "%ROOT%\windows\runner\audio_energy.cpp" ^
  "%ROOT%\test\windows\audio_loopback_test.cpp" /Fe:meter_test.exe ole32.lib
if errorlevel 1 exit /b 1
meter_test.exe
exit /b %errorlevel%
