"""Tests de las plantillas Excel vacías."""

import pandas as pd

from conciliador.plantillas import PLANTILLAS, crear_plantillas


def test_crea_todas_con_sus_columnas(tmp_path):
    creadas, existentes = crear_plantillas(tmp_path / "nueva")
    assert len(creadas) == len(PLANTILLAS) and existentes == []
    pedidos = pd.read_excel(tmp_path / "nueva" / "pedidos.xlsx")
    assert list(pedidos.columns) == ["pedido", "cliente", "producto", "cantidad"]
    clientes = pd.read_excel(tmp_path / "nueva" / "clientes.xlsx")
    assert {"direccion", "viajes_pagados", "idioma"} <= set(clientes.columns)


def test_no_sobrescribe_datos_de_la_tienda(tmp_path):
    pd.DataFrame({"pedido": ["P-9"]}).to_excel(tmp_path / "pedidos.xlsx", index=False)
    creadas, existentes = crear_plantillas(tmp_path)
    assert [p.name for p in existentes] == ["pedidos.xlsx"]
    assert len(creadas) == len(PLANTILLAS) - 1
    assert pd.read_excel(tmp_path / "pedidos.xlsx")["pedido"].tolist() == ["P-9"]
