"""Reconstrói as temporadas anteriores rodada a rodada (régua histórica).

Entrada: `data/historico_partidas.json` (uma chamada `fixtures` por temporada,
guardada em formato compacto [rodada, data_utc, mandante, visitante, gm, gv]).
Saídas:
- `data/historico_temporadas.json`: pontos, posição, saldo, jogos e
  aproveitamento de cada clube após cada rodada, o desfecho e a régua
  (mínimo, mediana e máximo de pontos de campeões, G4, 16º e rebaixados);
- `data/historico_anos.json`: tabela final das últimas temporadas.

Só entram temporadas com 20 clubes e 38 rodadas (2006 em diante).
"""
from __future__ import annotations

import statistics

from classificacao import classificar
from utils import TOTAL_RODADAS, local_day


def compactas_para_partidas(linhas: list) -> list[dict]:
    out = []
    for i, (rodada, data_utc, m, v, gm, gv) in enumerate(linhas):
        out.append({
            "id": i, "rodada": rodada, "status": "encerrado", "data_utc": data_utc, "dia": local_day(data_utc),
            "mandante_id": m, "visitante_id": v, "gols_mandante": gm, "gols_visitante": gv,
            "estatisticas": None, "eventos": [],
        })
    return out


def _temporada_valida(dados: dict) -> bool:
    linhas = [l for l in dados.get("partidas", []) if l[0] and l[4] is not None]
    return len(dados.get("times", {})) == 20 and len(linhas) >= 370


def _desfecho(final: list[dict]) -> dict:
    return {
        "campeao": final[0]["time_id"],
        "g4": [l["time_id"] for l in final[:4]],
        "decimo_sexto": final[15]["time_id"],
        "rebaixados": [l["time_id"] for l in final[16:20]],
    }


def reconstruir_temporada(dados: dict) -> dict:
    times = [{"id": int(k), "nome": v} for k, v in dados["times"].items()]
    partidas = compactas_para_partidas([l for l in dados["partidas"] if l[0] and l[4] is not None])
    clubes = {str(t["id"]): {"nome": t["nome"], "pontos": [], "posicao": [], "saldo": [], "jogos": [], "aproveitamento": []}
              for t in times}
    final = None
    for r in range(1, TOTAL_RODADAS + 1):
        tabela = classificar(partidas, {"rodada_max": r}, times)
        for l in tabela:
            c = clubes[str(l["time_id"])]
            c["pontos"].append(l["P"])
            c["posicao"].append(l["pos"])
            c["saldo"].append(l["SG"])
            c["jogos"].append(l["J"])
            c["aproveitamento"].append(l["aproveitamento"])
        final = tabela
    return {"clubes": clubes, "desfecho": _desfecho(final)}


def _faixa(valores: list[int]) -> list | None:
    if not valores:
        return None
    return [min(valores), statistics.median(valores), max(valores)]


def regua(temporadas: dict) -> dict:
    """Por rodada: [mín, mediana, máx] de pontos de cada grupo de referência."""
    grupos = {"campeao": [], "g4": [], "decimo_sexto": [], "rebaixados": []}
    por_rodada = {g: [[] for _ in range(TOTAL_RODADAS)] for g in grupos}
    for t in temporadas.values():
        d = t["desfecho"]
        alvos = {"campeao": [d["campeao"]], "g4": d["g4"], "decimo_sexto": [d["decimo_sexto"]], "rebaixados": d["rebaixados"]}
        for grupo, ids in alvos.items():
            for tid in ids:
                pontos = t["clubes"][str(tid)]["pontos"]
                for r, p in enumerate(pontos):
                    por_rodada[grupo][r].append(p)
    return {g: [_faixa(v) for v in lista] for g, lista in por_rodada.items()}


def construir(historico_partidas: dict, temporada_atipica: int | None = 2020) -> tuple[dict, list[str]]:
    avisos, temporadas = [], {}
    for ano in sorted(historico_partidas, key=int):
        dados = historico_partidas[ano]
        if int(ano) < 2006:
            continue
        if not _temporada_valida(dados):
            avisos.append(f"Temporada {ano} incompleta na fonte de dados; ficou fora da régua histórica.")
            continue
        temporadas[ano] = reconstruir_temporada(dados)
        temporadas[ano]["atipica"] = int(ano) == temporada_atipica
        if temporadas[ano]["atipica"]:
            temporadas[ano]["nota"] = "Calendário atípico (pandemia): jogada de agosto de 2020 a fevereiro de 2021."
    return {"temporadas": temporadas, "regua": regua(temporadas), "n_temporadas": len(temporadas)}, avisos


def historico_anos(historico_partidas: dict, anos: list[int]) -> dict:
    out = {}
    for ano in anos:
        dados = historico_partidas.get(str(ano))
        if not dados:
            continue
        times = [{"id": int(k), "nome": v} for k, v in dados["times"].items()]
        tabela = classificar(compactas_para_partidas(dados["partidas"]), None, times)
        out[str(ano)] = [{k: l[k] for k in ("time_id", "nome", "pos", "P", "J", "V", "E", "D", "GP", "GC", "SG", "aproveitamento")}
                         for l in tabela]
    return out
