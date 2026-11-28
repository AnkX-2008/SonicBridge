@echo off
echo Cleaning previous build artifacts...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist SonicBridge.spec del /q SonicBridge.spec

echo Building SonicBridge.exe...
.\venv\Scripts\pyinstaller.exe --noconfirm --onefile --windowed ^
  --name "SonicBridge" ^
  --collect-all "customtkinter" ^
  --collect-submodules "comtypes" ^
  --hidden-import "pycaw" ^
  --hidden-import "pycaw.pycaw" ^
  --hidden-import "pyaudiowpatch" ^
  --hidden-import "pystray" ^
  --hidden-import "PIL._tkinter_finder" ^
  --hidden-import "psutil" ^
  main.py

echo.
if exist "dist\SonicBridge.exe" (
    echo Build succeeded: dist\SonicBridge.exe
) else (
    echo Build failed. Check the console output above.
)
pause