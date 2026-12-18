"""Uso: python -m conciliador --pedidos P.xlsx --llegadas L.xlsx --entregas E.xlsx
       [--ruta] [--proponer] --clientes C.xlsx --montaje M.xlsx"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

import pandas as pd

from .core import conciliar
from .informe import escribir_informe
from .mensajes import nombre_dia
from .propuestas import proponer_dias
from .rutas import planificar_ruta


def leer(ruta: str) -> pd.DataFrame:
    p = Path(ruta)
    if not p.exists():
        sys.exit(f"No encuentro el fichero: {p}")
    return pd.read_csv(p) if p.suffix.lower() == ".csv" else pd.read_excel(p)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="conciliador",
        description="Cruza pedidos, llegadas de material y entregas, y avisa de lo que se escapa.",
    )
    ap.add_argument("--pedidos", required=True, help="Excel/CSV: pedido, cliente, producto, cantidad")
    ap.add_argument("--llegadas", required=True, help="Excel/CSV: fecha, pedido, producto, cantidad")
    ap.add_argument("--entregas", required=True, help="Excel/CSV: pedido, fecha_entrega")
    ap.add_argument("--salida", default="informe_conciliacion.xlsx", help="Ruta del informe Excel")
    ap.add_argument("--hoy", type=date.fromisoformat, default=None,
                    help="Fecha de referencia AAAA-MM-DD (por defecto, hoy)")
    ap.add_argument("--dias-aviso", type=int, default=3,
                    help="Días de antelación para avisar de entregas sin material (por defecto, 3)")
    ap.add_argument("--ruta", action="store_true",
                    help="Planifica la ruta de reparto del día (ver --dia-reparto)")
    ap.add_argument("--dia-reparto", type=date.fromisoformat, default=None,
                    help="Día de la ruta AAAA-MM-DD (por defecto, --hoy)")
    ap.add_argument("--proponer", action="store_true",
                    help="Propone día de entrega para los pedidos listos sin fecha")
    ap.add_argument("--dias-propuesta", type=int, default=10,
                    help="Días laborables en los que buscar hueco (por defecto, 10)")
    ap.add_argument("--clientes",
                    help="Excel/CSV: cliente, direccion, franja_inicio, franja_fin, viajes_pagados")
    ap.add_argument("--montaje", help="Excel/CSV: producto, minutos_montaje")
    ap.add_argument("--hora-salida", default="08:00", help="Salida de Girona (por defecto, 08:00)")
    ap.add_argument("--hora-limite", default="18:00",
                    help="Hora límite de vuelta a Girona (por defecto, 18:00)")
    ap.add_argument("--furgonetas", type=int, default=1, help="Número de furgonetas (por defecto, 1)")
    args = ap.parse_args(argv)
    if (args.ruta or args.proponer) and not args.clientes:
        ap.error("--ruta y --proponer necesitan --clientes")

    try:
        resultado = conciliar(
            leer(args.pedidos), leer(args.llegadas), leer(args.entregas),
            hoy=args.hoy, dias_aviso=args.dias_aviso,
        )
    except ValueError as e:
        sys.exit(str(e))

    reparto, propuestas = None, None
    if args.ruta or args.proponer:
        clientes = leer(args.clientes)
        montaje = leer(args.montaje) if args.montaje else pd.DataFrame(
            columns=["producto", "minutos_montaje"])
        try:
            if args.ruta:
                reparto = planificar_ruta(resultado, clientes, montaje, args.dia_reparto,
                                          args.hora_salida, args.hora_limite, args.furgonetas)
            if args.proponer:
                propuestas = proponer_dias(resultado, clientes, montaje, args.dias_propuesta,
                                           args.hora_salida, args.hora_limite)
        except (ValueError, RuntimeError, OSError) as e:
            sys.exit(f"No se ha podido planificar el reparto: {e}")

    ruta = escribir_informe(resultado, args.salida, reparto, propuestas)

    for k, v in resultado.resumen().items():
        print(f"{k:<22} {v}")
    altas = resultado.alertas[resultado.alertas["prioridad"] == "Alta"]
    if not altas.empty:
        print("\nAlertas de prioridad alta:")
        for _, a in altas.iterrows():
            print(f"  · {a['pedido']}: {a['tipo']}. {a['detalle']}")
    if reparto is not None:
        imprimir_ruta(reparto)
    if propuestas is not None:
        imprimir_propuestas(propuestas)
    if reparto is not None or propuestas is not None:
        print("\nEnlaces de WhatsApp para cada cliente: columna WhatsApp de las hojas "
              "Ruta y Propuestas del informe.")
    print(f"\nInforme guardado en {ruta}")
    return 0


def imprimir_ruta(reparto) -> None:
    print("\nRuta de reparto:")
    for _, v in reparto.visitas.iterrows():
        horas = f"llega {v['llegada']}" if v["llegada"] else ""
        if v["salida"]:
            horas += (" · " if horas else "") + f"sale {v['salida']}"
        print(f"  {v['furgoneta']}.{v['orden']:<3} {v['cliente']:<22} {horas:<26} {v['km']:>6} km")
    for k, val in reparto.resumen().items():
        print(f"  {k:<22} {val}")
    for _, n in reparto.no_caben.iterrows():
        print(f"  ! {n['cliente']} ({n['pedidos']}): {n['motivo']}")



def imprimir_propuestas(propuestas) -> None:
    print("\nPropuesta de día para pedidos listos sin fecha:")
    if propuestas.empty:
        print("  (ninguno)")
    for _, p in propuestas.iterrows():
        if p["dia_propuesto"] is not None and not pd.isna(p["dia_propuesto"]):
            print(f"  {p['cliente']:<22} {nombre_dia(p['dia_propuesto']):<17}  "
                  f"+{int(p['minutos_extra'])} min, +{p['km_extra']:.1f} km  ({p['pedidos']})")
        else:
            print(f"  {p['cliente']:<22} {p['nota']}  ({p['pedidos']})")


if __name__ == "__main__":
    raise SystemExit(main())
