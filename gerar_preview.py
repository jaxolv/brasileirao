"""Gera preview.html: o painel em um único arquivo, com os dados embutidos.

Útil para mandar o painel para alguém por e-mail/WhatsApp ou abrir com dois
cliques, sem servidor. O site publicado no GitHub Pages continua lendo os
JSON de data/ (este arquivo não é necessário para ele).

Uso: python gerar_preview.py  →  cria preview.html na pasta do projeto
"""
from __future__ import annotations

import json
import sys

from utils import ROOT

ARQUIVOS = [
    "data/meta.json", "data/times.json", "data/escudos.json", "data/partidas.json", "config/vagas.json",
    "data/competicoes_externas.json", "data/artilheiros.json", "data/assistencias.json", "data/cartoes.json",
    "data/desfalques.json", "data/forma_externa.json", "data/historico_anos.json", "data/modelo_saida.json",
    "data/historico_probabilidades.json", "data/historico_previsoes.json", "data/historico_temporadas.json",
    "data/qualidade_modelo.json",
]


def main() -> int:
    dados = {}
    for rel in ARQUIVOS:
        caminho = ROOT / rel
        if caminho.exists():
            dados[rel] = json.loads(caminho.read_text(encoding="utf-8"))
    if "data/meta.json" not in dados:
        print("Rode antes: python rodar_api.py --demo (ou com dados reais).")
        return 1
    # "</" dentro de um <script> fecharia a tag antes da hora
    bloco = json.dumps(dados, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    marcador = '<script id="core-lib">'
    html = html.replace(marcador, "<script>window.__DADOS_EMBUTIDOS__=" + bloco + ";</script>\n" + marcador, 1)
    destino = ROOT / "preview.html"
    destino.write_text(html, encoding="utf-8")
    print(f"preview.html criado ({destino.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
