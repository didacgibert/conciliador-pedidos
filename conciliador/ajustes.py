"""Ajustes del programa con ventana: se guardan en la carpeta del usuario, no en el programa.

En Windows: %APPDATA%\\ConciliadorPedidos\\ajustes.json. Así, al actualizar el programa
(descomprimir una versión nueva), la configuración no se pierde. También vive ahí la
caché de direcciones y distancias.
"""

from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path

from .diario import FICHEROS, Config

CARPETA = Path(os.environ.get("APPDATA") or Path.home() / ".config") / "ConciliadorPedidos"

POR_DEFECTO = {
    "carpeta_datos": "",
    "carpeta_informes": "",  # vacío = subcarpeta "Informes" dentro de la de datos
    "hora_salida": "08:00",
    "hora_limite": "18:00",
    "furgonetas": 1,
    "dias_propuesta": 10,
    "correo": {"servidor": "smtp.gmail.com", "puerto": 587, "usuario": "",
               "contrasena": "", "destinatarios": ""},
}


def leer_ajustes(carpeta: Path = CARPETA) -> dict:
    """Ajustes guardados, completados con los valores por defecto."""
    ajustes = copy.deepcopy(POR_DEFECTO)
    ruta = Path(carpeta) / "ajustes.json"
    if ruta.exists():
        guardados = json.loads(ruta.read_text(encoding="utf-8"))
        correo = {**ajustes["correo"], **guardados.get("correo", {})}
        ajustes.update(guardados)
        ajustes["correo"] = correo
    return ajustes


def guardar_ajustes(ajustes: dict, carpeta: Path = CARPETA) -> None:
    Path(carpeta).mkdir(parents=True, exist_ok=True)
    (Path(carpeta) / "ajustes.json").write_text(
        json.dumps(ajustes, ensure_ascii=False, indent=2), encoding="utf-8")


def validar(ajustes: dict) -> list[str]:
    """Errores que impiden guardar los ajustes (lista vacía si todo está bien)."""
    errores = []
    if not ajustes.get("carpeta_datos"):
        errores.append("Elige la carpeta donde están los Excel.")
    for clave, nombre in [("hora_salida", "La hora de salida"), ("hora_limite", "La hora límite")]:
        if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", str(ajustes.get(clave, ""))):
            errores.append(f"{nombre} debe tener el formato 08:00.")
    if not errores and ajustes["hora_salida"].zfill(5) >= ajustes["hora_limite"].zfill(5):
        errores.append("La hora límite debe ser posterior a la de salida.")
    if not str(ajustes.get("dias_propuesta", "")).isdigit() or int(ajustes["dias_propuesta"]) < 1:
        errores.append("Los días para proponer deben ser un número (por ejemplo, 10).")
    correo = ajustes.get("correo", {})
    if correo.get("usuario") and not correo.get("destinatarios"):
        errores.append("Falta a quién enviar el correo.")
    if correo.get("usuario") and not str(correo.get("puerto", "")).isdigit():
        errores.append("El puerto del correo debe ser un número (normalmente 587).")
    return errores


def configurado(ajustes: dict) -> bool:
    return bool(ajustes.get("carpeta_datos"))


def carpeta_informes(ajustes: dict) -> Path:
    return Path(ajustes["carpeta_informes"] or Path(ajustes["carpeta_datos"]) / "Informes")


def a_config(ajustes: dict) -> Config:
    """Convierte los ajustes de la ventana en la configuración de la ejecución diaria."""
    if not configurado(ajustes):
        raise ValueError("Falta elegir la carpeta de los Excel en Configuración.")
    datos = Path(ajustes["carpeta_datos"])
    correo = dict(ajustes["correo"])
    if not correo.get("usuario") or not correo.get("destinatarios"):
        correo = {}
    return Config(
        ficheros={n: datos / f"{n}.xlsx" for n in FICHEROS},
        carpeta_informes=carpeta_informes(ajustes),
        hora_salida=ajustes["hora_salida"],
        hora_limite=ajustes["hora_limite"],
        furgonetas=int(ajustes["furgonetas"]),
        dias_propuesta=int(ajustes["dias_propuesta"]),
        correo=correo,
    )
