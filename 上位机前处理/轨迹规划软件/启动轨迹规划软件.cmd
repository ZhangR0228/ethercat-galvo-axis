@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0"
if exist "%~dp0发布\IFOV轨迹规划工作台.exe" (
  start "" "%~dp0发布\IFOV轨迹规划工作台.exe"
  popd
  exit /b 0
)
python -c "import numpy, matplotlib, tkinter" >nul 2>&1
if errorlevel 1 (
  echo 启动失败：需要 Python、NumPy、Matplotlib 和 Tkinter。
  echo 请在本目录执行：python -m pip install -r requirements.txt
  pause
  popd
  exit /b 1
)
for /f "delims=" %%I in ('python -c "import sys,pathlib;print(pathlib.Path(sys.executable).with_name('pythonw.exe'))"') do set "IFOV_PYTHONW=%%I"
if exist "%IFOV_PYTHONW%" (
  start "" "%IFOV_PYTHONW%" "%~dp0trajectory_studio.py"
) else (
  python "%~dp0trajectory_studio.py"
)
popd
