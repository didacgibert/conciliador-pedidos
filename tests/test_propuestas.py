"""Tests de la propuesta de día, sin red (mismas respuestas guardadas que test_rutas)."""

from datetime import date
from urllib.parse import unquote

import pandas as pd

from conciliador import conciliar
from conciliador.propuestas import dias_laborables, proponer_dias
from tests.test_rutas import DIRECCIONES, PedirFalso, _clientes, _montaje

HOY = date(2026, 12, 15)  # martes


def _resultado(entregas):
    """Clientes 1 a 4 con un pedido listo cada uno; Cliente 4 con un segundo pedido sin material."""
    pedidos = pd.DataFrame([
        {"pedido": f"P{i}", "cliente": f"Cliente {i}", "producto": "Sofá", "cantidad": 1}
        for i in range(1, 5)
    ] + [{"pedido": "P9", "cliente": "Cliente 4", "producto": "Mesa", "cantidad": 1}])
    llegadas = pedidos[pedidos["pedido"] != "P9"].assign(fecha="2026-12-10")
    return conciliar(pedidos, llegadas, pd.DataFrame(entregas, columns=["pedido", "fecha_entrega"]),
                     hoy=HOY)


def _proponer(resultado, clientes=None, **kw):
    return proponer_dias(resultado, _clientes() if clientes is None else clientes, _montaje(),
                         pedir=PedirFalso(), carpeta_cache=kw.pop("cache"), **kw)


def test_dias_laborables_salta_el_fin_de_semana():
    assert dias_laborables(date(2026, 12, 17), 3) == [
        date(2026, 12, 18), date(2026, 12, 21), date(2026, 12, 22)]


def test_propone_el_dia_en_que_el_cliente_ya_tiene_otra_entrega(tmp_path):
    # Cliente 1 (Figueres) ya va el lunes 21 con P1; P5 también es suyo y no tiene fecha
    r = conciliar(
        pd.DataFrame([{"pedido": "P1", "cliente": "Cliente 1", "producto": "Sofá", "cantidad": 1},
                      {"pedido": "P5", "cliente": "Cliente 1", "producto": "Sofá", "cantidad": 1}]),
        pd.DataFrame([{"fecha": "2026-12-10", "pedido": p, "producto": "Sofá", "cantidad": 1}
                      for p in ("P1", "P5")]),
        pd.DataFrame([{"pedido": "P1", "fecha_entrega": "2026-12-21"}]), hoy=HOY)
    propuestas = _proponer(r, cache=tmp_path)
    fila = propuestas.iloc[0]
    assert fila["pedidos"] == "P5" and fila["dia_propuesto"] == date(2026, 12, 21)
    assert fila["km_extra"] == 0 and fila["minutos_extra"] == 15  # solo el montaje: misma parada
    assert "el lunes 21/12" in unquote(fila["whatsapp"])


def test_agrupa_clientes_cercanos_en_el_mismo_dia(tmp_path):
    # Sin nada programado, el primero va al día más próximo y el resto se le suman
    # mientras quepan, porque añadir una parada a una ruta existente cuesta menos
    propuestas = _proponer(_resultado([]), clientes=_clientes().assign(viajes_pagados=2),
                           cache=tmp_path)
    assert list(propuestas["cliente"]) == list(DIRECCIONES)
    assert set(propuestas["dia_propuesto"]) == {date(2026, 12, 16)}
    assert propuestas["paradas_ese_dia"].tolist() == [1, 2, 3, 4]


def test_cliente_de_un_viaje_con_pedidos_pendientes_no_se_propone(tmp_path):
    propuestas = _proponer(_resultado([]), cache=tmp_path)
    fila = propuestas.set_index("cliente").loc["Cliente 4"]
    assert pd.isna(fila["dia_propuesto"])
    assert fila["nota"] == "Ha pagado 1 viaje: espera a P9"
    assert fila["whatsapp"] == ""  # nada que proponer todavía


def test_ya_programados_no_se_proponen(tmp_path):
    r = _resultado([{"pedido": f"P{i}", "fecha_entrega": "2026-12-16"} for i in range(1, 4)])
    propuestas = _proponer(r, cache=tmp_path)
    assert list(propuestas["cliente"]) == ["Cliente 4"]


def test_si_no_cabe_en_ningun_dia_lo_dice(tmp_path):
    propuestas = _proponer(_resultado([]), hora_limite="08:30", dias=3, cache=tmp_path)
    assert propuestas["nota"].str.startswith("No cabe en los próximos 3").any()
    assert propuestas["dia_propuesto"].isna().all()
