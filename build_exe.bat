@echo off
REM Build a single-file Windows executable using PyInstaller
REM Usage: run this in the repository root after installing requirements
pyinstaller --onefile --windowed --name FileRenamer filerenamer.py

echo Build finished. See the "dist" folder for FileRenamer.exe
pause
