"""Reconstrói as previsões rodada a rodada de temporadas já jogadas, sem o banco do FlashScore.

Uso:
  python reconstruir_rodadas.py                       # todas as temporadas com jogos em data/temporadas.json
  python reconstruir_rodadas.py --temporada 2024 2025

Lê só o que já está em data/<ano>/ e completa o que faltar em:
  modelo_rodadas.json           o modelo como estava após cada rodada
  historico_previsoes.json      a previsão de cada jogo antes do apito
  historico_probabilidades.json as chances de cada clube após cada rodada

Cada rodada usa só o que se sabia até ela, e tudo sai marcado como reconstruído.
O que já estava gravado não é refeito: rodar de novo não muda nada. É o mesmo
cálculo de `rodar_api.py --reconstruir`, que precisa do banco.
"""
from __future__ import annotations

import argparse
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from types import SimpleNamespace

import utils
from historico_temporadas import ler_historico
from modelo_rodadas import ARQUIVO as MODELO_RODADAS
from previsoes import fechar_previsoes, frequencias_mando
from rodar_api import Pipeline, calcular_rodada_atual, renomear_historico
from utils import now_utc, read_json, root_path


def reconstruir_ano(ano: int, raiz: str | None = None) -> str:
    utils.setup_logging()
    if raiz:
        utils.set_data_root(raiz)
    meta = read_json(root_path(f"{ano}/meta.json"))
    if not meta:
        return f"{ano}: sem data/{ano}/meta.json, nada a fazer"
    # no lugar do banco: só a identificação da fonte que gerou os arquivos
    provedor = SimpleNamespace(nome=meta["provedor"], capacidades=meta["capacidades"], agora=now_utc())
    args = SimpleNamespace(demo=meta["modo"] == "demo", provedor=meta["provedor"], forcar=False, demo_rodada=None,
                           simulacoes=None)
    pipe = Pipeline(args, ano, provedor=provedor)
    partidas = pipe.ler("partidas.json", [])
    pipe.rodada_atual = calcular_rodada_atual(partidas)
    if not pipe.rodada_atual:
        return f"{ano}: ainda sem rodadas jogadas"
    historico = {k: v for k, v in ler_historico(provedor.nome).items() if int(k) < ano}
    historico = renomear_historico(historico, pipe.overrides)
    pipe.historico_temporadas = pipe.ler("historico_temporadas.json", {}) or {}
    pipe.base_mandante = frequencias_mando(historico)
    registro = pipe.reconstruir(partidas, historico, pipe.ler("times.json"), pipe.ler("competicoes_externas.json", {}),
                                pipe.ler("historico_previsoes.json"), completar=True)
    fechar_previsoes(registro, partidas)  # compara com o resultado dos jogos
    pipe.gravar("historico_previsoes.json", registro, compacto=True)
    n = len(pipe.ler_modelo_rodadas()["rodadas"])
    mb = utils.data_path(MODELO_RODADAS).stat().st_size / 1e6 if n else 0
    return f"{ano}: {n} rodadas com modelo ({mb:.1f} MB), {len(registro['registros'])} previsões registradas"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--temporada", type=int, nargs="+", help="anos (padrão: todos os que já têm jogos)")
    ap.add_argument("--saida", default=None, help="pasta raiz dos dados (padrão: data/)")
    args = ap.parse_args(argv)
    if args.saida:
        utils.set_data_root(args.saida)
    indice = read_json(root_path("temporadas.json"), {}) or {}
    anos = args.temporada or [a["ano"] for a in indice.get("anos", []) if a["rodada_atual"]]
    if not anos:
        print("Nenhuma temporada com jogos em data/temporadas.json.")
        return 1
    # cada temporada só grava na própria pasta: dá para rodar uma por processo
    with ProcessPoolExecutor(max_workers=min(len(anos), max(1, (os.cpu_count() or 2) // 2))) as pool:
        for linha in pool.map(reconstruir_ano, anos, [args.saida] * len(anos)):
            print(linha, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
