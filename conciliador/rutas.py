"""Ruta de reparto de un día, saliendo y volviendo a Girona.

Entran los pedidos con entrega prevista ese día que se pueden enviar (ver envios.py).
Pasos: agrupar pedidos por cliente (una parada por cliente), calcular el tiempo de
servicio, geocodificar, pedir la matriz de tiempos y buscar el mejor orden.
Las horas se manejan como minutos desde medianoche (8:00 = 480).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

from . import geo
from .core import ENTREGADO, Resultado
from .envios import estado_envio
from .mensajes import IDIOMA_POR_DEFECTO, enlace_whatsapp, idiomas, telefonos, texto_llegada

ORIGEN = "Girona"
MINUTOS_DESCARGA = 10
MAX_PARADAS_EXACTO = 10
COLUMNAS_CLIENTES = ["cliente", "direccion"]
COLUMNAS_MONTAJE = ["producto", "minutos_montaje"]


@dataclass
class Parada:
    cliente: str
    direccion: str
    pedidos: str
    servicio: float              # minutos de descarga + montaje
    franja_inicio: float | None  # no se puede empezar antes
    franja_fin: float | None     # hay que llegar como tarde a esta hora


@dataclass
class Ruta:
    visitas: pd.DataFrame   # una fila por parada, en orden, más la vuelta a Girona
    no_caben: pd.DataFrame  # clientes que no entran en la jornada o sin dirección
    km_total: float
    minutos_total: float
    metodo: str
    dia: date

    def resumen(self) -> dict[str, object]:
        horas, minutos = divmod(round(self.minutos_total), 60)
        return {
            "Día de reparto": f"{self.dia:%d/%m/%Y}",
            "Paradas en ruta": int((self.visitas["cliente"] != ORIGEN).sum()),
            "Km totales": round(self.km_total, 1),
            "Tiempo total": f"{horas} h {minutos:02d} min",
            "Clientes que no caben": len(self.no_caben),
            "Método": self.metodo,
        }


# --- Horas ------------------------------------------------------------------

def a_minutos(valor) -> float | None:
    """'8:30', time(8, 30) o un datetime -> 510. Vacío -> None."""
    if valor is None or (not isinstance(valor, str) and pd.isna(valor)):
        return None
    if isinstance(valor, str):
        if not valor.strip():
            return None
        h, m = valor.strip().split(":")[:2]
        return int(h) * 60 + int(m)
    if hasattr(valor, "hour"):
        return valor.hour * 60 + valor.minute
    raise ValueError(f"Hora no válida: {valor!r}")


def a_hora(minutos: float) -> str:
    total = round(minutos)
    return f"{total // 60:02d}:{total % 60:02d}"


# --- Paradas ----------------------------------------------------------------

def preparar_paradas(
    resultado: Resultado, clientes: pd.DataFrame, montaje: pd.DataFrame, pedidos: list[str]
) -> tuple[list[Parada], list[dict]]:
    """Una parada por cliente con los `pedidos` indicados. Devuelve (paradas, sin dirección)."""
    faltan = [c for c in COLUMNAS_CLIENTES if c not in clientes.columns]
    faltan += [c for c in COLUMNAS_MONTAJE if c not in montaje.columns]
    if faltan:
        raise ValueError(f"Faltan columnas en clientes/montaje: {', '.join(faltan)}")

    lineas = resultado.lineas[resultado.lineas["pedido"].isin(pedidos)].copy()
    minutos = dict(zip(montaje["producto"].astype(str).str.strip(), montaje["minutos_montaje"]))
    lineas["montaje"] = lineas["producto"].map(minutos).fillna(0) * lineas["cantidad"]

    fichas = clientes.copy()
    fichas["cliente"] = fichas["cliente"].astype(str).str.strip()
    fichas = fichas.drop_duplicates("cliente").set_index("cliente")
    for columna in ("franja_inicio", "franja_fin"):  # las franjas son opcionales
        if columna not in fichas.columns:
            fichas[columna] = None

    paradas, sin_direccion = [], []
    for cliente, grupo in lineas.groupby("cliente", sort=True):
        codigos = ", ".join(sorted(grupo["pedido"].unique()))
        direccion = fichas.at[cliente, "direccion"] if cliente in fichas.index else None
        if not isinstance(direccion, str) or not direccion.strip():
            sin_direccion.append(_no_cabe(cliente, codigos, "Sin dirección en clientes.xlsx"))
            continue
        paradas.append(Parada(
            cliente=cliente,
            direccion=direccion.strip(),
            pedidos=codigos,
            servicio=MINUTOS_DESCARGA + float(grupo["montaje"].sum()),
            franja_inicio=a_minutos(fichas.at[cliente, "franja_inicio"]),
            franja_fin=a_minutos(fichas.at[cliente, "franja_fin"]),
        ))
    return paradas, sin_direccion


def _no_cabe(cliente: str, pedidos: str, motivo: str) -> dict:
    return {"cliente": cliente, "pedidos": pedidos, "motivo": motivo}


# --- Simulación de un recorrido ---------------------------------------------

def salida_de_parada(llegada: float, parada: Parada) -> float | None:
    """Hora a la que se sale de la parada, o None si se llega tarde a su franja."""
    if parada.franja_fin is not None and llegada > parada.franja_fin:
        return None
    inicio = max(llegada, parada.franja_inicio or 0)  # si llega pronto, espera
    return inicio + parada.servicio


def simular(orden: list[int], paradas: list[Parada], minutos, salida: float) -> float | None:
    """Hora de vuelta a Girona recorriendo las paradas en `orden` (índices de 1 a n).

    El punto 0 de la matriz es Girona. Devuelve None si alguna franja no se cumple.
    """
    hora, anterior = salida, 0
    for i in orden:
        hora = salida_de_parada(hora + minutos[anterior][i], paradas[i - 1])
        if hora is None:
            return None
        anterior = i
    return hora + minutos[anterior][0]


# --- Optimización -----------------------------------------------------------

def ruta_exacta(paradas: list[Parada], minutos, salida: float, limite: float) -> list[int]:
    """Mejor orden para una furgoneta, exacto, por programación dinámica.

    Para cada grupo de clientes ya visitados y el último visitado se guarda la hora
    más temprana a la que se puede salir de él. Así se evita probar las n! órdenes
    (10 paradas: 3,6 millones de órdenes frente a unos 10.000 estados).
    Si no caben todos, visita el máximo de clientes y, a igualdad, vuelve antes.
    """
    n = len(paradas)
    mejor: dict[tuple[int, int], tuple[float, int]] = {}  # (visitados, último) -> (hora, previo)
    for j in range(1, n + 1):
        hora = salida_de_parada(salida + minutos[0][j], paradas[j - 1])
        if hora is not None:
            mejor[(1 << j, j)] = (hora, 0)

    for visitados in range(2, 1 << (n + 1), 2):  # bit 0 = Girona, nunca marcado
        for ultimo in range(1, n + 1):
            estado = mejor.get((visitados, ultimo))
            if estado is None:
                continue
            for siguiente in range(1, n + 1):
                if visitados & (1 << siguiente):
                    continue
                hora = salida_de_parada(estado[0] + minutos[ultimo][siguiente],
                                        paradas[siguiente - 1])
                clave = (visitados | (1 << siguiente), siguiente)
                if hora is not None and (clave not in mejor or hora < mejor[clave][0]):
                    mejor[clave] = (hora, ultimo)

    # Elegir: más paradas primero; con las mismas, la que vuelve antes a Girona
    eleccion, criterio = None, (0, -salida)
    for (visitados, ultimo), (hora, _) in mejor.items():
        vuelta = hora + minutos[ultimo][0]
        if vuelta <= limite and (bin(visitados).count("1"), -vuelta) > criterio:
            eleccion, criterio = (visitados, ultimo), (bin(visitados).count("1"), -vuelta)

    orden = []
    while eleccion and eleccion[1] != 0:
        visitados, ultimo = eleccion
        orden.append(ultimo)
        eleccion = (visitados ^ (1 << ultimo), mejor[eleccion][1])
    return orden[::-1]


def ruta_ortools(paradas: list[Parada], minutos, salida: float, limite: float,
                 furgonetas: int, segundos: int = 10) -> list[list[int]]:
    """VRP con ventanas horarias y tiempo de servicio. Devuelve un orden por furgoneta."""
    try:
        from ortools.constraint_solver import pywrapcp, routing_enums_pb2
    except ImportError as e:
        raise RuntimeError("Para más de 10 paradas o varias furgonetas hace falta OR-Tools: "
                           "pip install ortools") from e

    n = len(paradas)
    # OR-Tools trabaja con enteros: usamos segundos
    viaje = [[round(m * 60) for m in fila] for fila in minutos]
    servicio = [0] + [round(p.servicio * 60) for p in paradas]

    gestor = pywrapcp.RoutingIndexManager(n + 1, furgonetas, 0)
    modelo = pywrapcp.RoutingModel(gestor)

    def coste(i, j):
        return viaje[gestor.IndexToNode(i)][gestor.IndexToNode(j)]

    def tiempo(i, j):
        origen = gestor.IndexToNode(i)
        return servicio[origen] + viaje[origen][gestor.IndexToNode(j)]

    modelo.SetArcCostEvaluatorOfAllVehicles(modelo.RegisterTransitCallback(coste))
    jornada = round((limite - salida) * 60)
    modelo.AddDimension(modelo.RegisterTransitCallback(tiempo), jornada, jornada, False, "Tiempo")
    dim = modelo.GetDimensionOrDie("Tiempo")  # 0 = hora de salida

    for nodo, p in enumerate(paradas, start=1):
        desde = max(0, round(((p.franja_inicio or salida) - salida) * 60))
        hasta = jornada if p.franja_fin is None else round((p.franja_fin - salida) * 60)
        indice = gestor.NodeToIndex(nodo)
        # Se puede dejar fuera un cliente, pero cuesta mucho: así se visitan los máximos posibles
        modelo.AddDisjunction([indice], 10_000_000)
        if hasta < desde:  # su franja acaba antes de poder llegar: fuera
            modelo.ActiveVar(indice).SetValue(0)
        else:
            dim.CumulVar(indice).SetRange(desde, min(hasta, jornada))
    for v in range(furgonetas):
        dim.CumulVar(modelo.Start(v)).SetRange(0, 0)

    parametros = pywrapcp.DefaultRoutingSearchParameters()
    parametros.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    parametros.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH)
    parametros.time_limit.seconds = segundos
    solucion = modelo.SolveWithParameters(parametros)
    if solucion is None:
        return [[] for _ in range(furgonetas)]

    rutas = []
    for v in range(furgonetas):
        indice, orden = solucion.Value(modelo.NextVar(modelo.Start(v))), []
        while not modelo.IsEnd(indice):
            orden.append(gestor.IndexToNode(indice))
            indice = solucion.Value(modelo.NextVar(indice))
        rutas.append(orden)
    return rutas


# --- Resultado --------------------------------------------------------------

def horarios(orden: list[int], paradas: list[Parada], minutos, km, salida: float,
             furgoneta: int = 1) -> tuple[list[dict], float]:
    """Filas con hora de llegada y salida de cada parada, más la vuelta a Girona.

    Devuelve también la hora de vuelta.
    """
    filas = [_fila(furgoneta, 0, ORIGEN, ORIGEN, "", None, salida, 0, 0, 0)]
    hora, anterior = salida, 0
    for posicion, i in enumerate(orden, start=1):
        p = paradas[i - 1]
        llegada = hora + minutos[anterior][i]
        espera = max(0.0, (p.franja_inicio or 0) - llegada)
        hora = llegada + espera + p.servicio
        filas.append(_fila(furgoneta, posicion, p.cliente, p.direccion, p.pedidos,
                           llegada, hora, espera, p.servicio, km[anterior][i]))
        anterior = i
    vuelta = hora + minutos[anterior][0]
    filas.append(_fila(furgoneta, len(orden) + 1, ORIGEN, ORIGEN, "",
                       vuelta, None, 0, 0, km[anterior][0]))
    return filas, vuelta


def _fila(furgoneta, orden, cliente, direccion, pedidos, llegada, salida, espera, servicio, km):
    return {
        "furgoneta": furgoneta, "orden": orden, "cliente": cliente, "direccion": direccion,
        "pedidos": pedidos,
        "llegada": a_hora(llegada) if llegada is not None else "",
        "salida": a_hora(salida) if salida is not None else "",
        "espera_min": round(espera), "servicio_min": round(servicio), "km": round(km, 1),
    }


def ubicar(paradas: list[Parada], pedir=geo.pedir_json, carpeta_cache=geo.CARPETA_CACHE,
           proveedor=geo.matriz_osrm):
    """Geocodifica las paradas y pide la matriz (punto 0 = Girona).

    Devuelve (paradas encontradas, avisos de no encontradas, minutos, km).
    """
    coords = geo.geocodificar([ORIGEN] + [p.direccion for p in paradas],
                              pedir=pedir, carpeta_cache=carpeta_cache)
    if coords[ORIGEN] is None:
        raise RuntimeError(f"No se ha podido geocodificar el origen ({ORIGEN}).")
    encontradas = [p for p in paradas if coords[p.direccion] is not None]
    avisos = [_no_cabe(p.cliente, p.pedidos, f"Dirección no encontrada: {p.direccion}")
              for p in paradas if coords[p.direccion] is None]
    minutos, km = [[0.0]], [[0.0]]
    if encontradas:
        minutos, km = geo.matriz_tiempos(
            [coords[ORIGEN]] + [coords[p.direccion] for p in encontradas],
            proveedor=proveedor, pedir=pedir, carpeta_cache=carpeta_cache)
    return encontradas, avisos, minutos, km


def enlaces_llegada(visitas: pd.DataFrame, clientes: pd.DataFrame, dia: date) -> list[str]:
    """Enlace de WhatsApp con la hora estimada de llegada, para enviar el día antes."""
    tels, idioma = telefonos(clientes), idiomas(clientes)
    enlaces = []
    for _, v in visitas.iterrows():
        if v["cliente"] == ORIGEN:
            enlaces.append("")
            continue
        inicio = a_minutos(v["llegada"]) + v["espera_min"]  # cuando empieza a descargar
        texto = texto_llegada(v["cliente"], v["pedidos"], dia, inicio,
                              idioma.get(v["cliente"], IDIOMA_POR_DEFECTO))
        enlaces.append(enlace_whatsapp(tels.get(v["cliente"]), texto))
    return enlaces


def planificar_ruta(
    resultado: Resultado,
    clientes: pd.DataFrame,
    montaje: pd.DataFrame,
    dia: date | None = None,
    hora_salida: str = "08:00",
    hora_limite: str = "18:00",
    furgonetas: int = 1,
    pedir: geo.Pedir = geo.pedir_json,
    carpeta_cache: Path = geo.CARPETA_CACHE,
    proveedor=geo.matriz_osrm,
) -> Ruta:
    """Planifica la ruta de `dia` (por defecto, la fecha de referencia del conciliador)."""
    dia = dia or resultado.hoy
    salida, limite = a_minutos(hora_salida), a_minutos(hora_limite)

    envio = estado_envio(resultado, clientes)
    del_dia = envio[(envio["fecha_entrega"] == dia) & (envio["estado"] != ENTREGADO)]
    no_caben = [_no_cabe(f["cliente"], f["pedido"], f["motivo"])
                for _, f in del_dia[~del_dia["enviable"]].iterrows()]
    paradas, sin_direccion = preparar_paradas(
        resultado, clientes, montaje, list(del_dia.loc[del_dia["enviable"], "pedido"]))
    paradas, no_encontradas, minutos, km = ubicar(paradas, pedir, carpeta_cache, proveedor)
    no_caben += sin_direccion + no_encontradas

    if furgonetas == 1 and len(paradas) <= MAX_PARADAS_EXACTO:
        ordenes, metodo = [ruta_exacta(paradas, minutos, salida, limite)], "Óptimo exacto"
    else:
        ordenes, metodo = ruta_ortools(paradas, minutos, salida, limite, furgonetas), "OR-Tools"

    filas, minutos_total = [], 0.0
    for v, orden in enumerate(ordenes, start=1):
        if orden:
            filas_furgoneta, vuelta = horarios(orden, paradas, minutos, km, salida, furgoneta=v)
            filas += filas_furgoneta
            minutos_total += vuelta - salida
    visitados = {i for orden in ordenes for i in orden}
    for i, p in enumerate(paradas, start=1):
        if i not in visitados:
            no_caben.append(_no_cabe(p.cliente, p.pedidos,
                                     f"No cabe en la jornada ({hora_salida}-{hora_limite})"))

    visitas = pd.DataFrame(filas, columns=list(_fila(0, 0, "", "", "", 0, 0, 0, 0, 0).keys()))
    visitas["whatsapp"] = enlaces_llegada(visitas, clientes, dia)
    km_total = sum(km[a][b] for orden in ordenes if orden
                   for a, b in zip([0] + orden, orden + [0]))
    return Ruta(visitas=visitas, no_caben=pd.DataFrame(no_caben, columns=["cliente", "pedidos", "motivo"]),
                km_total=km_total, minutos_total=minutos_total, metodo=metodo, dia=dia)
