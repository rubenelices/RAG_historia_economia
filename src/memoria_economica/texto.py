"""Utilidades de texto compartidas por la ingesta y la consulta."""

import re
import unicodedata


def clave(texto):
    """Forma canónica para comparar nombres: minúsculas, sin tildes ni signos.

    >>> clave("  EE. UU. ")
    'ee uu'
    >>> clave("España")
    'espana'
    """
    sin_tildes = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", sin_tildes.casefold()).strip()
