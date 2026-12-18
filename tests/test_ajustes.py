"""Tests de los ajustes del programa con ventana."""

from pathlib import Path

from conciliador import ajustes as aj


def _validos(**cambios) -> dict:
    a = aj.leer_ajustes(Path("no_existe"))
    a.update({"carpeta_datos": "/compartida", **cambios})
    return a


def test_sin_guardar_devuelve_valores_por_defecto(tmp_path):
    a = aj.leer_ajustes(tmp_path)
    assert a["hora_salida"] == "08:00" and a["correo"]["puerto"] == 587
    assert not aj.configurado(a)


def test_guardar_y_leer(tmp_path):
    a = _validos()
    a["correo"]["usuario"] = "tienda@example.com"
    aj.guardar_ajustes(a, tmp_path)
    leidos = aj.leer_ajustes(tmp_path)
    assert leidos["carpeta_datos"] == "/compartida"
    assert leidos["correo"]["usuario"] == "tienda@example.com"
    assert leidos["correo"]["servidor"] == "smtp.gmail.com"  # completado por defecto
    assert aj.configurado(leidos)


def test_ajustes_viejos_se_completan_con_campos_nuevos(tmp_path):
    (tmp_path / "ajustes.json").write_text('{"carpeta_datos": "/x", "correo": {"usuario": "a"}}',
                                           encoding="utf-8")
    a = aj.leer_ajustes(tmp_path)
    assert a["dias_propuesta"] == 10 and a["correo"]["usuario"] == "a"
    assert a["correo"]["puerto"] == 587


def test_validar():
    assert aj.validar(_validos()) == []
    assert aj.validar(_validos(carpeta_datos="")) == ["Elige la carpeta donde están los Excel."]
    assert "formato 08:00" in aj.validar(_validos(hora_salida="8h"))[0]
    assert "posterior" in aj.validar(_validos(hora_salida="18:00", hora_limite="9:00"))[0]
    assert aj.validar(_validos(hora_salida="7:30")) == []
    assert "número" in aj.validar(_validos(dias_propuesta="diez"))[0]
    con_correo = _validos()
    con_correo["correo"]["usuario"] = "tienda@example.com"
    assert aj.validar(con_correo) == ["Falta a quién enviar el correo."]


def test_a_config():
    a = _validos()
    c = aj.a_config(a)
    assert c.ficheros["pedidos"] == Path("/compartida/pedidos.xlsx")
    assert c.carpeta_informes == Path("/compartida/Informes")
    assert c.correo == {}  # sin usuario no se envía correo
    a["carpeta_informes"] = "/informes"
    a["correo"].update(usuario="tienda@example.com", destinatarios="oficina@example.com")
    c = aj.a_config(a)
    assert c.carpeta_informes == Path("/informes") and c.correo["usuario"] == "tienda@example.com"
