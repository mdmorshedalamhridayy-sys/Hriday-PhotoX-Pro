@echo off
cd /d "%~dp0"
py -3.8 -m pip install -r requirements.txt
py -3.8 -m PyInstaller --noconfirm --clean --windowed --name "Hriday PhotoX Pro" --icon "assets\logo.ico" --add-data "assets;assets" --collect-all PyQt5 hriday_photox_pro.py
pause
