"""Tests del programa de Windows sin la parte visual."""

import smtplib
from datetime import date
from pathlib import Path

from conciliador import ajustes as aj
from conciliador import escritorio as es
from tests.test_diario import CorreoFalso, _preparar
from tests.test_rutas import PedirFalso

HOY = date(2026, 12, 15)


def _ajustes(tmp_path) -> dict:
    config = _preparar(tmp_path)
    a = aj.leer_ajustes(tmp_path / "sin_ajustes")
    a["carpeta_datos"] = str(config.ficheros["pedidos"].parent)
    a["correo"].update(usuario="tienda@example.com", destinatarios="oficina@example.com")
    return a


def test_revisar_envia_el_correo_solo_la_primera_vez(tmp_path):
    a, correo = _ajustes(tmp_path), CorreoFalso()
    comun = dict(hoy=HOY, carpeta_ajustes=tmp_path / "ajustes", enviar=correo, pedir=PedirFalso())
    primera = es.revisar(a, **comun)
    assert primera.correo_enviado and primera.informe.exists()
    assert primera.informe.parent.name == "Informes"  # dentro de la carpeta de los Excel
    assert (tmp_path / "ajustes" / "cache").is_dir()  # la caché vive con los ajustes
    segunda = es.revisar(a, **comun)  # volver a pulsar el botón
    assert not segunda.correo_enviado and len(correo.enviados) == 1
    assert "RUTA DE HOY" in segunda.resumen


def test_mensaje_error_claro():
    assert "ciérralo" in es.mensaje_error(PermissionError(13, "bloqueado", "pedidos.xlsx"))
    assert "Crear plantillas" in es.mensaje_error(FileNotFoundError("No encuentro: pedidos.xlsx"))
    clave = smtplib.SMTPAuthenticationError(535, b"no")
    assert "contraseña de aplicación" in es.mensaje_error(clave)
    assert "internet" in es.mensaje_error(OSError("sin red"))
    assert "datos" in es.mensaje_error(ValueError("faltan columnas: cantidad"))
    assert "conciliador.log" in es.mensaje_error(KeyError("x"))


def test_orden_acceso_directo_escapa_comillas():
    orden = es.orden_acceso_directo(Path("C:/Programas/L'Estudi/Conciliador.exe"), "Startup")
    assert orden[0] == "powershell"
    script = orden[-1]
    assert "GetFolderPath('Startup')" in script
    assert "L''Estudi" in script  # la comilla del nombre no rompe la orden
    assert "Conciliador de pedidos.lnk" in script


def test_ruta_inicio(monkeypatch):
    monkeypatch.setenv("APPDATA", "/appdata")
    assert es.ruta_inicio() == Path("/appdata/Microsoft/Windows/Start Menu/Programs/Startup")


def test_comprobar_genera_informe_sin_internet(tmp_path):
    informe = es.comprobar(tmp_path)
    assert informe.exists() and informe.name == "informe_2026-01-15.xlsx"
