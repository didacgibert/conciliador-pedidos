"""Ejecución diaria automática, pensada para el ordenador de la tienda.

Se lanza al encender el ordenador (ver scripts/ejecutar_diario.bat) y hace:

1. Si ya se ha ejecutado hoy, no hace nada: el ordenador puede reiniciarse varias veces.
2. Lee los Excel de la carpeta compartida (rutas en config.ini).
3. Concilia, propone días de entrega y planifica la ruta de hoy.
4. Guarda el informe con la fecha en el nombre.
5. Envía el resumen por correo con el informe adjunto.

Uso: python -m conciliador.diario --config config.ini [--forzar]
"""

from __future__ import annotations

import argparse
import configparser
import logging
import smtplib
from dataclasses import dataclass, field
from datetime import date, datetime
from email.message import EmailMessage
from pathlib import Path

import pandas as pd

from . import geo
from .core import Resultado, conciliar
from .informe import escribir_informe
from .mensajes import nombre_dia
from .propuestas import proponer_dias
from .rutas import Ruta, planificar_ruta

log = logging.getLogger("conciliador")

FICHEROS = ["pedidos", "llegadas", "entregas", "clientes", "montaje"]
OBLIGATORIOS = ["pedidos", "llegadas", "entregas"]
MARCA = ".ultima_ejecucion"


@dataclass
class Config:
    ficheros: dict[str, Path]
    carpeta_informes: Path
    hora_salida: str = "08:00"
    hora_limite: str = "18:00"
    furgonetas: int = 1
    dias_propuesta: int = 10
    correo: dict = field(default_factory=dict)  # vacío = no se envía correo


def leer_config(ruta: str | Path) -> Config:
    ini = configparser.ConfigParser(interpolation=None)  # sin interpolar: las contraseñas pueden llevar %
    if not ini.read(ruta, encoding="utf-8"):
        raise FileNotFoundError(f"No encuentro el fichero de configuración: {ruta}")
    carpeta = Path(ini["datos"]["carpeta"])
    ficheros = {n: carpeta / ini["datos"].get(n, f"{n}.xlsx") for n in FICHEROS}
    reparto = ini["reparto"] if ini.has_section("reparto") else {}
    correo = dict(ini["correo"]) if ini.has_section("correo") else {}
    if not correo.get("usuario") or not correo.get("destinatarios"):
        correo = {}
    return Config(
        ficheros=ficheros,
        carpeta_informes=Path(ini["informes"]["carpeta"]),
        hora_salida=reparto.get("hora_salida", "08:00"),
        hora_limite=reparto.get("hora_limite", "18:00"),
        furgonetas=int(reparto.get("furgonetas", 1)),
        dias_propuesta=int(reparto.get("dias_propuesta", 10)),
        correo=correo,
    )


def _leer(ruta: Path) -> pd.DataFrame:
    return pd.read_csv(ruta) if ruta.suffix.lower() == ".csv" else pd.read_excel(ruta)


def ya_ejecutado_hoy(config: Config, hoy: date) -> bool:
    marca = config.carpeta_informes / MARCA
    return marca.exists() and marca.read_text(encoding="utf-8").strip() == hoy.isoformat()


def guardar_informe(config: Config, hoy: date, resultado: Resultado, reparto: Ruta | None,
                    propuestas: pd.DataFrame | None) -> Path:
    """informe_AAAA-MM-DD.xlsx; si está abierto en Excel (Windows lo bloquea), otro nombre."""
    config.carpeta_informes.mkdir(parents=True, exist_ok=True)
    ruta = config.carpeta_informes / f"informe_{hoy.isoformat()}.xlsx"
    try:
        return escribir_informe(resultado, ruta, reparto, propuestas)
    except PermissionError:
        otra = ruta.with_name(f"informe_{hoy.isoformat()}_{datetime.now():%H%M%S}.xlsx")
        log.warning("%s está abierto; guardo el informe como %s", ruta.name, otra.name)
        return escribir_informe(resultado, otra, reparto, propuestas)


def texto_resumen(resultado: Resultado, reparto: Ruta | None, propuestas: pd.DataFrame | None,
                  avisos: list[str]) -> str:
    """Cuerpo del correo: lo importante del día en texto plano."""
    lineas = [f"Resumen del {nombre_dia(resultado.hoy)}/{resultado.hoy:%Y}", ""]
    lineas += [f"{k}: {v}" for k, v in resultado.resumen().items()]

    altas = resultado.alertas[resultado.alertas["prioridad"] == "Alta"]
    if not altas.empty:
        lineas += ["", "ALERTAS DE PRIORIDAD ALTA"]
        lineas += [f"  - {a['pedido']}: {a['tipo']}. {a['detalle']}" for _, a in altas.iterrows()]

    if reparto is not None:
        if reparto.visitas.empty and reparto.no_caben.empty:
            lineas += ["", "RUTA DE HOY: no hay entregas programadas."]
        else:
            r = reparto.resumen()
            n = r["Paradas en ruta"]
            lineas += ["", f"RUTA DE HOY: {n} {'parada' if n == 1 else 'paradas'}, "
                           f"{r['Km totales']} km, {r['Tiempo total']}"]
            for _, v in reparto.visitas.iterrows():
                if v["cliente"] != "Girona":
                    lineas.append(f"  {v['orden']}. {v['cliente']}: llega {v['llegada']}, "
                                  f"sale {v['salida']}")
            lineas += [f"  ! {n['cliente']} ({n['pedidos']}): {n['motivo']}"
                       for _, n in reparto.no_caben.iterrows()]

    if propuestas is not None and not propuestas.empty:
        lineas += ["", "PEDIDOS LISTOS SIN FECHA (confirmar con el cliente por WhatsApp)"]
        for _, p in propuestas.iterrows():
            if p["dia_propuesto"] is not None and not pd.isna(p["dia_propuesto"]):
                lineas.append(f"  - {p['cliente']}: proponer el {nombre_dia(p['dia_propuesto'])}")
            else:
                lineas.append(f"  - {p['cliente']}: {p['nota']}")

    if avisos:
        lineas += ["", "AVISOS"] + [f"  - {a}" for a in avisos]
    lineas += ["", "El informe completo va adjunto. Los enlaces de WhatsApp están en las hojas "
                   "Ruta y Propuestas."]
    return "\n".join(lineas)


def crear_correo(config: Config, asunto: str, cuerpo: str, adjunto: Path) -> EmailMessage:
    mensaje = EmailMessage()
    mensaje["Subject"] = asunto
    mensaje["From"] = config.correo.get("remitente") or config.correo["usuario"]
    mensaje["To"] = config.correo["destinatarios"]
    mensaje.set_content(cuerpo)
    mensaje.add_attachment(
        adjunto.read_bytes(), maintype="application",
        subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet", filename=adjunto.name)
    return mensaje


def enviar_correo(config: Config, mensaje: EmailMessage) -> None:
    servidor, puerto = config.correo["servidor"], int(config.correo.get("puerto", 587))
    if puerto == 465:
        conexion = smtplib.SMTP_SSL(servidor, puerto, timeout=30)
    else:
        conexion = smtplib.SMTP(servidor, puerto, timeout=30)
        conexion.starttls()
    with conexion:
        conexion.login(config.correo["usuario"], config.correo["contrasena"])
        conexion.send_message(mensaje)


@dataclass
class Ejecucion:
    informe: Path
    resumen: str          # el mismo texto que el correo
    correo_enviado: bool


def ejecutar(config: Config, hoy: date | None = None, forzar: bool = False,
             enviar=enviar_correo, pedir=geo.pedir_json,
             carpeta_cache: Path = geo.CARPETA_CACHE) -> Ejecucion | None:
    """Hace todo el circuito del día. Devuelve None si ya se hizo hoy (y no se fuerza).

    Con `forzar` se vuelve a generar el informe, pero el correo solo sale una vez al día:
    así pulsar varias veces el botón del programa no llena el buzón.
    """
    hoy = hoy or date.today()
    ya_hecho = ya_ejecutado_hoy(config, hoy)
    if not forzar and ya_hecho:
        log.info("Ya se ejecutó hoy (%s): no hago nada.", hoy)
        return None

    faltan = [str(config.ficheros[n]) for n in OBLIGATORIOS if not config.ficheros[n].exists()]
    if faltan:
        raise FileNotFoundError(f"No encuentro: {', '.join(faltan)}")
    datos = {n: _leer(r) for n, r in config.ficheros.items() if r.exists()}
    resultado = conciliar(datos["pedidos"], datos["llegadas"], datos["entregas"], hoy=hoy)

    reparto, propuestas, avisos = None, None, []
    if "clientes" in datos:
        montaje = datos.get("montaje", pd.DataFrame(columns=["producto", "minutos_montaje"]))
        comun = dict(hora_salida=config.hora_salida, hora_limite=config.hora_limite,
                     pedir=pedir, carpeta_cache=carpeta_cache)
        try:
            reparto = planificar_ruta(resultado, datos["clientes"], montaje, dia=hoy,
                                      furgonetas=config.furgonetas, **comun)
        except (RuntimeError, OSError, ValueError) as e:  # p. ej., sin internet
            avisos.append(f"No se ha podido calcular la ruta de hoy: {e}")
        try:
            propuestas = proponer_dias(resultado, datos["clientes"], montaje,
                                       dias=config.dias_propuesta, **comun)
        except (RuntimeError, OSError, ValueError) as e:
            avisos.append(f"No se han podido calcular las propuestas de día: {e}")
    else:
        avisos.append(f"No encuentro {config.ficheros['clientes'].name}: sin ruta ni propuestas.")
    for aviso in avisos:
        log.warning(aviso)

    informe = guardar_informe(config, hoy, resultado, reparto, propuestas)
    log.info("Informe guardado en %s", informe)

    resumen = texto_resumen(resultado, reparto, propuestas, avisos)
    enviado = False
    if config.correo and not ya_hecho:
        altas = int((resultado.alertas["prioridad"] == "Alta").sum())
        paradas = reparto.resumen()["Paradas en ruta"] if reparto is not None else 0
        asunto = f"Pedidos {hoy:%d/%m}: {altas} alertas altas, {paradas} entregas hoy"
        enviar(config, crear_correo(config, asunto, resumen, informe))
        # si falla, no se marca el día: se reintenta al volver a encender
        log.info("Correo enviado a %s", config.correo["destinatarios"])
        enviado = True

    (config.carpeta_informes / MARCA).write_text(hoy.isoformat(), encoding="utf-8")
    return Ejecucion(informe=informe, resumen=resumen, correo_enviado=enviado)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="conciliador.diario", description=__doc__.splitlines()[0])
    ap.add_argument("--config", default="config.ini", help="Fichero de configuración")
    ap.add_argument("--forzar", action="store_true", help="Ejecutar aunque ya se haya hecho hoy")
    args = ap.parse_args(argv)

    config = leer_config(args.config)
    config.carpeta_informes.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(config.carpeta_informes / "conciliador.log", encoding="utf-8"),
                  logging.StreamHandler()],
    )
    try:
        ejecutar(config, forzar=args.forzar)
    except Exception:  # queda en el log para poder revisarlo
        log.exception("La ejecución diaria ha fallado")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
