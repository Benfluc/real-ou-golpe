"""Verificador pelo terminal.

Uso:
    python -m realgolpe.cli "Oi mãe, troquei de número, faz um Pix pra mim?"
    echo "texto da mensagem" | python -m realgolpe.cli
    python -m realgolpe.cli --json "texto"
"""

from __future__ import annotations

import argparse
import json
import sys

from .analisador import analisar

CORES = {"golpe": "\033[91m", "suspeito": "\033[93m", "atencao": "\033[96m", "sem_sinais": "\033[92m"}
FIM = "\033[0m"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Real ou Golpe? — analisa uma mensagem suspeita.")
    parser.add_argument("texto", nargs="*", help="mensagem a analisar (ou envie pela entrada padrão)")
    parser.add_argument("--json", action="store_true", help="saída em JSON")
    args = parser.parse_args(argv)

    texto = " ".join(args.texto) if args.texto else sys.stdin.read()
    if not texto.strip():
        parser.error("informe a mensagem a analisar")

    r = analisar(texto)
    if args.json:
        print(json.dumps(r.para_dict(), ensure_ascii=False, indent=2))
        return 0

    cor = CORES[r.veredito] if sys.stdout.isatty() else ""
    fim = FIM if cor else ""
    print(f"\n{cor}{r.info['emoji']}  {r.info['rotulo']}  (risco {r.pontuacao}/100){fim}")
    print(r.info["descricao"])
    if r.achados:
        print("\nSinais encontrados:")
        for a in r.achados:
            marca = "‼" if a.sinal.critico else "•"
            print(f"  {marca} {a.sinal.titulo} — {a.sinal.explicacao}")
    if r.combos:
        print("\nCombinações perigosas:")
        for c in r.combos:
            print(f"  • {c.titulo}")
    if r.golpes_relacionados:
        print("\nParece com:")
        for g in r.golpes_relacionados:
            print(f"  • {g['titulo']} — {g['regra_de_ouro']}")
    print("\nO que fazer:")
    for rec in r.recomendacoes:
        print(f"  → {rec}")
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
