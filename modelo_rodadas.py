"""O modelo como estava depois de cada rodada (data/<ano>/modelo_rodadas.json).

`modelo_saida.json` só guarda a situação mais recente. Quando a pessoa escolhe
uma rodada passada no site, a seção Previsão precisa do que o modelo dizia
naquele momento: os jogos que faltavam, com a contribuição de cada fator, e o
resultado da simulação. O formato é compacto (listas e inteiros) porque são 37
rodadas por temporada; o site desfaz a conversão em `modeloDaRodada`.

{
  "temporada", "modo", "provedor",
  "fatores": [nome, ...],              # ordem das contribuições
  "campos": [nome, ...],               # ordem dos valores da simulação
  "retrospectos": {"idA-idB": [[data, mandante, visitante, gm, gv], ...]},  # só temporadas anteriores
  "rodadas": {"12": {
     "gerado_em", "versao", "versao_nome", "reconstruido", "mu", "rho", "cartoes", "donos_fixos", "externas",
     "partidas": {id: [[c1_mandante, c1_visitante, c2_mandante, ...] (× 10.000), confiança, [elo_v, elo_e, elo_d]]},
     "n", "clubes": {id: [[campos...], [fração das simulações em cada posição × 10.000]]},
     "p_hist", "p_final"}}
}
"""
from __future__ import annotations

from utils import STATUS_ENCERRADO

ARQUIVO = "modelo_rodadas.json"
ESCALA = 10000
CAMPOS = ["titulo", "lib_grupos", "lib_qualquer", "lib_cenario", "sula", "rebaixamento", "top4",
          "pontos_esperados", "posicao_esperada"]


def ler_rodadas(atual: dict | None, temporada: int, modo: str, provedor: str) -> dict:
    """O arquivo já gravado, se for desta temporada, modo e fonte; senão, um vazio."""
    if atual and (atual.get("temporada"), atual.get("modo"), atual.get("provedor")) == (temporada, modo, provedor):
        return atual
    return {"temporada": temporada, "modo": modo, "provedor": provedor, "fatores": [], "campos": CAMPOS,
            "retrospectos": {}, "rodadas": {}}


def guardar_rodada(dados: dict, saida: dict, partidas: list[dict], rodada: int, reconstruido: bool) -> bool:
    """Acrescenta (ou troca) a rodada em `dados`. Devolve False quando não há o que guardar:
    antes da 1ª rodada, sem jogos restantes, ou quando algum jogo de uma rodada seguinte já
    terminou (a foto não seria mais "após a rodada N")."""
    if rodada < 1 or not saida["partidas"]:
        return False
    if any(p["status"] == STATUS_ENCERRADO and (p.get("rodada") or 99) > rodada for p in partidas):
        return False
    fatores = list(saida["fatores"])
    if dados["fatores"] != fatores:
        dados.update(fatores=fatores, rodadas={})  # a ordem das contribuições mudou: as antigas não servem
    inicio = min(p["data_utc"] for p in partidas if p.get("data_utc"))
    for chave, jogos in saida["retrospectos"].items():
        dados["retrospectos"].setdefault(chave, [j for j in jogos if (j[0] or "") < inicio])
    base, sim = saida["simulacao_base"], saida["simulacao_atual"]
    dados["rodadas"][str(rodada)] = {
        "gerado_em": saida["gerado_em"], "versao": saida["versao"], "versao_nome": saida["versao_nome"],
        "reconstruido": reconstruido, "mu": saida["mu"], "rho": saida["rho"],
        "cartoes": base["cartoes"], "donos_fixos": base["donos_fixos"], "externas": base["externas"],
        "partidas": {pid: [[round(ESCALA * x) for f in fatores for x in p["c"].get(f, (0, 0))], p["confianca"], p["base_elo"]]
                     for pid, p in saida["partidas"].items()},
        "n": sim["n"],
        "clubes": {tid: [[round(c[k], 4) for k in CAMPOS], [round(ESCALA * q) for q in c["posicoes"]]]
                   for tid, c in sim["clubes"].items()},
        "p_hist": sim["p_hist"], "p_final": sim["p_final"],
        "n_temporadas_hist": sim["n_temporadas_hist"],
    }
    return True
