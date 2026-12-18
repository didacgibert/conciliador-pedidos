from datetime import date

import pandas as pd

from conciliador import conciliar
from conciliador.envios import estado_envio, viajes_pagados

HOY = date(2026, 12, 15)


def _resultado():
    """Cliente A: P1 listo y P2 sin material. Cliente B: P3 listo."""
    pedidos = pd.DataFrame([
        {"pedido": "P1", "cliente": "A", "producto": "Sofá", "cantidad": 1},
        {"pedido": "P2", "cliente": "A", "producto": "Silla", "cantidad": 4},
        {"pedido": "P3", "cliente": "B", "producto": "Mesa", "cantidad": 1},
    ])
    llegadas = pd.DataFrame([
        {"fecha": "2026-12-10", "pedido": "P1", "producto": "Sofá", "cantidad": 1},
        {"fecha": "2026-12-10", "pedido": "P2", "producto": "Silla", "cantidad": 2},
        {"fecha": "2026-12-10", "pedido": "P3", "producto": "Mesa", "cantidad": 1},
    ])
    return conciliar(pedidos, llegadas, pd.DataFrame(columns=["pedido", "fecha_entrega"]), hoy=HOY)


def _enviables(clientes):
    e = estado_envio(_resultado(), clientes)
    return dict(zip(e["pedido"], e["enviable"])), dict(zip(e["pedido"], e["motivo"]))


def test_sin_columna_de_viajes_cuenta_como_un_viaje():
    enviable, motivo = _enviables(pd.DataFrame({"cliente": ["A", "B"]}))
    assert enviable == {"P1": False, "P2": False, "P3": True}
    assert motivo["P1"] == "Ha pagado 1 viaje: espera a P2"
    assert motivo["P2"] == "Falta material"


def test_con_dos_viajes_sale_cada_pedido_cuando_esta_listo():
    enviable, _ = _enviables(pd.DataFrame({"cliente": ["A", "B"], "viajes_pagados": [2, None]}))
    assert enviable == {"P1": True, "P2": False, "P3": True}


def test_viajes_pagados_vacio_es_uno():
    clientes = pd.DataFrame({"cliente": ["A ", "B"], "viajes_pagados": [None, 3]})
    assert viajes_pagados(clientes) == {"A": 1, "B": 3}
    assert viajes_pagados(pd.DataFrame({"cliente": ["A"]})) == {}


def test_un_pedido_ya_entregado_no_hace_esperar_al_resto():
    # Cliente A (1 viaje): P2 ya se entregó; P1 está listo y puede salir
    pedidos = pd.DataFrame([
        {"pedido": "P1", "cliente": "A", "producto": "Sofá", "cantidad": 1},
        {"pedido": "P2", "cliente": "A", "producto": "Silla", "cantidad": 4},
    ])
    llegadas = pd.DataFrame([{"fecha": "2026-12-10", "pedido": "P1", "producto": "Sofá",
                              "cantidad": 1}])
    entregas = pd.DataFrame([{"pedido": "P2", "fecha_entrega": "2026-12-01", "entregado": "sí"}])
    e = estado_envio(conciliar(pedidos, llegadas, entregas, hoy=HOY), pd.DataFrame({"cliente": ["A"]}))
    motivos = dict(zip(e["pedido"], e["motivo"]))
    assert motivos == {"P1": "", "P2": "Ya entregado"}
