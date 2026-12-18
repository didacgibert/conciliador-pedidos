"""Mensajes de WhatsApp para el cliente, como enlaces que se abren con el texto ya escrito.

No se envía nada automáticamente: quien lleva la oficina hace clic en "Enviar" en el
Excel, WhatsApp se abre con el mensaje preparado y solo tiene que darle a enviar.
Sin teléfono, el enlace abre WhatsApp igualmente y se elige el contacto a mano.

El mensaje sale en el idioma del cliente (columna `idioma`: ca, es, en o fr).
"""

from __future__ import annotations

import math
import re
from datetime import date
from urllib.parse import quote

import pandas as pd

MARGEN_LLEGADA = 30  # minutos antes y después de la hora estimada
IDIOMA_POR_DEFECTO = "es"

# Cómo puede venir escrito el idioma en clientes.xlsx
SINONIMOS_IDIOMA = {
    "es": ["es", "castellano", "español", "espanol", "spanish", "castellà"],
    "ca": ["ca", "català", "catala", "catalán", "catalan"],
    "en": ["en", "inglés", "ingles", "anglès", "angles", "english"],
    "fr": ["fr", "francés", "frances", "francès", "français", "francais", "french"],
}

# Cada mensaje en singular (un pedido) y en plural (varios), para que la gramática cuadre
TEXTOS = {
    "es": {
        "dias": ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"],
        "propuesta": (
            "Hola, {cliente}. Su pedido {pedidos} ya está listo para entregar. "
            "¿Le iría bien recibirlo el {dia}? "
            "Responda a este mensaje para confirmarlo o proponernos otro día. Gracias.",
            "Hola, {cliente}. Sus pedidos {pedidos} ya están listos para entregar. "
            "¿Le iría bien recibirlos el {dia}? "
            "Responda a este mensaje para confirmarlo o proponernos otro día. Gracias.",
        ),
        "llegada": (
            "Hola, {cliente}. Le recordamos la entrega de su pedido {pedidos} el {dia}. "
            "Llegaremos entre las {desde} y las {hasta}. "
            "Si hay algún problema, responda a este mensaje. Gracias.",
            "Hola, {cliente}. Le recordamos la entrega de sus pedidos {pedidos} el {dia}. "
            "Llegaremos entre las {desde} y las {hasta}. "
            "Si hay algún problema, responda a este mensaje. Gracias.",
        ),
    },
    "ca": {
        "dias": ["dilluns", "dimarts", "dimecres", "dijous", "divendres", "dissabte", "diumenge"],
        "propuesta": (
            "Hola, {cliente}. La seva comanda {pedidos} ja està a punt per lliurar. "
            "Li aniria bé rebre-la el {dia}? "
            "Respongui aquest missatge per confirmar-ho o proposar-nos un altre dia. Gràcies.",
            "Hola, {cliente}. Les seves comandes {pedidos} ja estan a punt per lliurar. "
            "Li aniria bé rebre-les el {dia}? "
            "Respongui aquest missatge per confirmar-ho o proposar-nos un altre dia. Gràcies.",
        ),
        "llegada": (
            "Hola, {cliente}. Li recordem el lliurament de la seva comanda {pedidos} el {dia}. "
            "Arribarem entre les {desde} i les {hasta}. "
            "Si hi ha cap problema, respongui aquest missatge. Gràcies.",
            "Hola, {cliente}. Li recordem el lliurament de les seves comandes {pedidos} "
            "el {dia}. Arribarem entre les {desde} i les {hasta}. "
            "Si hi ha cap problema, respongui aquest missatge. Gràcies.",
        ),
    },
    "en": {
        "dias": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
        "propuesta": (
            "Hello {cliente}, your order {pedidos} is ready for delivery. "
            "Would {dia} suit you? "
            "Please reply to this message to confirm or suggest another day. Thank you.",
            "Hello {cliente}, your orders {pedidos} are ready for delivery. "
            "Would {dia} suit you? "
            "Please reply to this message to confirm or suggest another day. Thank you.",
        ),
        "llegada": (
            "Hello {cliente}, this is a reminder that we will deliver your order {pedidos} "
            "on {dia}. We expect to arrive between {desde} and {hasta}. "
            "If there is any problem, please reply to this message. Thank you.",
            "Hello {cliente}, this is a reminder that we will deliver your orders {pedidos} "
            "on {dia}. We expect to arrive between {desde} and {hasta}. "
            "If there is any problem, please reply to this message. Thank you.",
        ),
    },
    "fr": {
        "dias": ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"],
        "propuesta": (
            "Bonjour {cliente}, votre commande {pedidos} est prête à être livrée. "
            "Le {dia} vous conviendrait-il ? "
            "Répondez à ce message pour confirmer ou nous proposer un autre jour. Merci.",
            "Bonjour {cliente}, vos commandes {pedidos} sont prêtes à être livrées. "
            "Le {dia} vous conviendrait-il ? "
            "Répondez à ce message pour confirmer ou nous proposer un autre jour. Merci.",
        ),
        "llegada": (
            "Bonjour {cliente}, nous vous rappelons la livraison de votre commande {pedidos} "
            "le {dia}. Nous arriverons entre {desde} et {hasta}. "
            "En cas de problème, répondez à ce message. Merci.",
            "Bonjour {cliente}, nous vous rappelons la livraison de vos commandes {pedidos} "
            "le {dia}. Nous arriverons entre {desde} et {hasta}. "
            "En cas de problème, répondez à ce message. Merci.",
        ),
    },
}


def normalizar_telefono(valor) -> str | None:
    """'612 34 56 78', '+34 612...', '0034612...' o 612345678.0 -> '34612345678'."""
    if valor is None or (not isinstance(valor, str) and pd.isna(valor)):
        return None
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)  # Excel guarda los números como 612345678.0
    texto = str(valor).strip()
    digitos = re.sub(r"\D", "", texto)
    if not texto.startswith("+") and digitos.startswith("00"):
        digitos = digitos[2:]
    elif len(digitos) == 9:  # número español sin prefijo
        digitos = "34" + digitos
    return digitos if 10 <= len(digitos) <= 15 else None


def normalizar_idioma(valor) -> str:
    """'Català', 'english', 'FR'... -> 'ca', 'en', 'fr'. Vacío o desconocido -> castellano."""
    if isinstance(valor, str):
        texto = valor.strip().lower()
        for codigo, nombres in SINONIMOS_IDIOMA.items():
            if texto in nombres:
                return codigo
    return IDIOMA_POR_DEFECTO


def idiomas(clientes: pd.DataFrame) -> dict[str, str]:
    if "idioma" not in clientes.columns:
        return {}
    return {str(c).strip(): normalizar_idioma(i)
            for c, i in zip(clientes["cliente"], clientes["idioma"])}


def telefonos(clientes: pd.DataFrame) -> dict[str, str | None]:
    if "telefono" not in clientes.columns:
        return {}
    return {str(c).strip(): normalizar_telefono(t)
            for c, t in zip(clientes["cliente"], clientes["telefono"])}


def enlace_whatsapp(telefono: str | None, texto: str) -> str:
    return f"https://wa.me/{telefono or ''}?text={quote(texto, safe='')}"


def nombre_dia(dia: date, idioma: str = IDIOMA_POR_DEFECTO) -> str:
    """date(2026, 12, 16) -> 'miércoles 16/12' (o 'dimecres 16/12' en catalán...)."""
    return f"{TEXTOS[idioma]['dias'][dia.weekday()]} {dia:%d/%m}"


def _plantilla(tipo: str, pedidos: str, idioma: str) -> str:
    singular, plural = TEXTOS[idioma][tipo]
    return plural if "," in pedidos else singular


def texto_propuesta(cliente: str, pedidos: str, dia: date, idioma: str = IDIOMA_POR_DEFECTO) -> str:
    return _plantilla("propuesta", pedidos, idioma).format(
        cliente=cliente, pedidos=pedidos, dia=nombre_dia(dia, idioma))


def texto_llegada(cliente: str, pedidos: str, dia: date, inicio: float,
                  idioma: str = IDIOMA_POR_DEFECTO) -> str:
    """`inicio`: minutos desde medianoche a los que se empieza a descargar."""
    desde = math.floor((inicio - MARGEN_LLEGADA) / 15) * 15  # redondeo a cuartos de hora
    hasta = math.ceil((inicio + MARGEN_LLEGADA) / 15) * 15
    return _plantilla("llegada", pedidos, idioma).format(
        cliente=cliente, pedidos=pedidos, dia=nombre_dia(dia, idioma),
        desde=_hora(desde), hasta=_hora(hasta))


def _hora(minutos: int) -> str:
    return f"{minutos // 60:02d}:{minutos % 60:02d}"
