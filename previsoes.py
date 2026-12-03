"""Registro imutável das previsões (data/historico_previsoes.json) e
snapshots de probabilidades (data/historico_probabilidades.json).

Regras de prestação de contas:
- para cada partida ainda não iniciada guardamos a PRIMEIRA previsão e a
  ÚLTIMA antes do apito, por versão do modelo (hash do modelo.json);
- depois do apito inicial nada é reescrito; ao encerrar, só preenchemos o
  resultado e as métricas (acerto, placar exato, erro em gols, Brier, log loss);
- previsões reconstruídas depois do fato levam `reconstruido: true` e ficam
  fora das métricas de acerto.
"""
from __future__ import annotations

import math

from utils import STATUS_ENCERRADO, parse_iso, to_utc_iso

CAMPOS_SNAPSHOT = ["titulo", "lib_grupos", "lib_qualquer", "lib_cenario", "sula", "rebaixamento", "top4",
                   "pontos_esperados", "posicao_esperada", "hist_titulo", "hist_top4", "hist_rebaixamento",
                   "final_titulo", "final_top4", "final_rebaixamento", "pontos", "posicao"]


def frequencias_mando(historico: dict) -> list[float]:
    """Frequência de vitória do mandante, empate e visitante (base 'sempre mandante')."""
    cont = [0, 0, 0]
    for dados in historico.values():
        for _, _, _, _, gm, gv in dados["partidas"]:
            if gm is None:
                continue
            cont[0 if gm > gv else 1 if gm == gv else 2] += 1
    total = sum(cont)
    return [round(c / total, 4) for c in cont] if total else [0.46, 0.28, 0.26]


def metricas(probs: list[float], gm: int, gv: int, provavel=None, lambdas=None) -> dict:
    real = 0 if gm > gv else 1 if gm == gv else 2
    o = [1 if i == real else 0 for i in range(3)]
    brier = sum((p - y) ** 2 for p, y in zip(probs, o))
    m = {"real": real, "acerto_resultado": max(range(3), key=lambda i: probs[i]) == real,
         "brier": round(brier, 4), "log_loss": round(-math.log(max(probs[real], 1e-6)), 4)}
    if provavel is not None:
        m["acerto_placar"] = list(provavel) == [gm, gv]
    if lambdas is not None:
        m["erro_gols"] = round(abs(lambdas[0] - gm) + abs(lambdas[1] - gv), 3)
    return m


def nao_iniciada(p: dict, agora) -> bool:
    data = parse_iso(p.get("data_utc"))
    return p["status"] in ("agendado", "adiado") and data is not None and data > agora


def atualizar_previsoes(registro: dict, partidas: list[dict], modelo, agora, base_mandante: list[float],
                        reconstruido: bool = False, gerado_em=None, rodada_limite: int | None = None) -> dict:
    """`rodada_limite`: só registra previsões até essa rodada (as seguintes ainda
    mudam muito e deixariam o arquivo pesado). Jogos da tabela provisória da
    pré-temporada nunca são registrados (não existem de verdade)."""
    registro = registro or {"registros": [], "versoes": {}}
    gerado_em = to_utc_iso(gerado_em or agora)
    regs = registro["registros"]
    indice = {}
    for i, r in enumerate(regs):
        indice[(r["partida_id"], r["versao"], r["tipo"])] = i
    pesos = modelo.pesos_padrao
    registro["versoes"].setdefault(modelo.versao, {"nome": modelo.cfg.get("versao_nome"), "pesos": pesos,
                                                   "criada_em": gerado_em})
    for p in partidas:
        if not nao_iniciada(p, agora) or p.get("provisoria"):
            continue
        if rodada_limite is not None and (p.get("rodada") or 99) > rodada_limite:
            continue
        prev = modelo.prever(p)
        novo = {
            "partida_id": p["id"], "rodada": p["rodada"], "mandante_id": p["mandante_id"], "visitante_id": p["visitante_id"],
            "data_partida": p["data_utc"], "gerado_em": gerado_em, "versao": modelo.versao,
            "versao_nome": modelo.cfg.get("versao_nome"), "mu": round(modelo.mu, 5), "rho": round(modelo.rho, 4),
            "lambda": prev["lambda"], "probs": prev["probs"],
            "provavel": prev["provavel"], "top5": prev["top5"], "contrib": prev["contrib"], "confianca": prev["confianca"],
            "base_elo": prev["base_elo"], "base_mandante": base_mandante, "reconstruido": reconstruido, "resultado": None,
        }
        if (p["id"], modelo.versao, "primeira") not in indice:
            indice[(p["id"], modelo.versao, "primeira")] = len(regs)
            regs.append({**novo, "tipo": "primeira"})
        chave = (p["id"], modelo.versao, "ultima")
        if chave in indice:
            regs[indice[chave]] = {**novo, "tipo": "ultima"}
        else:
            indice[chave] = len(regs)
            regs.append({**novo, "tipo": "ultima"})
    fechar_previsoes(registro, partidas)
    return registro


def fechar_previsoes(registro: dict, partidas: list[dict]) -> None:
    encerradas = {p["id"]: p for p in partidas if p["status"] == STATUS_ENCERRADO and p["gols_mandante"] is not None}
    for r in registro["registros"]:
        p = encerradas.get(r["partida_id"])
        if p is None or r.get("resultado") is not None:
            continue
        gm, gv = p["gols_mandante"], p["gols_visitante"]
        r["resultado"] = {
            "gols": [gm, gv], **metricas(r["probs"], gm, gv, r["provavel"], r["lambda"]),
            "elo": metricas(r["base_elo"], gm, gv), "mandante": metricas(r["base_mandante"], gm, gv),
        }


def chave_dados(partidas: list[dict], versao: str) -> str:
    """Muda quando um resultado/status muda ou o modelo muda (evita snapshots repetidos)."""
    from utils import stable_hash
    return stable_hash([versao] + sorted([p["id"], p["status"], p["gols_mandante"], p["gols_visitante"], p["data_utc"]]
                                         for p in partidas))


def novo_snapshot(rodada: int, gerado_em, versao: str, sim: dict, p_hist: dict, combinados: dict, tabela: list[dict],
                  chave: str, reconstruido: bool, modo: str) -> dict:
    por_time = {l["time_id"]: l for l in tabela}
    clubes = {}
    for tid, c in sim["clubes"].items():
        h = p_hist.get(tid, {})
        f = combinados.get(tid, {})
        l = por_time.get(int(tid), {})
        valores = [c["titulo"], c["lib_grupos"], c["lib_qualquer"], c["lib_cenario"], c["sula"], c["rebaixamento"],
                   c["top4"], c["pontos_esperados"], c["posicao_esperada"],
                   (h.get("titulo") or [None])[0], (h.get("top4") or [None])[0], (h.get("rebaixamento") or [None])[0],
                   f.get("titulo"), f.get("top4"), f.get("rebaixamento"), l.get("P"), l.get("pos")]
        clubes[tid] = [round(v, 4) if isinstance(v, float) else v for v in valores]
    return {"rodada": rodada, "gerado_em": to_utc_iso(gerado_em), "versao": versao, "n": sim["n"],
            "reconstruido": reconstruido, "modo": modo, "chave": chave, "clubes": clubes}


def acrescentar_snapshot(historico: dict, snap: dict) -> bool:
    """Acrescenta se os dados mudaram desde o último snapshot (idempotente)."""
    historico.setdefault("campos", CAMPOS_SNAPSHOT)
    snaps = historico.setdefault("snapshots", [])
    if any(s.get("chave") == snap["chave"] and s.get("reconstruido") == snap["reconstruido"] for s in snaps):
        return False
    snaps.append(snap)
    snaps.sort(key=lambda s: (s["rodada"], s["gerado_em"]))
    return True
