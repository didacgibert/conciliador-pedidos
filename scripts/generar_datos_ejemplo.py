"""Genera datos ficticios de una tienda de mobiliario a medida para probar el conciliador."""

from __future__ import annotations

import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

PRODUCTOS = [
    "Sofá 3 plazas", "Mesa comedor roble", "Silla tapizada", "Aparador lacado",
    "Cabecero a medida", "Lámpara de pie", "Alfombra 200x300", "Estantería nogal",
    "Mesa de centro", "Butaca", "Colchón 150", "Armario 2 puertas",
]
CLIENTES = ["Família Puig", "Sra. Vidal", "Hotel Mas Roig", "Sr. Ferrer", "Despatx Soler",
            "Família Costa", "Restaurant La Riera", "Sra. Martí", "Sr. Pagès", "Família Serra"]

# Clientes ficticios: solo el municipio, para que la ruta use distancias reales.
# viajes_pagados: si está vacío cuenta como 1 (se espera a tener todos sus pedidos).
# telefono: vacío a propósito; un número inventado podría ser de alguien real.
# idioma: el del mensaje de WhatsApp (ca, es, en, fr); vacío = castellano.
FICHAS_CLIENTES = [
    {"cliente": "Família Puig", "direccion": "Figueres, Girona", "idioma": "ca"},
    {"cliente": "Sra. Vidal", "direccion": "Olot, Girona", "idioma": "ca"},
    {"cliente": "Hotel Mas Roig", "direccion": "Palafrugell, Girona",
     "franja_inicio": "09:00", "franja_fin": "12:00", "viajes_pagados": 2, "idioma": "en"},
    {"cliente": "Sr. Ferrer", "direccion": "Blanes, Girona"},
    {"cliente": "Despatx Soler", "direccion": "Banyoles, Girona",
     "franja_inicio": "09:00", "franja_fin": "14:00", "viajes_pagados": 2, "idioma": "ca"},
    {"cliente": "Família Costa", "direccion": "Lloret de Mar, Girona", "viajes_pagados": 2},
    {"cliente": "Restaurant La Riera", "direccion": "Sant Feliu de Guíxols, Girona",
     "franja_inicio": "10:00", "franja_fin": "12:30", "idioma": "fr"},
    {"cliente": "Sra. Martí", "direccion": "La Bisbal d'Empordà, Girona"},
    {"cliente": "Sr. Pagès", "direccion": "Ripoll, Girona"},
    {"cliente": "Família Serra", "direccion": "Salt, Girona"},
]

# Minutos de montaje por unidad; lo que no aparece (lámparas, alfombras...) no se monta
MONTAJE = [
    {"producto": "Sofá 3 plazas", "minutos_montaje": 15},
    {"producto": "Mesa comedor roble", "minutos_montaje": 30},
    {"producto": "Aparador lacado", "minutos_montaje": 20},
    {"producto": "Cabecero a medida", "minutos_montaje": 25},
    {"producto": "Estantería nogal", "minutos_montaje": 30},
    {"producto": "Armario 2 puertas", "minutos_montaje": 60},
    {"producto": "Colchón 150", "minutos_montaje": 5},
]


def generar(destino: Path, hoy: date, semilla: int = 7, n_pedidos: int = 30) -> None:
    rnd = random.Random(semilla)
    pedidos, llegadas, entregas = [], [], []
    completos = set()

    for i in range(1, n_pedidos + 1):
        codigo = f"P-{2026_000 + i}"
        cliente = rnd.choice(CLIENTES)
        lineas = rnd.sample(PRODUCTOS, rnd.randint(1, 4))
        escenario = rnd.choices(["completo", "parcial", "nada"], weights=[5, 3, 2])[0]
        if escenario == "completo":
            completos.add(codigo)

        for producto in lineas:
            cantidad = rnd.choice([1, 1, 1, 2, 4, 6])
            pedidos.append({"pedido": codigo, "cliente": cliente,
                            "producto": producto, "cantidad": cantidad})
            if escenario == "completo" or (escenario == "parcial" and rnd.random() < 0.5):
                llegadas.append({"fecha": hoy - timedelta(days=rnd.randint(1, 20)),
                                 "pedido": codigo, "producto": producto, "cantidad": cantidad})

        # Algunas entregas se planifican y otras se olvidan (el problema real)
        if rnd.random() < 0.7:
            entregas.append({"pedido": codigo,
                             "fecha_entrega": hoy + timedelta(days=rnd.randint(-2, 12))})

    # Casos típicos del día a día: material sin pedido y un error de referencia
    llegadas.append({"fecha": hoy - timedelta(days=3), "pedido": None,
                     "producto": "Butaca", "cantidad": 2})
    llegadas.append({"fecha": hoy - timedelta(days=5), "pedido": "P-2026999",
                     "producto": "Mesa de centro", "cantidad": 1})

    # Las entregas pasadas de pedidos completos ya se hicieron: el transportista las marcó
    for e in entregas:
        e["entregado"] = "sí" if e["fecha_entrega"] < hoy and e["pedido"] in completos else None

    destino.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(pedidos).to_excel(destino / "pedidos.xlsx", index=False)
    pd.DataFrame(llegadas).to_excel(destino / "llegadas.xlsx", index=False)
    pd.DataFrame(entregas).to_excel(destino / "entregas.xlsx", index=False)
    pd.DataFrame(FICHAS_CLIENTES, columns=["cliente", "direccion", "franja_inicio", "franja_fin",
                                           "viajes_pagados", "telefono", "idioma"]
                 ).to_excel(destino / "clientes.xlsx", index=False)
    pd.DataFrame(MONTAJE).to_excel(destino / "montaje.xlsx", index=False)
    print(f"Datos de ejemplo generados en {destino}/")


if __name__ == "__main__":
    generar(Path(__file__).resolve().parent.parent / "datos_ejemplo", hoy=date(2026, 12, 15))
