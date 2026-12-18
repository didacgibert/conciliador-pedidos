"""Lógica de conciliación entre pedidos, llegadas de material y entregas planificadas."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

LISTO = "LISTO"
PARCIAL = "PARCIAL"
PENDIENTE = "PENDIENTE"
ENTREGADO = "ENTREGADO"

# Valores que cuentan como "entregado" en la columna opcional `entregado` de entregas
MARCAS_ENTREGADO = {"sí", "si", "x", "ok", "yes", "entregado", "1", "true", "verdadero"}

COLUMNAS_PEDIDOS = ["pedido", "cliente", "producto", "cantidad"]
COLUMNAS_LLEGADAS = ["fecha", "pedido", "producto", "cantidad"]
COLUMNAS_ENTREGAS = ["pedido", "fecha_entrega"]


@dataclass
class Resultado:
    lineas: pd.DataFrame
    pedidos: pd.DataFrame
    alertas: pd.DataFrame
    hoy: date

    def resumen(self) -> dict[str, int]:
        estados = self.pedidos["estado"].value_counts()
        return {
            "Pedidos analizados": len(self.pedidos),
            "Listos para entregar": int(estados.get(LISTO, 0)),
            "Parciales": int(estados.get(PARCIAL, 0)),
            "Pendientes": int(estados.get(PENDIENTE, 0)),
            "Entregados": int(estados.get(ENTREGADO, 0)),
            "Alertas": len(self.alertas),
        }


def validar_columnas(df: pd.DataFrame, columnas: list[str], nombre: str) -> None:
    faltan = [c for c in columnas if c not in df.columns]
    if faltan:
        raise ValueError(f"Al fichero de {nombre} le faltan columnas: {', '.join(faltan)}")


def esta_marcado(valor) -> bool:
    """'sí', 'x', True o una fecha en la columna `entregado` -> True. Vacío o 'no' -> False."""
    if valor is None or (not isinstance(valor, str) and pd.isna(valor)):
        return False
    if isinstance(valor, bool):
        return valor
    if hasattr(valor, "year"):  # han apuntado la fecha de entrega
        return True
    return str(valor).strip().lower() in MARCAS_ENTREGADO


def _normalizar(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for col in ("pedido", "producto", "cliente"):
        if col in df.columns:
            df[col] = df[col].astype("string").str.strip()
    return df


def conciliar(
    pedidos: pd.DataFrame,
    llegadas: pd.DataFrame,
    entregas: pd.DataFrame,
    hoy: date | None = None,
    dias_aviso: int = 3,
) -> Resultado:
    """Cruza lo pedido con lo recibido y lo planificado, y devuelve estado y alertas."""
    hoy = hoy or date.today()
    validar_columnas(pedidos, COLUMNAS_PEDIDOS, "pedidos")
    validar_columnas(llegadas, COLUMNAS_LLEGADAS, "llegadas")
    validar_columnas(entregas, COLUMNAS_ENTREGAS, "entregas")

    pedidos = _normalizar(pedidos)
    llegadas = _normalizar(llegadas)
    entregas = _normalizar(entregas)
    entregas["fecha_entrega"] = pd.to_datetime(entregas["fecha_entrega"]).dt.date
    # Columna opcional: la marca el transportista o la tienda cuando el pedido se entrega
    entregas["entregado"] = (entregas["entregado"].map(esta_marcado).astype(bool)
                             if "entregado" in entregas.columns else False)
    entregados = set(entregas.loc[entregas["entregado"], "pedido"])

    # 1. Líneas: lo pedido frente a lo recibido, por pedido y producto
    pedido_lineas = (
        pedidos.groupby(["pedido", "cliente", "producto"], as_index=False)["cantidad"].sum()
    )
    con_pedido = llegadas[llegadas["pedido"].notna() & (llegadas["pedido"] != "")]
    recibido = (
        con_pedido.groupby(["pedido", "producto"], as_index=False)["cantidad"]
        .sum()
        .rename(columns={"cantidad": "recibido"})
    )
    lineas = pedido_lineas.merge(recibido, on=["pedido", "producto"], how="left")
    lineas["recibido"] = lineas["recibido"].fillna(0).astype(int)
    lineas["pendiente"] = (lineas["cantidad"] - lineas["recibido"]).clip(lower=0)
    lineas["exceso"] = (lineas["recibido"] - lineas["cantidad"]).clip(lower=0)

    # 2. Estado de cada pedido
    agg = lineas.groupby(["pedido", "cliente"], as_index=False).agg(
        lineas=("producto", "count"),
        unidades=("cantidad", "sum"),
        pendientes=("pendiente", "sum"),
    )
    agg["recibidas"] = (agg["unidades"] - agg["pendientes"]).astype(int)
    agg["completado_%"] = (agg["recibidas"] / agg["unidades"] * 100).round(0).astype(int)
    agg["estado"] = PENDIENTE
    agg.loc[agg["recibidas"] > 0, "estado"] = PARCIAL
    agg.loc[agg["pendientes"] == 0, "estado"] = LISTO
    agg.loc[agg["pedido"].isin(entregados), "estado"] = ENTREGADO

    proxima = entregas.groupby("pedido", as_index=False)["fecha_entrega"].min()
    resumen_pedidos = agg.merge(proxima, on="pedido", how="left")

    # 3. Alertas
    alertas: list[dict] = []

    for _, p in resumen_pedidos.iterrows():
        if p["estado"] == ENTREGADO:
            continue
        sin_fecha = pd.isna(p["fecha_entrega"])
        if p["estado"] == LISTO and sin_fecha:
            alertas.append(_alerta(
                "Alta", "Listo sin entrega programada", p["pedido"],
                "Todo el material ha llegado y el pedido no tiene fecha de entrega.",
            ))
        if p["estado"] == LISTO and not sin_fecha and p["fecha_entrega"] < hoy:
            alertas.append(_alerta(
                "Media", "Entrega sin confirmar", p["pedido"],
                f"Estaba prevista el {p['fecha_entrega']:%d/%m/%Y} y no consta como entregado. "
                "Márcalo en entregas o vuelve a programarlo.",
            ))
        if not sin_fecha and p["estado"] != LISTO:
            if p["fecha_entrega"] < hoy:
                alertas.append(_alerta(
                    "Alta", "Entrega vencida sin material", p["pedido"],
                    f"Entrega prevista el {p['fecha_entrega']:%d/%m/%Y} y faltan "
                    f"{int(p['pendientes'])} unidades.",
                ))
            elif p["fecha_entrega"] <= hoy + timedelta(days=dias_aviso):
                alertas.append(_alerta(
                    "Media", "Entrega próxima sin material", p["pedido"],
                    f"Entrega prevista el {p['fecha_entrega']:%d/%m/%Y} y faltan "
                    f"{int(p['pendientes'])} unidades.",
                ))

    sin_asignar = llegadas[llegadas["pedido"].isna() | (llegadas["pedido"] == "")]
    for _, l in sin_asignar.iterrows():
        alertas.append(_alerta(
            "Media", "Llegada sin pedido asignado", "",
            f"{int(l['cantidad'])} × {l['producto']} recibido el "
            f"{pd.to_datetime(l['fecha']):%d/%m/%Y} sin pedido.",
        ))

    claves_pedidas = set(zip(pedido_lineas["pedido"], pedido_lineas["producto"]))
    pedidos_existentes = set(pedido_lineas["pedido"])
    for _, r in recibido.iterrows():
        if (r["pedido"], r["producto"]) in claves_pedidas:
            continue
        motivo = (
            "El pedido no existe." if r["pedido"] not in pedidos_existentes
            else "El producto no figura en el pedido."
        )
        alertas.append(_alerta(
            "Media", "Llegada que no cuadra", r["pedido"],
            f"{int(r['recibido'])} × {r['producto']}. {motivo}",
        ))

    for _, ln in lineas[lineas["exceso"] > 0].iterrows():
        alertas.append(_alerta(
            "Baja", "Exceso de material", ln["pedido"],
            f"{ln['producto']}: pedidas {int(ln['cantidad'])}, recibidas {int(ln['recibido'])}.",
        ))

    orden = {"Alta": 0, "Media": 1, "Baja": 2}
    df_alertas = pd.DataFrame(alertas, columns=["prioridad", "tipo", "pedido", "detalle"])
    if not df_alertas.empty:
        df_alertas = df_alertas.sort_values(
            by=["prioridad", "pedido"], key=lambda s: s.map(orden) if s.name == "prioridad" else s
        ).reset_index(drop=True)

    resumen_pedidos = resumen_pedidos.sort_values(
        by=["estado", "pedido"],
        key=lambda s: (s.map({LISTO: 0, PARCIAL: 1, PENDIENTE: 2, ENTREGADO: 3})
                       if s.name == "estado" else s),
    ).reset_index(drop=True)

    return Resultado(lineas=lineas, pedidos=resumen_pedidos, alertas=df_alertas, hoy=hoy)


def _alerta(prioridad: str, tipo: str, pedido: str, detalle: str) -> dict:
    return {"prioridad": prioridad, "tipo": tipo, "pedido": pedido, "detalle": detalle}
