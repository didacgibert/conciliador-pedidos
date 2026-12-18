from datetime import date
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest

from conciliador.mensajes import (
    TEXTOS, enlace_whatsapp, idiomas, nombre_dia, normalizar_idioma, normalizar_telefono,
    telefonos, texto_llegada, texto_propuesta,
)


@pytest.mark.parametrize("entrada, esperado", [
    ("612 34 56 78", "34612345678"),
    ("+34 612-34-56-78", "34612345678"),
    ("0034612345678", "34612345678"),
    (612345678.0, "34612345678"),        # así llega de Excel
    ("+33 6 12 34 56 78", "33612345678"),  # extranjero
    ("123", None),
    (None, None),
    (float("nan"), None),
])
def test_normalizar_telefono(entrada, esperado):
    assert normalizar_telefono(entrada) == esperado


def test_telefonos_por_cliente():
    clientes = pd.DataFrame({"cliente": ["A ", "B"], "telefono": ["612345678", None]})
    assert telefonos(clientes) == {"A": "34612345678", "B": None}
    assert telefonos(pd.DataFrame({"cliente": ["A"]})) == {}


def _texto(enlace):
    return parse_qs(urlparse(enlace).query)["text"][0]


def test_enlace_con_y_sin_telefono():
    con = enlace_whatsapp("34612345678", "Hola, ¿qué tal? 10:00 & más")
    assert con.startswith("https://wa.me/34612345678?text=")
    assert _texto(con) == "Hola, ¿qué tal? 10:00 & más"
    assert enlace_whatsapp(None, "Hola").startswith("https://wa.me/?text=")


def test_nombre_dia():
    assert nombre_dia(date(2026, 12, 16)) == "miércoles 16/12"
    assert nombre_dia(date(2026, 12, 16), "ca") == "dimecres 16/12"
    assert nombre_dia(date(2026, 12, 16), "en") == "Wednesday 16/12"
    assert nombre_dia(date(2026, 12, 16), "fr") == "mercredi 16/12"


@pytest.mark.parametrize("entrada, esperado", [
    ("ca", "ca"), ("Català", "ca"), (" catalan ", "ca"),
    ("es", "es"), ("Castellano", "es"),
    ("EN", "en"), ("English", "en"), ("anglès", "en"),
    ("fr", "fr"), ("Français", "fr"), ("francés", "fr"),
    (None, "es"), (float("nan"), "es"), ("alemán", "es"),
])
def test_normalizar_idioma(entrada, esperado):
    assert normalizar_idioma(entrada) == esperado


def test_idiomas_por_cliente():
    clientes = pd.DataFrame({"cliente": ["A", "B "], "idioma": ["català", None]})
    assert idiomas(clientes) == {"A": "ca", "B": "es"}
    assert idiomas(pd.DataFrame({"cliente": ["A"]})) == {}


@pytest.mark.parametrize("idioma, propuesta, llegada", [
    ("ca", "La seva comanda P-1 ja està a punt per lliurar. Li aniria bé rebre-la el divendres 18/12?",
     "Arribarem entre les 09:30 i les 10:45"),
    ("en", "your order P-1 is ready for delivery. Would Friday 18/12 suit you?",
     "between 09:30 and 10:45"),
    ("fr", "votre commande P-1 est prête à être livrée. Le vendredi 18/12 vous conviendrait-il ?",
     "Nous arriverons entre 09:30 et 10:45"),
])
def test_textos_en_cada_idioma(idioma, propuesta, llegada):
    assert propuesta in texto_propuesta("Sr. Ferrer", "P-1", date(2026, 12, 18), idioma)
    assert llegada in texto_llegada("Sr. Ferrer", "P-1", date(2026, 12, 18), 10 * 60 + 7, idioma)


def test_todos_los_idiomas_tienen_singular_y_plural_con_los_mismos_datos():
    for idioma, textos in TEXTOS.items():
        assert len(textos["dias"]) == 7
        for tipo in ("propuesta", "llegada"):
            singular, plural = textos[tipo]
            assert singular != plural
            for campo in ("{cliente}", "{pedidos}", "{dia}"):
                assert campo in singular and campo in plural, (idioma, tipo, campo)
        assert "{desde}" in textos["llegada"][0] and "{hasta}" in textos["llegada"][1]


def test_plural_en_cada_idioma():
    dia = date(2026, 12, 18)
    assert "Sus pedidos P-1, P-2 ya están listos" in texto_propuesta("X", "P-1, P-2", dia, "es")
    assert "Les seves comandes P-1, P-2" in texto_propuesta("X", "P-1, P-2", dia, "ca")
    assert "your orders P-1, P-2 are ready" in texto_propuesta("X", "P-1, P-2", dia, "en")
    assert "vos commandes P-1, P-2 sont prêtes" in texto_propuesta("X", "P-1, P-2", dia, "fr")


def test_texto_propuesta_singular_y_plural():
    uno = texto_propuesta("Sr. Ferrer", "P-1", date(2026, 12, 18))
    assert "Su pedido P-1 ya está listo" in uno and "viernes 18/12" in uno
    varios = texto_propuesta("Sr. Ferrer", "P-1, P-2", date(2026, 12, 18))
    assert "Sus pedidos P-1, P-2 ya están listos" in varios


def test_texto_llegada_da_una_franja_redondeada():
    texto = texto_llegada("Sra. Vidal", "P-1", date(2026, 12, 16), inicio=10 * 60 + 7)
    assert "entre las 09:30 y las 10:45" in texto  # 10:07 ± 30 min, a cuartos de hora
    assert "miércoles 16/12" in texto and "su pedido P-1" in texto
