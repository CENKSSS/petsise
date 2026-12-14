@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" goto run
echo Ilk kurulum yapiliyor, birkac dakika surebilir...
py -3.11 -m venv .venv || python -m venv .venv || goto fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto fail
:run
start "" ".venv\Scripts\pythonw.exe" -m kapak.main %*
exit /b 0
:fail
echo Kurulum tamamlanamadi. Python 3.11 ve internet baglantisini kontrol edin.
pause
exit /b 1
