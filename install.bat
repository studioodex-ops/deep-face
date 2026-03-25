@echo off
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvarsall.bat" amd64
if errorlevel 1 goto error
D:\deep-face\venv\Scripts\python.exe -m pip install insightface==0.7.3 --no-build-isolation
if errorlevel 1 goto error
echo Success
goto end
:error
echo Failed
:end