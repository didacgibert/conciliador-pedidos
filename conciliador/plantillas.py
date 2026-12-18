"""Plantillas Excel vacías para empezar: cada fichero con sus columnas y una fila de ejemplo.

Nunca sobrescribe un fichero que ya exista, para no borrar datos de la tienda.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

# Una fila de ejemplo por fichero para que se entienda qué va en cada columna
PLANTILLAS = {
    "pedidos": [{"pedido": "P-0001", "cliente": "EJEMPLO (borra esta fila)",
                 "producto": "Sofá 3 plazas", "cantidad": 1}],
    "llegadas": [{"fecha": "2026-01-15", "pedido": "P-0001",
                  "producto": "Sofá 3 plazas", "cantidad": 1}],
    "entregas": [{"pedido": "P-0001", "fecha_entrega": "2026-01-20", "entregado": ""}],
    "clientes": [{"cliente": "EJEMPLO (borra esta fila)", "direccion": "Calle y número, Municipio",
                  "franja_inicio": "09:00", "franja_fin": "13:00", "viajes_pagados": 1,
                  "telefono": "", "idioma": "ca"}],
    "montaje": [{"producto": "Sofá 3 plazas", "minutos_montaje": 15}],
}


def crear_plantillas(carpeta: str | Path) -> tuple[list[Path], list[Path]]:
    """Crea las que faltan. Devuelve (creadas, ya existían)."""
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    creadas, existentes = [], []
    for nombre, filas in PLANTILLAS.items():
        ruta = carpeta / f"{nombre}.xlsx"
        if ruta.exists():
            existentes.append(ruta)
            continue
        pd.DataFrame(filas).to_excel(ruta, index=False)
        creadas.append(ruta)
    return creadas, existentes
