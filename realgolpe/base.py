"""Carrega a base de conhecimento (golpes, dicas e quiz) a partir dos arquivos JSON."""

from __future__ import annotations

import json
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any

PASTA_DADOS = Path(__file__).resolve().parent / "dados"


def _ler_json(nome: str) -> Any:
    with open(PASTA_DADOS / nome, encoding="utf-8") as arquivo:
        return json.load(arquivo)


@lru_cache(maxsize=1)
def carregar_catalogo() -> dict[str, Any]:
    return _ler_json("golpes.json")


@lru_cache(maxsize=1)
def carregar_dicas() -> dict[str, Any]:
    return _ler_json("dicas.json")


@lru_cache(maxsize=1)
def carregar_quiz() -> list[dict[str, Any]]:
    return _ler_json("quiz.json")


def categorias() -> list[dict[str, str]]:
    return carregar_catalogo()["categorias"]


def categorias_por_id() -> dict[str, dict[str, str]]:
    return {c["id"]: c for c in categorias()}


def golpes() -> list[dict[str, Any]]:
    return carregar_catalogo()["golpes"]


def golpe_por_id(golpe_id: str) -> dict[str, Any] | None:
    return next((g for g in golpes() if g["id"] == golpe_id), None)


def _sem_acento(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in decomposto if not unicodedata.combining(c))


def buscar_golpes(termo: str = "", categoria: str = "") -> list[dict[str, Any]]:
    """Filtra o catálogo por texto livre (sem diferenciar acentos) e/ou categoria."""
    termo_norm = _sem_acento(termo.strip())
    resultado = []
    for golpe in golpes():
        if categoria and golpe["categoria"] != categoria:
            continue
        if termo_norm:
            conteudo = " ".join(
                [golpe["titulo"], golpe["resumo"], golpe["regra_de_ouro"], golpe["exemplo"]]
                + golpe["sinais"]
                + golpe["como_funciona"]
            )
            if not all(p in _sem_acento(conteudo) for p in termo_norm.split()):
                continue
        resultado.append(golpe)
    return resultado
