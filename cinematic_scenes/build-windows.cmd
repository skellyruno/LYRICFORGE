@echo off
setlocal
rem Run inside an x64 Visual Studio Developer Command Prompt.
set "OUTPUT=%~1"
if not defined OUTPUT set "OUTPUT=%~dp0scene-renderer.exe"
cl /nologo /TC /std:c11 /O2 /W4 /WX /D_CRT_SECURE_NO_WARNINGS "%~dp0renderer.c" /Fe:"%OUTPUT%" /link opengl32.lib gdi32.lib user32.lib
if errorlevel 1 exit /b 1
echo Set SKELL_SCENE_RENDERER=%OUTPUT% before starting Motion.
