"""Tests del módulo de rutas, sin red: usan respuestas reales guardadas en tests/fixtures/."""

import json
from datetime import date
from itertools import permutations
from pathlib import Path

import pandas as pd
import pytest

from conciliador import conciliar, geo
from conciliador.informe import escribir_informe
from conciliador.rutas import (
    Parada, a_hora, a_minutos, planificar_ruta, preparar_paradas, ruta_exacta, ruta_ortools,
    simular,
)

HOY = date(2026, 12, 15)
FIXTURES = Path(__file__).parent / "fixtures"
NOMINATIM = json.loads((FIXTURES / "nominatim.json").read_text(encoding="utf-8"))
OSRM = json.loads((FIXTURES / "osrm_tabla.json").read_text(encoding="utf-8"))
MINUTOS = [[s / 60 for s in fila] for fila in OSRM["durations"]]  # 0 = Girona

# Los clientes se ordenan por nombre: "Cliente 1" es Figueres, "Cliente 2" Olot...
DIRECCIONES = {
    "Cliente 1": "Plaça de Gala i Salvador Dalí, Figueres",
    "Cliente 2": "Plaça Major, Olot",
    "Cliente 3": "Passeig de Dintre, Blanes",
    "Cliente 4": "Plaça Nova, Palafrugell",
}


class PedirFalso:
    """Sustituye a internet: devuelve las respuestas guardadas y cuenta las peticiones."""

    def __init__(self):
        self.peticiones = []

    def __call__(self, url, parametros):
        self.peticiones.append(url)
        if url == geo.NOMINATIM_URL:
            return NOMINATIM.get(parametros["q"], [])
        return OSRM


def _parada(servicio=10, inicio=None, fin=None, nombre="X"):
    return Parada(nombre, nombre, "", servicio, inicio, fin)


def _resultado():
    pedidos = pd.DataFrame([
        {"pedido": "P1", "cliente": "Cliente 1", "producto": "Sofá", "cantidad": 1},
        {"pedido": "P2", "cliente": "Cliente 2", "producto": "Silla", "cantidad": 4},
        {"pedido": "P3", "cliente": "Cliente 3", "producto": "Armario", "cantidad": 2},
        {"pedido": "P4", "cliente": "Cliente 4", "producto": "Lámpara", "cantidad": 1},
        {"pedido": "P5", "cliente": "Cliente 4", "producto": "Mesa", "cantidad": 1},
        {"pedido": "P6", "cliente": "Cliente 5", "producto": "Mesa", "cantidad": 1},  # pendiente
    ])
    llegadas = pedidos[pedidos["pedido"] != "P6"].assign(fecha="2026-12-10")
    return conciliar(pedidos, llegadas, _entregas(), hoy=HOY)


def _entregas():
    """Todos los pedidos se entregan HOY."""
    return pd.DataFrame({"pedido": [f"P{i}" for i in range(1, 7)], "fecha_entrega": "2026-12-15"})


def _clientes():
    return pd.DataFrame([{"cliente": c, "direccion": d} for c, d in DIRECCIONES.items()])


def _montaje():
    return pd.DataFrame([
        {"producto": "Sofá", "minutos_montaje": 15},
        {"producto": "Armario", "minutos_montaje": 60},
        {"producto": "Mesa", "minutos_montaje": 30},
    ])


# --- Horas -------------------------------------------------------------------

def test_conversion_de_horas():
    assert a_minutos("8:30") == 510
    assert a_minutos("18:00") == 1080
    assert a_minutos(None) is None
    assert a_minutos(float("nan")) is None
    assert a_hora(510) == "08:30"
    assert a_hora(1079.6) == "18:00"


# --- Geocodificación y matriz -------------------------------------------------

def test_geocodificar_usa_la_cache(tmp_path):
    pedir = PedirFalso()
    direcciones = ["Girona", "Plaça Major, Olot"]
    primera = geo.geocodificar(direcciones, pedir=pedir, carpeta_cache=tmp_path, pausa=0)
    assert primera["Girona"] == pytest.approx((41.9793, 2.8199), abs=1e-3)
    assert len(pedir.peticiones) == 2
    assert (tmp_path / "geocodificacion.json").exists()

    segunda = geo.geocodificar(direcciones, pedir=pedir, carpeta_cache=tmp_path, pausa=0)
    assert segunda == primera
    assert len(pedir.peticiones) == 2  # no ha vuelto a preguntar


def test_geocodificar_direccion_inexistente_devuelve_none(tmp_path):
    r = geo.geocodificar(["Calle que no existe"], pedir=PedirFalso(), carpeta_cache=tmp_path, pausa=0)
    assert r["Calle que no existe"] is None


def test_matriz_osrm_convierte_a_minutos_y_km():
    minutos, km = geo.matriz_osrm([(0, 0)] * 5, pedir=PedirFalso())
    assert minutos[0][1] == pytest.approx(OSRM["durations"][0][1] / 60)
    assert km[0][1] == pytest.approx(OSRM["distances"][0][1] / 1000)
    assert minutos[0][0] == 0


def test_matriz_osrm_error():
    with pytest.raises(RuntimeError):
        geo.matriz_osrm([(0, 0), (1, 1)], pedir=lambda url, p: {"code": "NoRoute"})


def test_matriz_con_cache_y_proveedor_cambiable(tmp_path):
    llamadas = []

    def proveedor_linea_recta(coordenadas, pedir):
        llamadas.append(1)
        n = len(coordenadas)
        return [[1.0] * n] * n, [[2.0] * n] * n

    coords = [(41.9, 2.8), (42.2, 2.9)]
    for _ in range(2):
        minutos, km = geo.matriz_tiempos(coords, proveedor=proveedor_linea_recta,
                                         carpeta_cache=tmp_path)
    assert minutos == [[1.0, 1.0], [1.0, 1.0]] and km[0][1] == 2.0
    assert len(llamadas) == 1


# --- Paradas -----------------------------------------------------------------

def test_preparar_paradas_agrupa_por_cliente_y_suma_montaje():
    pedidos = ["P1", "P2", "P3", "P4", "P5"]
    paradas, sin_direccion = preparar_paradas(_resultado(), _clientes(), _montaje(), pedidos)
    por_cliente = {p.cliente: p for p in paradas}
    assert list(por_cliente) == ["Cliente 1", "Cliente 2", "Cliente 3", "Cliente 4"]
    assert por_cliente["Cliente 1"].servicio == 10 + 15       # sofá
    assert por_cliente["Cliente 2"].servicio == 10            # sillas sin montaje
    assert por_cliente["Cliente 3"].servicio == 10 + 2 * 60   # 2 armarios
    assert por_cliente["Cliente 4"].pedidos == "P4, P5"       # una sola parada
    assert por_cliente["Cliente 4"].servicio == 10 + 30
    assert sin_direccion == []


def test_preparar_paradas_cliente_sin_direccion_y_franjas():
    clientes = _clientes().iloc[1:].assign(franja_inicio="09:00", franja_fin="11:30")
    paradas, sin_direccion = preparar_paradas(_resultado(), clientes, _montaje(), ["P1", "P2"])
    assert [s["cliente"] for s in sin_direccion] == ["Cliente 1"]
    assert paradas[0].franja_inicio == 540 and paradas[0].franja_fin == 690


# --- Optimización ------------------------------------------------------------

def test_ruta_exacta_es_la_mas_corta_de_las_24_combinaciones():
    paradas = [_parada() for _ in range(4)]
    orden = ruta_exacta(paradas, MINUTOS, salida=480, limite=1080)
    todas = {p: simular(list(p), paradas, MINUTOS, 480) for p in permutations([1, 2, 3, 4])}
    assert len(todas) == 24
    assert simular(orden, paradas, MINUTOS, 480) == pytest.approx(min(todas.values()))


def test_ruta_exacta_respeta_franjas():
    # Olot (2) tiene que estar servido antes de las 9:00: obliga a ir allí primero
    paradas = [_parada(), _parada(fin=540), _parada(), _parada()]
    orden = ruta_exacta(paradas, MINUTOS, salida=480, limite=1080)
    assert orden[0] == 2
    assert simular(orden, paradas, MINUTOS, 480) is not None


def test_ruta_exacta_espera_si_llega_antes_de_la_franja():
    paradas = [_parada(inicio=720)]  # no se puede empezar antes de las 12:00
    orden = ruta_exacta(paradas, MINUTOS, salida=480, limite=1080)
    assert simular(orden, paradas, MINUTOS, 480) == pytest.approx(720 + 10 + MINUTOS[1][0])


def test_ruta_exacta_deja_fuera_lo_que_no_cabe():
    # 3 horas de servicio por parada en una jornada de 8 a 14: caben como mucho 1
    paradas = [_parada(servicio=180) for _ in range(4)]
    orden = ruta_exacta(paradas, MINUTOS, salida=480, limite=840)
    assert len(orden) == 1
    assert simular(orden, paradas, MINUTOS, 480) <= 840


def test_ruta_exacta_sin_paradas():
    assert ruta_exacta([], [[0]], 480, 1080) == []


def test_ortools_coincide_con_el_exacto():
    pytest.importorskip("ortools")
    paradas = [_parada() for _ in range(4)]
    exacto = simular(ruta_exacta(paradas, MINUTOS, 480, 1080), paradas, MINUTOS, 480)
    [orden] = ruta_ortools(paradas, MINUTOS, 480, 1080, furgonetas=1, segundos=2)
    assert simular(orden, paradas, MINUTOS, 480) == pytest.approx(exacto, abs=0.1)


def test_ortools_reparte_entre_furgonetas():
    pytest.importorskip("ortools")
    # Con 2 h 30 de servicio por parada, una furgoneta sola no puede con todo
    paradas = [_parada(servicio=150) for _ in range(4)]
    rutas = ruta_ortools(paradas, MINUTOS, 480, 1080, furgonetas=2, segundos=2)
    assert sorted(i for r in rutas for i in r) == [1, 2, 3, 4]
    assert all(simular(r, paradas, MINUTOS, 480) <= 1080 for r in rutas)


# --- De principio a fin ------------------------------------------------------

def test_planificar_ruta_completa(tmp_path):
    pedir = PedirFalso()
    reparto = planificar_ruta(_resultado(), _clientes(), _montaje(),
                              pedir=pedir, carpeta_cache=tmp_path)
    v = reparto.visitas
    assert v.iloc[0]["cliente"] == "Girona" and v.iloc[0]["salida"] == "08:00"
    assert v.iloc[-1]["cliente"] == "Girona" and v.iloc[-1]["llegada"] != ""
    assert sorted(v["cliente"].iloc[1:-1]) == list(DIRECCIONES)
    assert reparto.km_total == pytest.approx(v["km"].sum(), abs=0.5)
    assert reparto.resumen()["Método"] == "Óptimo exacto"
    assert reparto.resumen()["Día de reparto"] == "15/12/2026"
    # Cliente 5 tenía entrega hoy, pero le falta material
    assert reparto.no_caben.to_dict("records") == [
        {"cliente": "Cliente 5", "pedidos": "P6", "motivo": "Falta material"}]

    # WhatsApp: enlace en cada cliente, no en Girona
    assert v.iloc[0]["whatsapp"] == ""
    assert all(e.startswith("https://wa.me/?text=") for e in v["whatsapp"].iloc[1:-1])

    ruta = escribir_informe(_resultado(), tmp_path / "informe.xlsx", reparto)
    hoja = pd.read_excel(ruta, sheet_name="Ruta")
    assert "Llegada" in hoja.columns and "Girona" in hoja["Cliente"].values
    assert (hoja["WhatsApp"] == "Enviar").sum() == 4


def test_enlace_de_llegada_usa_el_telefono_del_cliente(tmp_path):
    clientes = _clientes().assign(telefono=["612345678", None, None, None])
    reparto = planificar_ruta(_resultado(), clientes, _montaje(),
                              pedir=PedirFalso(), carpeta_cache=tmp_path)
    enlace = reparto.visitas.set_index("cliente").loc["Cliente 1", "whatsapp"]
    assert enlace.startswith("https://wa.me/34612345678?text=")


def test_enlace_de_llegada_en_el_idioma_del_cliente(tmp_path):
    from urllib.parse import unquote
    clientes = _clientes().assign(idioma=["català", "fr", None, "english"])
    reparto = planificar_ruta(_resultado(), clientes, _montaje(),
                              pedir=PedirFalso(), carpeta_cache=tmp_path)
    textos = {c: unquote(e) for c, e in zip(reparto.visitas["cliente"], reparto.visitas["whatsapp"])}
    assert "Li recordem el lliurament" in textos["Cliente 1"]
    assert "nous vous rappelons la livraison" in textos["Cliente 2"]
    assert "Le recordamos la entrega" in textos["Cliente 3"]  # vacío = castellano
    assert "we will deliver your orders P4, P5" in textos["Cliente 4"]


def test_planificar_ruta_avisa_de_lo_que_no_cabe(tmp_path):
    clientes = _clientes()
    clientes.loc[0, "direccion"] = "Calle que no existe"
    reparto = planificar_ruta(_resultado(), clientes, _montaje(), hora_limite="10:30",
                              pedir=PedirFalso(), carpeta_cache=tmp_path)
    motivos = dict(zip(reparto.no_caben["cliente"], reparto.no_caben["motivo"]))
    assert motivos["Cliente 1"].startswith("Dirección no encontrada")
    assert motivos["Cliente 5"] == "Falta material"
    assert any(m.startswith("No cabe en la jornada") for m in motivos.values())


def test_cli_con_ruta(tmp_path, monkeypatch, capsys):
    import conciliador.__main__ as cli
    from conciliador.rutas import planificar_ruta as original

    monkeypatch.setattr(cli, "planificar_ruta", lambda *a: original(
        *a, pedir=PedirFalso(), carpeta_cache=tmp_path))
    r = _resultado()
    pedidos = r.lineas[["pedido", "cliente", "producto", "cantidad"]]
    ficheros = {
        "pedidos": pedidos, "llegadas": pedidos.assign(fecha="2026-12-10"),
        "entregas": _entregas(),
        "clientes": _clientes(), "montaje": _montaje(),
    }
    for nombre, df in ficheros.items():
        df.to_csv(tmp_path / f"{nombre}.csv", index=False)
    args = [x for n in ficheros for x in (f"--{n}", str(tmp_path / f"{n}.csv"))]
    assert cli.main(args + ["--hoy", "2026-12-15", "--ruta",
                            "--salida", str(tmp_path / "i.xlsx")]) == 0
    salida = capsys.readouterr().out
    assert "Ruta de reparto" in salida and "Km totales" in salida
    assert "Cliente 4" in salida


def test_ruta_solo_lleva_los_pedidos_de_ese_dia(tmp_path):
    entregas = _entregas()
    entregas.loc[entregas["pedido"] == "P2", "fecha_entrega"] = "2026-12-16"
    r = conciliar(_resultado().lineas[["pedido", "cliente", "producto", "cantidad"]],
                  _resultado().lineas[["pedido", "producto", "cantidad"]].assign(fecha="2026-12-10"),
                  entregas, hoy=HOY)
    hoy = planificar_ruta(r, _clientes(), _montaje(), pedir=PedirFalso(), carpeta_cache=tmp_path)
    manana = planificar_ruta(r, _clientes(), _montaje(), dia=date(2026, 12, 16),
                             pedir=PedirFalso(), carpeta_cache=tmp_path)
    assert "Cliente 2" not in set(hoy.visitas["cliente"])
    assert list(manana.visitas["cliente"]) == ["Girona", "Cliente 2", "Girona"]


def test_ruta_cliente_de_un_viaje_espera_a_todos_sus_pedidos(tmp_path):
    # Cliente 5 tiene P6 listo para hoy, pero P7 aún no ha llegado
    pedidos = pd.DataFrame([
        {"pedido": "P6", "cliente": "Cliente 5", "producto": "Mesa", "cantidad": 1},
        {"pedido": "P7", "cliente": "Cliente 5", "producto": "Silla", "cantidad": 2},
    ])
    llegadas = pedidos[pedidos["pedido"] == "P6"].assign(fecha="2026-12-10")
    r = conciliar(pedidos, llegadas, _entregas(), hoy=HOY)
    clientes = pd.DataFrame([{"cliente": "Cliente 5", "direccion": "Plaça Major, Olot"}])

    un_viaje = planificar_ruta(r, clientes, _montaje(), pedir=PedirFalso(), carpeta_cache=tmp_path)
    assert un_viaje.visitas.empty
    assert un_viaje.no_caben["motivo"].iloc[0] == "Ha pagado 1 viaje: espera a P7"

    dos_viajes = planificar_ruta(r, clientes.assign(viajes_pagados=2), _montaje(),
                                 pedir=PedirFalso(), carpeta_cache=tmp_path)
    assert "Cliente 5" in set(dos_viajes.visitas["cliente"])


def test_lo_ya_entregado_no_entra_en_la_ruta(tmp_path):
    entregas = _entregas().assign(entregado=None)
    entregas.loc[entregas["pedido"] == "P1", "entregado"] = "sí"  # se entregó por la mañana
    lineas = _resultado().lineas
    r = conciliar(lineas[["pedido", "cliente", "producto", "cantidad"]],
                  lineas[lineas["pedido"] != "P6"][["pedido", "producto", "cantidad"]]
                  .assign(fecha="2026-12-10"), entregas, hoy=HOY)
    reparto = planificar_ruta(r, _clientes(), _montaje(), pedir=PedirFalso(), carpeta_cache=tmp_path)
    assert "Cliente 1" not in set(reparto.visitas["cliente"])
    assert "Cliente 1" not in set(reparto.no_caben["cliente"])
