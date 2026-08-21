@echo off
setlocal
chcp 65001 >nul

set "APP_DIR=%~dp0"

pushd "%APP_DIR%" || (
    echo Failed to move to the application folder.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\activate.bat" (
    echo .venv\Scripts\activate.bat was not found.
    echo.
    echo Create and prepare the virtual environment first:
    echo   python -m venv .venv
    echo   .venv\Scripts\activate.bat
    echo   python -m pip install -r requirements.txt
    echo.
    pause
    popd
    exit /b 1
)

start "" ".venv\Scripts\pythonw.exe" "app.py"

popd
exit /b 0
