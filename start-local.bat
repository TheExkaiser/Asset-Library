@echo off
REM Przechodzi do folderu, w którym leży ten plik (żeby serwer widział index.html)
cd /d "%~dp0"

REM Po 2 sekundach otwiera przeglądarkę (serwer zdąży wystartować)
start "" cmd /c "timeout /t 2 >nul & start http://localhost:8000"

echo Serwer dziala na http://localhost:8000
echo Zamknij to okno (lub Ctrl+C), aby go zatrzymac.

REM Uruchamia serwer: "python", a jeśli go nie ma, to "py"
where python >nul 2>nul
if %errorlevel%==0 (
  python -m http.server 8000
) else (
  py -m http.server 8000
)