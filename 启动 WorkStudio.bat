@echo off
setlocal
cd /d "%~dp0"
echo 正在启动 WorkStudio 后端和前端...
"%~dp0.venv\Scripts\python.exe" "%~dp0scripts\dev.py" all
if errorlevel 1 (
  echo.
  echo WorkStudio 启动失败，请检查上面的错误信息。
  pause
)
endlocal
