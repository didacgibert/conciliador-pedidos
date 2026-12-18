"""Geocodificación (Nominatim) y matriz de tiempos y distancias por carretera (OSRM).

Las dos cosas se guardan en caché en disco para no repetir peticiones. Las funciones
reciben `pedir` como parámetro para que los tests puedan usar respuestas guardadas
sin conexión a internet.
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OSRM_URL = "https://router.project-osrm.org/table/v1/driving/"
# Nominatim exige un User-Agent que identifique la aplicación (no un navegador genérico)
USER_AGENT = "conciliador-pedidos/0.2 (proyecto de portfolio en Python)"
CARPETA_CACHE = Path("cache")

Coordenada = tuple[float, float]  # (latitud, longitud)
Pedir = Callable[[str, dict], object]


def pedir_json(url: str, parametros: dict) -> object:
    """Hace una petición GET y devuelve el JSON de la respuesta."""
    completa = f"{url}?{urllib.parse.urlencode(parametros)}" if parametros else url
    peticion = urllib.request.Request(completa, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(peticion, timeout=30) as respuesta:
        return json.load(respuesta)


def _leer_cache(ruta: Path) -> dict:
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else {}


def _guardar_cache(ruta: Path, datos: dict) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")


def geocodificar(
    direcciones: list[str],
    pedir: Pedir = pedir_json,
    carpeta_cache: Path = CARPETA_CACHE,
    pausa: float = 1.0,
) -> dict[str, Coordenada | None]:
    """Convierte direcciones en coordenadas. Devuelve None si Nominatim no la encuentra."""
    ruta_cache = Path(carpeta_cache) / "geocodificacion.json"
    cache = _leer_cache(ruta_cache)
    hubo_peticion = False
    for direccion in dict.fromkeys(direcciones):
        if direccion in cache:
            continue
        if hubo_peticion:
            time.sleep(pausa)  # Nominatim: máximo 1 petición por segundo
        datos = pedir(NOMINATIM_URL, {"q": direccion, "format": "json", "limit": 1,
                                      "countrycodes": "es"})
        hubo_peticion = True
        if datos:
            cache[direccion] = [float(datos[0]["lat"]), float(datos[0]["lon"])]
    if hubo_peticion:
        _guardar_cache(ruta_cache, cache)
    return {d: tuple(cache[d]) if d in cache else None for d in direcciones}


def matriz_osrm(coordenadas: list[Coordenada], pedir: Pedir = pedir_json):
    """Pide a OSRM los minutos y km por carretera entre todos los puntos."""
    puntos = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in coordenadas)
    datos = pedir(OSRM_URL + puntos, {"annotations": "duration,distance"})
    if datos.get("code") != "Ok":
        raise RuntimeError(f"OSRM no ha podido calcular la matriz: {datos.get('code')}")
    minutos = [[s / 60 for s in fila] for fila in datos["durations"]]
    km = [[m / 1000 for m in fila] for fila in datos["distances"]]
    return minutos, km


def matriz_tiempos(
    coordenadas: list[Coordenada],
    proveedor: Callable = matriz_osrm,
    pedir: Pedir = pedir_json,
    carpeta_cache: Path = CARPETA_CACHE,
) -> tuple[list[list[float]], list[list[float]]]:
    """Devuelve (minutos, km) entre cada par de puntos, usando la caché si ya se pidió.

    Para cambiar a OpenRouteService o Google basta con pasar otro `proveedor` que
    reciba las coordenadas y devuelva las dos matrices igual que `matriz_osrm`.
    """
    ruta_cache = Path(carpeta_cache) / "matrices.json"
    cache = _leer_cache(ruta_cache)
    clave = proveedor.__name__ + "|" + ";".join(f"{lat:.6f},{lon:.6f}" for lat, lon in coordenadas)
    if clave not in cache:
        minutos, km = proveedor(coordenadas, pedir=pedir)
        cache[clave] = {"minutos": minutos, "km": km}
        _guardar_cache(ruta_cache, cache)
    return cache[clave]["minutos"], cache[clave]["km"]
