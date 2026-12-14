@echo off
setlocal
cd /d "%~dp0"

echo ==========================================
echo   ZoneLock v3.11 - Build Executable (PyInstaller)
echo ==========================================

REM Build tren o NTFS cuc bo de tranh loi cat cut file PE/PKG tren Google Drive (DriveFS)
set "LOCAL_BUILD=%TEMP%\ZoneLock_build"
if exist "%LOCAL_BUILD%" rmdir /s /q "%LOCAL_BUILD%"
mkdir "%LOCAL_BUILD%"

python -m PyInstaller --noconfirm --clean --workpath "%LOCAL_BUILD%\build" --distpath "%LOCAL_BUILD%\dist" ZoneLock.spec
if errorlevel 1 (
    echo [ERROR] PyInstaller build failed!
    exit /b 1
)

python -c "import PyInstaller.archive.readers as r; a = r.CArchiveReader(r'%LOCAL_BUILD%\dist\ZoneLock\ZoneLock.exe'); print('[OK] Verified PKG entries:', len(a.toc))"
if errorlevel 1 (
    echo [ERROR] Built ZoneLock.exe failed PKG archive verification!
    exit /b 1
)

echo.
echo [OK] Build succeeded on local NTFS: %LOCAL_BUILD%\dist\ZoneLock\ZoneLock.exe
endlocal
