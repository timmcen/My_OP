@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Ousterhout Book Studio

:: 1. Проверяем py
py -V >nul 2>nul
if %errorlevel% equ 0 (
    py -X utf8 "%~dp0launcher.py" --web
    goto :end
)

:: 2. Проверяем python
python -V >nul 2>nul
if %errorlevel% equ 0 (
    python -X utf8 "%~dp0launcher.py" --web
    goto :end
)

:: 3. Проверяем стандартные пути установки Python
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python*") do (
    if exist "%%D\python.exe" (
        "%%D\python.exe" -X utf8 "%~dp0launcher.py" --web
        goto :end
    )
)
for /d %%D in ("C:\Program Files\Python*") do (
    if exist "%%D\python.exe" (
        "%%D\python.exe" -X utf8 "%~dp0launcher.py" --web
        goto :end
    )
)
for /d %%D in ("C:\Python*") do (
    if exist "%%D\python.exe" (
        "%%D\python.exe" -X utf8 "%~dp0launcher.py" --web
        goto :end
    )
)

echo.
echo ================================================================
echo  ОШИБКА: Python не найден на этом компьютере!
echo ================================================================
echo.
echo Для работы приложения необходим Python 3.
echo Скачайте бесплатный установщик с сайта: https://www.python.org/downloads/
echo (Обязательно отметьте галочку "Add python.exe to PATH").
echo.
pause

:end
