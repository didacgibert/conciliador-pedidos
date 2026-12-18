from datetime import date

import pandas as pd
import pytest

from conciliador import ENTREGADO, LISTO, PARCIAL, PENDIENTE, conciliar
from conciliador.core import esta_marcado

HOY = date(2026, 12, 15)


def _pedidos():
    return pd.DataFrame([
        {"pedido": "A", "cliente": "C1", "producto": "Sofá", "cantidad": 1},
        {"pedido": "A", "cliente": "C1", "producto": "Mesa", "cantidad": 1},
        {"pedido": "B", "cliente": "C2", "producto": "Silla", "cantidad": 4},
        {"pedido": "C", "cliente": "C3", "producto": "Butaca", "cantidad": 1},
    ])


def _llegadas():
    return pd.DataFrame([
        {"fecha": "2026-12-10", "pedido": "A", "producto": "Sofá", "cantidad": 1},
        {"fecha": "2026-12-11", "pedido": "A", "producto": "Mesa", "cantidad": 1},
        {"fecha": "2026-12-12", "pedido": "B", "producto": "Silla", "cantidad": 2},
    ])


def _entregas():
    return pd.DataFrame([
        {"pedido": "B", "fecha_entrega": "2026-12-16"},
        {"pedido": "C", "fecha_entrega": "2026-12-14"},
    ])


def test_estados_por_pedido():
    r = conciliar(_pedidos(), _llegadas(), _entregas(), hoy=HOY)
    estados = dict(zip(r.pedidos["pedido"], r.pedidos["estado"]))
    assert estados == {"A": LISTO, "B": PARCIAL, "C": PENDIENTE}


def test_alerta_listo_sin_entrega():
    r = conciliar(_pedidos(), _llegadas(), _entregas(), hoy=HOY)
    tipos = set(zip(r.alertas["pedido"], r.alertas["tipo"]))
    assert ("A", "Listo sin entrega programada") in tipos


def test_alertas_de_entregas_en_riesgo():
    r = conciliar(_pedidos(), _llegadas(), _entregas(), hoy=HOY)
    tipos = set(zip(r.alertas["pedido"], r.alertas["tipo"]))
    assert ("B", "Entrega próxima sin material") in tipos
    assert ("C", "Entrega vencida sin material") in tipos


def test_llegadas_que_no_cuadran_y_exceso():
    llegadas = pd.concat([_llegadas(), pd.DataFrame([
        {"fecha": "2026-12-12", "pedido": None, "producto": "Lámpara", "cantidad": 1},
        {"fecha": "2026-12-12", "pedido": "Z", "producto": "Mesa", "cantidad": 1},
        {"fecha": "2026-12-12", "pedido": "A", "producto": "Sofá", "cantidad": 1},
    ])], ignore_index=True)
    r = conciliar(_pedidos(), llegadas, _entregas(), hoy=HOY)
    tipos = list(r.alertas["tipo"])
    assert "Llegada sin pedido asignado" in tipos
    assert "Llegada que no cuadra" in tipos
    assert "Exceso de material" in tipos


def test_columnas_obligatorias():
    with pytest.raises(ValueError, match="faltan columnas"):
        conciliar(_pedidos().drop(columns=["cantidad"]), _llegadas(), _entregas(), hoy=HOY)


def test_alertas_ordenadas_por_prioridad():
    r = conciliar(_pedidos(), _llegadas(), _entregas(), hoy=HOY)
    orden = {"Alta": 0, "Media": 1, "Baja": 2}
    valores = [orden[p] for p in r.alertas["prioridad"]]
    assert valores == sorted(valores)


# --- Pedidos entregados ------------------------------------------------------

def _entregas_con_a(fecha, entregado):
    return pd.concat([_entregas(), pd.DataFrame([
        {"pedido": "A", "fecha_entrega": fecha, "entregado": entregado}])], ignore_index=True)


def test_pedido_marcado_como_entregado():
    r = conciliar(_pedidos(), _llegadas(), _entregas_con_a("2026-12-14", "sí"), hoy=HOY)
    estados = dict(zip(r.pedidos["pedido"], r.pedidos["estado"]))
    assert estados["A"] == ENTREGADO
    assert "A" not in set(r.alertas["pedido"])  # un pedido entregado no da avisos
    assert r.resumen()["Entregados"] == 1
    assert r.pedidos["estado"].iloc[-1] == ENTREGADO  # los entregados, al final


def test_entrega_pasada_sin_marcar_avisa():
    r = conciliar(_pedidos(), _llegadas(), _entregas_con_a("2026-12-14", None), hoy=HOY)
    alerta = r.alertas[r.alertas["pedido"] == "A"]
    assert list(alerta["tipo"]) == ["Entrega sin confirmar"]
    assert "14/12/2026" in alerta["detalle"].iloc[0]


def test_entrega_de_hoy_sin_marcar_no_avisa_todavia():
    r = conciliar(_pedidos(), _llegadas(), _entregas_con_a("2026-12-15", None), hoy=HOY)
    assert "Entrega sin confirmar" not in set(r.alertas["tipo"])


def test_sin_columna_entregado_funciona_como_antes():
    r = conciliar(_pedidos(), _llegadas(), _entregas(), hoy=HOY)
    assert ENTREGADO not in set(r.pedidos["estado"])


@pytest.mark.parametrize("valor, esperado", [
    ("sí", True), ("Si", True), ("x", True), (" X ", True), ("ok", True), ("yes", True),
    (True, True), (1, True), (pd.Timestamp("2026-12-14"), True),
    ("no", False), ("", False), (None, False), (float("nan"), False), (False, False), (0, False),
])
def test_formas_de_marcar_entregado(valor, esperado):
    assert esta_marcado(valor) is esperado
