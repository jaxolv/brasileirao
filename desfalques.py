"""Desfalques por clube: lesionados (API), suspensos (calculados pelos
cartões), vendidos (transferências) e ajustes manuais (overrides.json).

Regra de suspensão usada (confirmar no regulamento de 2027):
- a cada 3 amarelos acumulados, o jogador cumpre 1 jogo;
- cartão vermelho (direto ou por 2º amarelo) = pelo menos 1 jogo
  (o STJD pode aumentar a pena; isso não aparece na API — use overrides);
- amarelos do jogo em que o jogador foi expulso não entram na contagem.
O jogador está suspenso para o próximo jogo do clube se o cartão que gerou a
suspensão foi no último jogo disputado pelo clube.
"""
from __future__ import annotations

from utils import STATUS_ENCERRADO


def calcular_suspensoes(partidas: list[dict]) -> dict:
    encerradas = sorted((p for p in partidas if p["status"] == STATUS_ENCERRADO), key=lambda p: p["data_utc"] or "")
    ultimo_jogo = {}
    for p in encerradas:
        ultimo_jogo[p["mandante_id"]] = p["id"]
        ultimo_jogo[p["visitante_id"]] = p["id"]
    acumulado: dict = {}
    gatilhos: dict = {}  # (time, jogador) -> (partida, motivo)
    for p in encerradas:
        por_jogador: dict = {}
        for ev in p.get("eventos") or []:
            if ev.get("tipo") not in ("amarelo", "vermelho") or not (ev.get("jogador_id") or ev.get("jogador")):
                continue
            chave = (ev["time_id"], ev.get("jogador_id") or ev.get("jogador"))
            info = por_jogador.setdefault(chave, {"nome": ev.get("jogador"), "amarelos": 0, "vermelho": False})
            if ev["tipo"] == "amarelo":
                info["amarelos"] += 1
            else:
                info["vermelho"] = True
        for chave, info in por_jogador.items():
            if info["vermelho"]:
                gatilhos[chave] = (p["id"], "cartão vermelho", info["nome"])
                continue
            total = acumulado.get(chave, 0) + info["amarelos"]
            if total >= 3:
                gatilhos[chave] = (p["id"], "3º cartão amarelo", info["nome"])
                total -= 3
            acumulado[chave] = total
    suspensos: dict = {}
    for (time_id, jogador), (pid, motivo, nome) in gatilhos.items():
        if ultimo_jogo.get(time_id) == pid:
            suspensos.setdefault(str(time_id), []).append({
                "jogador_id": jogador if isinstance(jogador, int) else None, "nome": nome,
                "motivo": motivo, "partida_origem": pid,
            })
    pendurados: dict = {}
    for (time_id, jogador), total in acumulado.items():
        if total == 2:
            pendurados.setdefault(str(time_id), []).append(jogador)
    return {"suspensos": suspensos, "pendurados": pendurados}


def montar_desfalques(times: list[dict], partidas: list[dict], lesionados, vendidos, overrides: dict) -> dict:
    susp = calcular_suspensoes(partidas)
    saida = {}
    for t in times:
        chave = str(t["id"])
        saida[chave] = {
            "lesionados": [l for l in (lesionados or []) if l.get("time_id") == t["id"]],
            "suspensos": susp["suspensos"].get(chave, []),
            "vendidos": [v for v in (vendidos or []) if v.get("time_id") == t["id"]],
            "manuais": [d for d in overrides.get("desfalques", []) if isinstance(d, dict)
                        and not d.get("_exemplo") and d.get("time_id") == t["id"]],
            "pendurados": len(susp["pendurados"].get(chave, [])),
        }
    return saida
