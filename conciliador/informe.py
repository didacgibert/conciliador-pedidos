"""Genera el informe Excel con resumen, estado de pedidos, alertas y detalle de líneas."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .core import ENTREGADO, LISTO, PARCIAL, PENDIENTE, Resultado
from .rutas import Ruta

CABECERA = PatternFill("solid", fgColor="1F3A5F")
COLORES_ESTADO = {
    LISTO: PatternFill("solid", fgColor="D9EAD3"),
    PARCIAL: PatternFill("solid", fgColor="FFF2CC"),
    PENDIENTE: PatternFill("solid", fgColor="F4CCCC"),
    ENTREGADO: PatternFill("solid", fgColor="CFE2F3"),
}
COLORES_PRIORIDAD = {
    "Alta": PatternFill("solid", fgColor="F4CCCC"),
    "Media": PatternFill("solid", fgColor="FFF2CC"),
    "Baja": PatternFill("solid", fgColor="EFEFEF"),
}


def escribir_informe(resultado: Resultado, ruta: str | Path, reparto: Ruta | None = None,
                     propuestas: pd.DataFrame | None = None) -> Path:
    ruta = Path(ruta)
    resumen = pd.DataFrame(
        list(resultado.resumen().items()), columns=["Indicador", "Valor"]
    )
    pedidos = resultado.pedidos.rename(columns={
        "pedido": "Pedido", "cliente": "Cliente", "lineas": "Líneas",
        "unidades": "Unidades", "recibidas": "Recibidas", "pendientes": "Pendientes",
        "completado_%": "% completado", "estado": "Estado", "fecha_entrega": "Entrega prevista",
    })[["Pedido", "Cliente", "Estado", "% completado", "Unidades", "Recibidas",
        "Pendientes", "Líneas", "Entrega prevista"]]
    alertas = resultado.alertas.rename(columns={
        "prioridad": "Prioridad", "tipo": "Tipo", "pedido": "Pedido", "detalle": "Detalle",
    })
    lineas = resultado.lineas.rename(columns={
        "pedido": "Pedido", "cliente": "Cliente", "producto": "Producto",
        "cantidad": "Pedidas", "recibido": "Recibidas", "pendiente": "Pendientes",
        "exceso": "Exceso",
    })

    with pd.ExcelWriter(ruta, engine="openpyxl") as writer:
        resumen.to_excel(writer, sheet_name="Resumen", index=False)
        alertas.to_excel(writer, sheet_name="Alertas", index=False)
        pedidos.to_excel(writer, sheet_name="Pedidos", index=False)
        lineas.to_excel(writer, sheet_name="Líneas", index=False)
        if reparto is not None:
            _hoja_ruta(writer, reparto)
        if propuestas is not None:
            propuestas.rename(columns={
                "cliente": "Cliente", "pedidos": "Pedidos", "dia_propuesto": "Día propuesto",
                "minutos_extra": "Minutos extra", "km_extra": "Km extra",
                "paradas_ese_dia": "Paradas ese día", "nota": "Nota", "whatsapp": "WhatsApp",
            }).to_excel(writer, sheet_name="Propuestas", index=False)
            _enlaces(writer.sheets["Propuestas"])

        ws = writer.sheets["Resumen"]
        ws.cell(row=len(resumen) + 3, column=1,
                value=f"Fecha de referencia: {resultado.hoy:%d/%m/%Y}").font = Font(italic=True)

        for nombre, ws in writer.sheets.items():
            _formatear(ws)

        _colorear(writer.sheets["Pedidos"], "Estado", COLORES_ESTADO)
        _colorear(writer.sheets["Alertas"], "Prioridad", COLORES_PRIORIDAD)
        for celda in writer.sheets["Pedidos"]["I"][1:]:
            celda.number_format = "DD/MM/YYYY"
        if propuestas is not None:
            for celda in writer.sheets["Propuestas"]["C"][1:]:
                celda.number_format = "DD/MM/YYYY"

    return ruta


def _hoja_ruta(writer, reparto: Ruta) -> None:
    """Hoja con el orden de visita, el resumen de la ruta y los clientes que no caben."""
    visitas = reparto.visitas.rename(columns={
        "furgoneta": "Furgoneta", "orden": "Orden", "cliente": "Cliente",
        "direccion": "Dirección", "pedidos": "Pedidos", "llegada": "Llegada",
        "salida": "Salida", "espera_min": "Espera (min)", "servicio_min": "Servicio (min)",
        "km": "Km tramo", "whatsapp": "WhatsApp",
    })
    visitas.to_excel(writer, sheet_name="Ruta", index=False)
    ws = writer.sheets["Ruta"]
    _enlaces(ws)
    # Resumen y avisos debajo, en las columnas Cliente y Dirección (que ya son anchas),
    # para no ensanchar las columnas numéricas de la tabla
    col = visitas.columns.get_loc("Cliente") + 1
    fila = len(visitas) + 3
    for indicador, valor in reparto.resumen().items():
        ws.cell(row=fila, column=col, value=indicador).font = Font(bold=True)
        ws.cell(row=fila, column=col + 1, value=valor).alignment = Alignment(horizontal="left")
        fila += 1
    if not reparto.no_caben.empty:
        fila += 1
        ws.cell(row=fila, column=col, value="No caben en la ruta").font = Font(bold=True)
        for _, n in reparto.no_caben.iterrows():
            fila += 1
            for desplazamiento, valor in enumerate([n["cliente"], n["motivo"], n["pedidos"]]):
                celda = ws.cell(row=fila, column=col + desplazamiento, value=valor)
                celda.fill = COLORES_PRIORIDAD["Alta"]


def _enlaces(ws) -> None:
    """Convierte la columna WhatsApp en enlaces "Enviar" que se abren con un clic."""
    columnas = {c.value: c.column for c in ws[1]}
    if "WhatsApp" not in columnas:
        return
    for fila in ws.iter_rows(min_row=2, min_col=columnas["WhatsApp"], max_col=columnas["WhatsApp"]):
        celda = fila[0]
        if isinstance(celda.value, str) and celda.value.startswith("https://wa.me/"):
            celda.hyperlink = celda.value
            celda.value = "Enviar"
            celda.style = "Hyperlink"


def _formatear(ws) -> None:
    for celda in ws[1]:
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = CABECERA
        celda.alignment = Alignment(vertical="center")
    ws.freeze_panes = "A2"
    for i, columna in enumerate(ws.columns, start=1):
        largo = max(len(str(c.value)) if c.value is not None else 0 for c in columna)
        ws.column_dimensions[get_column_letter(i)].width = min(max(largo + 2, 10), 70)


def _colorear(ws, cabecera: str, colores: dict) -> None:
    columnas = {c.value: c.column for c in ws[1]}
    if cabecera not in columnas:
        return
    col = columnas[cabecera]
    for fila in ws.iter_rows(min_row=2):
        relleno = colores.get(fila[col - 1].value)
        if relleno:
            for celda in fila:
                celda.fill = relleno
