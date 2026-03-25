@echo off
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
echo Environment set
set INCLUDE=%INCLUDE%;D:\deep-face\venv\Lib\site-packages\numpy\core\include;D:\deep-face\venv\include
set LIB=%LIB%;D:\deep-face\venv\libs
D:\deep-face\venv\Scripts\python.exe -m pip install insightface==0.7.3 --no-build-isolation --verbose
echo Done