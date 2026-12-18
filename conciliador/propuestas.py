"""Propuesta de día de entrega para los pedidos listos que aún no tienen fecha.

Para cada cliente con pedidos enviables sin fecha, prueba los próximos días laborables
y elige el día en que añadirlo a la ruta que ya hay prevista alarga menos la jornada.
Si el cliente ya tiene otra entrega ese día, añadirlo casi no cuesta: va en la misma parada.

La propuesta es para hablarla con el cliente: no se apunta en entregas.xlsx hasta que
la confirma. Supone una furgoneta por día.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from . import geo
from .core import LISTO, Resultado
from .envios import estado_envio
from .mensajes import IDIOMA_POR_DEFECTO, enlace_whatsapp, idiomas, telefonos, texto_propuesta
from .rutas import MAX_PARADAS_EXACTO, a_minutos, preparar_paradas, ruta_exacta, simular, ubicar

COLUMNAS = ["cliente", "pedidos", "dia_propuesto", "minutos_extra", "km_extra",
            "paradas_ese_dia", "nota", "whatsapp"]


def dias_laborables(desde: date, cuantos: int) -> list[date]:
    """Los `cuantos` días de lunes a viernes siguientes a `desde`."""
    dias, dia = [], desde
    while len(dias) < cuantos:
        dia += timedelta(days=1)
        if dia.weekday() < 5:
            dias.append(dia)
    return dias


def proponer_dias(
    resultado: Resultado,
    clientes: pd.DataFrame,
    montaje: pd.DataFrame,
    dias: int = 10,
    hora_salida: str = "08:00",
    hora_limite: str = "18:00",
    pedir: geo.Pedir = geo.pedir_json,
    carpeta_cache: Path = geo.CARPETA_CACHE,
    proveedor=geo.matriz_osrm,
) -> pd.DataFrame:
    """Devuelve una fila por cliente con pedidos listos sin fecha: día propuesto o motivo."""
    salida, limite = a_minutos(hora_salida), a_minutos(hora_limite)
    envio = estado_envio(resultado, clientes)
    candidatos = dias_laborables(resultado.hoy, dias)
    filas = []

    # Lo que ya está programado en los días candidatos
    plan = {d: set(envio.loc[envio["enviable"] & (envio["fecha_entrega"] == d), "pedido"])
            for d in candidatos}

    # Lo que hay que programar: pedidos listos sin fecha, agrupados por cliente
    sin_fecha = envio[(envio["estado"] == LISTO) & envio["fecha_entrega"].isna()]
    unidades = []
    for cliente, grupo in sin_fecha.groupby("cliente", sort=True):
        codigos = sorted(grupo["pedido"])
        if not grupo["enviable"].all():  # ha pagado 1 viaje y le falta algún pedido
            filas.append(_fila(cliente, codigos, nota=grupo["motivo"].iloc[0]))
        else:
            unidades.append((cliente, codigos))

    # Una sola matriz con todos los clientes implicados
    implicados = set().union(*plan.values(), *(c for _, c in unidades))
    paradas, sin_direccion = preparar_paradas(resultado, clientes, montaje, sorted(implicados))
    paradas, no_encontradas, minutos, km = ubicar(paradas, pedir, carpeta_cache, proveedor)
    indice = {p.cliente: i for i, p in enumerate(paradas, start=1)}
    sin_ubicar = {a["cliente"]: a["motivo"] for a in sin_direccion + no_encontradas}

    def coste(pedidos_dia: set[str]):
        """(minutos, km, paradas) de la mejor ruta del día, o None si no cabe todo."""
        del_dia, _ = preparar_paradas(resultado, clientes, montaje, sorted(pedidos_dia))
        del_dia = [p for p in del_dia if p.cliente in indice]
        if not del_dia:
            return 0.0, 0.0, 0
        if len(del_dia) > MAX_PARADAS_EXACTO:
            return None
        puntos = [0] + [indice[p.cliente] for p in del_dia]
        m = [[minutos[a][b] for b in puntos] for a in puntos]
        orden = ruta_exacta(del_dia, m, salida, limite)
        if len(orden) < len(del_dia):
            return None
        recorrido = [0] + [puntos[i] for i in orden] + [0]
        return (simular(orden, del_dia, m, salida) - salida,
                sum(km[a][b] for a, b in zip(recorrido, recorrido[1:])), len(del_dia))

    actual = {d: coste(plan[d]) for d in candidatos}
    for cliente, codigos in unidades:
        if cliente in sin_ubicar:
            filas.append(_fila(cliente, codigos, nota=sin_ubicar[cliente]))
            continue
        mejor = None
        for d in candidatos:
            if actual[d] is None:  # ese día ya va lleno
                continue
            nuevo = coste(plan[d] | set(codigos))
            if nuevo is None:
                continue
            extra = nuevo[0] - actual[d][0]
            if mejor is None or extra < mejor[1] - 1e-6:  # a igualdad, el día más próximo
                mejor = (d, extra, nuevo)
        if mejor is None:
            filas.append(_fila(cliente, codigos,
                               nota=f"No cabe en los próximos {dias} días laborables"))
            continue
        d, extra, nuevo = mejor
        filas.append(_fila(cliente, codigos, d, extra, nuevo[1] - actual[d][1], nuevo[2]))
        plan[d] |= set(codigos)  # las siguientes propuestas ya cuentan con este cliente
        actual[d] = nuevo

    # Primero las propuestas por fecha; al final, lo que espera o no cabe
    filas.sort(key=lambda f: (f["dia_propuesto"] is None, f["dia_propuesto"] or date.max, f["cliente"]))

    # Enlace de WhatsApp para proponer el día al cliente
    tels, idioma = telefonos(clientes), idiomas(clientes)
    for f in filas:
        if f["dia_propuesto"] is not None:
            texto = texto_propuesta(f["cliente"], f["pedidos"], f["dia_propuesto"],
                                    idioma.get(f["cliente"], IDIOMA_POR_DEFECTO))
            f["whatsapp"] = enlace_whatsapp(tels.get(f["cliente"]), texto)
    return pd.DataFrame(filas, columns=COLUMNAS)


def _fila(cliente, codigos, dia=None, minutos_extra=None, km_extra=None, paradas=None, nota=""):
    return {
        "cliente": cliente, "pedidos": ", ".join(codigos), "dia_propuesto": dia,
        "minutos_extra": None if minutos_extra is None else round(minutos_extra),
        "km_extra": None if km_extra is None else round(km_extra, 1),
        "paradas_ese_dia": paradas, "nota": nota, "whatsapp": "",
    }
