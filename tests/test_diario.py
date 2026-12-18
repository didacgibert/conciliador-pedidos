"""Tests de la ejecución diaria: sin red y sin enviar correos de verdad."""

from datetime import date

import pandas as pd
import pytest

from conciliador import diario
from conciliador.diario import Config, ejecutar, leer_config, texto_resumen
from tests.test_rutas import PedirFalso, _clientes, _entregas, _montaje, _resultado

HOY = date(2026, 12, 15)


class CorreoFalso:
    def __init__(self, fallar=False):
        self.enviados, self.fallar = [], fallar

    def __call__(self, config, mensaje):
        if self.fallar:
            raise OSError("sin conexión con el servidor de correo")
        self.enviados.append(mensaje)


def _preparar(tmp_path, con_clientes=True, correo=True) -> Config:
    """Carpeta compartida de prueba con los mismos datos que test_rutas."""
    datos = tmp_path / "compartida"
    datos.mkdir()
    lineas = _resultado().lineas
    lineas[["pedido", "cliente", "producto", "cantidad"]].to_excel(datos / "pedidos.xlsx", index=False)
    (lineas[lineas["pedido"] != "P6"][["pedido", "producto", "cantidad"]]
     .assign(fecha="2026-12-10").to_excel(datos / "llegadas.xlsx", index=False))
    _entregas().to_excel(datos / "entregas.xlsx", index=False)
    _montaje().to_excel(datos / "montaje.xlsx", index=False)
    if con_clientes:
        _clientes().to_excel(datos / "clientes.xlsx", index=False)
    return Config(
        ficheros={n: datos / f"{n}.xlsx" for n in diario.FICHEROS},
        carpeta_informes=tmp_path / "informes",
        correo={"usuario": "tienda@example.com", "destinatarios": "oficina@example.com",
                "servidor": "smtp.example.com"} if correo else {},
    )


def _ejecutar(config, tmp_path, **kw):
    return ejecutar(config, hoy=HOY, pedir=kw.pop("pedir", PedirFalso()),
                    carpeta_cache=tmp_path / "cache", **kw)


def test_leer_config(tmp_path):
    ini = tmp_path / "config.ini"
    ini.write_text(
        "[datos]\ncarpeta = /compartida\nclientes = fichas.xlsx\n"
        "[informes]\ncarpeta = /informes\n"
        "[reparto]\nfurgonetas = 2\n"
        "[correo]\nservidor = smtp.example.com\nusuario = a@example.com\n"
        "contrasena = 100%seguro\ndestinatarios = b@example.com\n", encoding="utf-8")
    c = leer_config(ini)
    assert c.ficheros["clientes"].name == "fichas.xlsx"
    assert c.ficheros["pedidos"].name == "pedidos.xlsx"  # nombre por defecto
    assert c.furgonetas == 2 and c.hora_salida == "08:00"
    assert c.correo["contrasena"] == "100%seguro"  # el % no rompe nada


def test_config_sin_usuario_no_envia_correo(tmp_path):
    ini = tmp_path / "config.ini"
    ini.write_text("[datos]\ncarpeta = /c\n[informes]\ncarpeta = /i\n"
                   "[correo]\nservidor = smtp.gmail.com\nusuario =\n", encoding="utf-8")
    assert leer_config(ini).correo == {}


def test_config_inexistente(tmp_path):
    with pytest.raises(FileNotFoundError):
        leer_config(tmp_path / "no_existe.ini")


def test_ejecucion_completa_envia_el_correo_con_el_informe(tmp_path):
    config, correo = _preparar(tmp_path), CorreoFalso()
    ejecucion = _ejecutar(config, tmp_path, enviar=correo)
    informe = ejecucion.informe
    assert informe.name == "informe_2026-12-15.xlsx" and informe.exists()
    assert ejecucion.correo_enviado and "RUTA DE HOY: 4 paradas" in ejecucion.resumen
    assert {"Ruta", "Propuestas"} <= set(pd.ExcelFile(informe).sheet_names)

    [mensaje] = correo.enviados
    assert mensaje["To"] == "oficina@example.com"
    assert "4 entregas hoy" in mensaje["Subject"]
    cuerpo = mensaje.get_body().get_content()
    assert "RUTA DE HOY: 4 paradas" in cuerpo and "Cliente 5 (P6): Falta material" in cuerpo
    [adjunto] = list(mensaje.iter_attachments())
    assert adjunto.get_filename() == "informe_2026-12-15.xlsx"


def test_solo_una_vez_al_dia(tmp_path):
    config, correo = _preparar(tmp_path), CorreoFalso()
    assert _ejecutar(config, tmp_path, enviar=correo) is not None
    assert _ejecutar(config, tmp_path, enviar=correo) is None  # reinicio del ordenador
    assert len(correo.enviados) == 1
    # Forzando (botón del programa) se rehace el informe, pero el correo no se repite
    forzada = _ejecutar(config, tmp_path, enviar=correo, forzar=True)
    assert forzada is not None and not forzada.correo_enviado
    assert len(correo.enviados) == 1


def test_si_falla_el_correo_se_reintenta_la_proxima_vez(tmp_path):
    config = _preparar(tmp_path)
    with pytest.raises(OSError):
        _ejecutar(config, tmp_path, enviar=CorreoFalso(fallar=True))
    correo = CorreoFalso()
    assert _ejecutar(config, tmp_path, enviar=correo) is not None
    assert len(correo.enviados) == 1


def test_sin_internet_envia_igualmente_la_conciliacion(tmp_path):
    def sin_red(url, parametros):
        raise OSError("sin conexión")

    config, correo = _preparar(tmp_path), CorreoFalso()
    informe = _ejecutar(config, tmp_path, enviar=correo, pedir=sin_red).informe
    assert informe.exists()
    cuerpo = correo.enviados[0].get_body().get_content()
    assert "No se ha podido calcular la ruta de hoy: sin conexión" in cuerpo
    assert "Pedidos analizados: 6" in cuerpo


def test_sin_fichero_de_clientes(tmp_path):
    correo = CorreoFalso()
    informe = _ejecutar(_preparar(tmp_path, con_clientes=False), tmp_path, enviar=correo).informe
    assert "Ruta" not in pd.ExcelFile(informe).sheet_names
    assert "sin ruta ni propuestas" in correo.enviados[0].get_body().get_content()


def test_sin_correo_configurado_solo_guarda_el_informe(tmp_path):
    correo = CorreoFalso()
    ejecucion = _ejecutar(_preparar(tmp_path, correo=False), tmp_path, enviar=correo)
    assert ejecucion.informe.exists() and correo.enviados == []
    assert not ejecucion.correo_enviado


def test_falta_un_fichero_obligatorio(tmp_path):
    config = _preparar(tmp_path)
    config.ficheros["llegadas"].unlink()
    with pytest.raises(FileNotFoundError, match="llegadas"):
        _ejecutar(config, tmp_path, enviar=CorreoFalso())


def test_informe_abierto_en_excel_se_guarda_con_otro_nombre(tmp_path, monkeypatch):
    original = diario.escribir_informe
    llamadas = []

    def bloqueado_la_primera_vez(resultado, ruta, *resto):
        llamadas.append(ruta)
        if len(llamadas) == 1:
            raise PermissionError("abierto en Excel")
        return original(resultado, ruta, *resto)

    monkeypatch.setattr(diario, "escribir_informe", bloqueado_la_primera_vez)
    informe = _ejecutar(_preparar(tmp_path, correo=False), tmp_path).informe
    assert informe.name.startswith("informe_2026-12-15_") and informe.exists()


def test_resumen_sin_entregas_hoy():
    r = _resultado()
    vacia = diario.Ruta(visitas=pd.DataFrame(), no_caben=pd.DataFrame(), km_total=0,
                        minutos_total=0, metodo="Óptimo exacto", dia=HOY)
    texto = texto_resumen(r, vacia, None, [])
    assert "RUTA DE HOY: no hay entregas programadas." in texto
    assert texto.startswith("Resumen del martes 15/12/2026")
