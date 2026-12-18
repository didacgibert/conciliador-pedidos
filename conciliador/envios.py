"""Regla de negocio: qué pedidos se pueden enviar ya.

Un pedido solo sale cuando ha llegado todo su material (estado LISTO). Además, depende
de los viajes que ha pagado el cliente (columna `viajes_pagados` de clientes.xlsx):

- 1 viaje (o sin indicar): se espera a que estén LISTOS todos sus pedidos y va todo junto.
- 2 o más viajes: cada pedido sale en cuanto está LISTO.
"""

from __future__ import annotations

import pandas as pd

from .core import ENTREGADO, LISTO, Resultado


def viajes_pagados(clientes: pd.DataFrame) -> dict[str, int]:
    """Viajes pagados por cliente. Si no se indica, cuenta como 1 (nunca un viaje sin pagar)."""
    if "viajes_pagados" not in clientes.columns:
        return {}
    viajes = pd.to_numeric(clientes["viajes_pagados"], errors="coerce").fillna(1).astype(int)
    return dict(zip(clientes["cliente"].astype(str).str.strip(), viajes))


def estado_envio(resultado: Resultado, clientes: pd.DataFrame) -> pd.DataFrame:
    """Una fila por pedido con `enviable` (True/False) y el `motivo` si no se puede enviar."""
    envio = resultado.pedidos[["pedido", "cliente", "estado", "fecha_entrega"]].copy()
    envio["viajes_pagados"] = envio["cliente"].map(viajes_pagados(clientes)).fillna(1).astype(int)

    sin_material = (
        envio[~envio["estado"].isin([LISTO, ENTREGADO])].groupby("cliente")["pedido"]
        .apply(lambda s: ", ".join(sorted(s)))
    )

    def motivo(fila) -> str:
        if fila["estado"] == ENTREGADO:
            return "Ya entregado"
        if fila["estado"] != LISTO:
            return "Falta material"
        if fila["viajes_pagados"] <= 1 and fila["cliente"] in sin_material.index:
            return f"Ha pagado 1 viaje: espera a {sin_material[fila['cliente']]}"
        return ""

    envio["motivo"] = envio.apply(motivo, axis=1) if not envio.empty else ""
    envio["enviable"] = envio["motivo"] == ""
    return envio
