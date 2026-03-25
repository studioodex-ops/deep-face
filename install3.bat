@echo off
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvarsall.bat" amd64
if errorlevel 1 (
    echo vcvarsall failed
    exit /b 1
)
cd /d D:\insightface\python-package
D:\deep-face\venv\Scripts\python.exe setup.py install