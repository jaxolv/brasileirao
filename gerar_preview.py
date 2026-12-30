"""Gera preview.html: o painel em um único arquivo, com os dados embutidos.

Útil para mandar o painel para alguém por e-mail/WhatsApp ou abrir com dois
cliques, sem servidor. O site publicado no GitHub Pages continua lendo os
JSON de data/ (este arquivo não é necessário para ele).

Embute todas as temporadas listadas em data/temporadas.json (o seletor de
ano funciona também no preview). Para um arquivo menor, escolha os anos:

Uso: python gerar_preview.py               →  todas as temporadas
     python gerar_preview.py --anos 2027    →  só 2027
"""
from __future__ import annotations

import argparse
import json
import sys

from utils import ROOT

GLOBAIS = ["data/temporadas.json", "data/escudos.json", "config/vagas.json"]
POR_ANO = [
    "meta.json", "times.json", "partidas.json", "competicoes_externas.json", "artilheiros.json", "assistencias.json",
    "cartoes.json", "desfalques.json", "forma_externa.json", "historico_anos.json", "modelo_saida.json",
    "historico_probabilidades.json", "historico_previsoes.json", "historico_temporadas.json", "qualidade_modelo.json", "modelo_rodadas.json",
]


def ler(rel: str):
    caminho = ROOT / rel
    return json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--anos", type=int, nargs="+", help="temporadas a embutir (padrão: todas)")
    args = ap.parse_args(argv)
    indice = ler("data/temporadas.json")
    if not indice or not indice.get("anos"):
        print("Rode antes: python rodar_api.py --demo (ou com dados reais).")
        return 1
    anos = [a["ano"] for a in indice["anos"] if not args.anos or a["ano"] in args.anos]
    if not anos:
        print("Nenhum dos anos pedidos está em data/temporadas.json.")
        return 1
    indice = {**indice, "anos": [a for a in indice["anos"] if a["ano"] in anos]}
    if indice.get("padrao") not in anos:
        indice["padrao"] = max(anos)
    dados = {"data/temporadas.json": indice}
    for rel in GLOBAIS[1:]:
        v = ler(rel)
        if v is not None:
            dados[rel] = v
    for ano in anos:
        for nome in POR_ANO:
            v = ler(f"data/{ano}/{nome}")
            if v is not None:
                dados[f"data/{ano}/{nome}"] = v
    # "</" dentro de um <script> fecharia a tag antes da hora
    bloco = json.dumps(dados, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    marcador = '<script id="core-lib">'
    html = html.replace(marcador, "<script>window.__DADOS_EMBUTIDOS__=" + bloco + ";</script>\n" + marcador, 1)
    destino = ROOT / "preview.html"
    destino.write_text(html, encoding="utf-8")
    print(f"preview.html criado com {', '.join(map(str, anos))} ({destino.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
