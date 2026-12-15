@echo off
chcp 65001 >nul
title Build EXE
cd /d "%~dp0"

echo ============================================
echo   Friend Chat - Building EXE files
echo   (Run this once on your computer only)
echo ============================================
echo.

python --version >nul 2>&1
if errorlevel 1 (
    echo [Error] Python is not installed.
    echo Install it from https://www.python.org/downloads/
    echo Make sure to check "Add Python to PATH" during install.
    pause
    exit /b 1
)

echo [1/6] Installing required libraries...
pip install -q -r requirements.txt
if errorlevel 1 exit /b 1
pip install -q pyinstaller
if errorlevel 1 exit /b 1

echo [2/6] Building GUI client (recommended, for friends)...
rem GUI 는 FriendChat_GUI.spec 하나로 만든다(CI 의 release.yml 과 같은 명령).
rem 예전에는 여기에 옵션을 따로 늘어놓아서 시작 그림·전투 그림·빼는 Qt 모듈이
rem spec 과 어긋났다 - spec 이 빌드 설정의 유일한 출처다(CLAUDE.md '배포').
rem 치트 그림(battlecruiser/mineral/gas.png)은 파일이 있을 때만 spec 이 알아서 넣는다.
pyinstaller --noconfirm --clean FriendChat_GUI.spec
if errorlevel 1 exit /b 1

echo [3/6] Building CLI client (lightweight, for friends)...
pyinstaller --noconfirm --clean --onefile --console --name FriendChat_CLI cli_client.py
if errorlevel 1 exit /b 1

echo [4/6] Building server program (for the host)...
pyinstaller --noconfirm --clean --onefile --console --name FriendChat_Server server.py
if errorlevel 1 exit /b 1

echo [5/6] Packaging GUI update archive (dist\FriendChat_GUI.zip)...
powershell -Command "Compress-Archive -Path 'dist\FriendChat_GUI\*' -DestinationPath 'dist\FriendChat_GUI.zip' -Force"
if errorlevel 1 exit /b 1

echo [6/6] Building installer (FriendChat_Setup.exe)...
set ISCC=
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe
if "%ISCC%"=="" (
    echo   [Skipped] Inno Setup not found. Install it from https://jrsoftware.org/isdl.php
    echo   to also build FriendChat_Setup.exe ^(the installer to share with friends^).
    rem A31: no Inno Setup - skip the installer, keep the exe build
) else (
    "%ISCC%" /DAppVersion=0.0.0-local installer.iss
    if errorlevel 1 exit /b 1
)

echo.
echo ============================================
echo  Files created:
echo   - installer_output\FriendChat_Setup.exe (share this with friends - recommended)
echo   - dist\FriendChat_GUI.zip                (used by the app's own auto-updater)
echo   - dist\FriendChat_CLI.exe                (lightweight alternative)
echo   - dist\FriendChat_Server.exe             (host runs this one)
echo.
echo  These exe files run without Python installed.
echo ============================================
echo.
pause
