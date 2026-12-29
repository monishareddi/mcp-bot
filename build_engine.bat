@echo off
cd /d "%~dp0"
rem Needs Visual Studio Build Tools with "Desktop development with C++"
.venv\Scripts\python -m pip install "pybind11>=3.0" "setuptools>=77" || goto :error
.venv\Scripts\python setup.py build_ext --inplace || goto :error
.venv\Scripts\python -c "from assistant import engine; print('Engine:', engine.BACKEND)"
pause
exit /b
:error
echo Build failed. The project still works with the Python version of the engine.
pause
exit /b 1
