@echo off
rem Ejecucion diaria del conciliador de pedidos.
rem Para que se lance al encender el ordenador: Win+R, escribe shell:startup
rem y pon en esa carpeta un acceso directo a este fichero.
cd /d "%~dp0.."
".venv\Scripts\python.exe" -m conciliador.diario --config config.ini
