"""Prueba mínima del programa con ventana: arranca en modo comprobación, sin abrir ventana."""

import pytest

pytest.importorskip("tkinter")

from conciliador import ajustes as aj  # noqa: E402
from conciliador import ventana  # noqa: E402


def test_main_comprobar(tmp_path, monkeypatch):
    monkeypatch.setattr(aj, "CARPETA", tmp_path / "ajustes")
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    assert ventana.main(["--comprobar"]) == 0
    assert (tmp_path / "ajustes" / "conciliador.log").exists()
