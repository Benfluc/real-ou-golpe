"""Alertas recentes: busca notícias sobre golpes no Google Notícias (RSS).

Não precisa de chave de API. O resultado fica em cache por uma hora para não
sobrecarregar o serviço. Se a internet falhar, a aplicação continua
funcionando e mostra apenas o catálogo local.

Defina a variável de ambiente REAL_OU_GOLPE_OFFLINE=1 para desligar a busca.
"""

from __future__ import annotations

import os
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import Any

CONSULTAS = (
    "golpe alerta",
    "novo golpe Pix",
    "Febraban golpe",
    "golpe WhatsApp",
)
URL_RSS = "https://news.google.com/rss/search?q={q}+when:30d&hl=pt-BR&gl=BR&ceid=BR:pt-419"
TEMPO_CACHE = 60 * 60  # 1 hora
_cache: dict[str, Any] = {"quando": 0.0, "itens": []}


def interpretar_rss(xml_bytes: bytes) -> list[dict[str, Any]]:
    """Converte o XML do RSS em uma lista de notícias."""
    itens = []
    raiz = ET.fromstring(xml_bytes)
    for item in raiz.iter("item"):
        titulo = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        fonte_el = item.find("source")
        fonte = fonte_el.text.strip() if fonte_el is not None and fonte_el.text else ""
        # O Google Notícias costuma colocar " - Nome do Veículo" no fim do título
        if fonte and titulo.endswith(" - " + fonte):
            titulo = titulo[: -len(" - " + fonte)]
        data_txt = item.findtext("pubDate") or ""
        try:
            data = parsedate_to_datetime(data_txt)
        except (TypeError, ValueError):
            data = None
        if titulo and link:
            itens.append({"titulo": titulo, "link": link, "fonte": fonte, "data": data})
    return itens


def _baixar(consulta: str, timeout: float = 6.0) -> bytes:
    url = URL_RSS.format(q=urllib.parse.quote_plus(consulta))
    req = urllib.request.Request(url, headers={"User-Agent": "RealOuGolpe/1.0 (+educativo)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - URL fixa
        return resp.read()


_RELEVANTE = re.compile(r"golpe|fraude|golpista|estelionat|phishing|falso|falsa", re.IGNORECASE)


def alertas_recentes(limite: int = 12, forcar: bool = False) -> list[dict[str, Any]]:
    """Retorna as notícias mais recentes sobre golpes (com cache de 1 hora)."""
    if os.environ.get("REAL_OU_GOLPE_OFFLINE") == "1":
        return []
    agora = time.time()
    if not forcar and _cache["itens"] and agora - _cache["quando"] < TEMPO_CACHE:
        return _cache["itens"][:limite]

    vistos, todos = set(), []
    for consulta in CONSULTAS:
        try:
            noticias = interpretar_rss(_baixar(consulta))
        except Exception:  # sem internet, bloqueio, XML inválido...
            continue
        for n in noticias:
            chave = re.sub(r"\W+", "", n["titulo"].lower())[:80]
            if chave in vistos or not _RELEVANTE.search(n["titulo"]):
                continue
            vistos.add(chave)
            todos.append(n)

    todos.sort(key=lambda n: n["data"].timestamp() if n["data"] else 0, reverse=True)
    if todos:
        _cache.update(quando=agora, itens=todos)
    return todos[:limite]
