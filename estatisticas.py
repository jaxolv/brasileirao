"""Rankings do painel "Estatísticas": artilheiros, assistências, cartões e
posse média. Usa os rankings do provedor quando existem; senão calcula a
partir dos eventos das partidas (mesmo resultado, sem gastar requisição)."""
from __future__ import annotations

from classificacao import cartoes_partida
from utils import STATUS_ENCERRADO


def _ranking_eventos(partidas: list[dict], tipo: str, campo_jogador: str, campo_id: str) -> list[dict]:
    cont: dict = {}
    for p in partidas:
        if p["status"] != STATUS_ENCERRADO:
            continue
        for ev in p.get("eventos") or []:
            if ev.get("tipo") != tipo or ev.get("detalhe") == "contra" and tipo == "gol" and campo_jogador == "jogador":
                continue
            nome = ev.get(campo_jogador)
            if not nome:
                continue
            chave = (ev.get("time_id"), ev.get(campo_id) or nome)
            item = cont.setdefault(chave, {"jogador_id": ev.get(campo_id), "nome": nome, "time_id": ev.get("time_id"), "total": 0})
            item["total"] += 1
    return sorted(cont.values(), key=lambda i: (-i["total"], i["nome"]))


def montar_estatisticas(partidas: list[dict], provedor, times: list[dict]) -> dict:
    fonte = "provedor"
    artilheiros = provedor.artilheiros()
    assistencias = provedor.assistencias()
    cartoes = provedor.cartoes()
    if artilheiros is None:
        fonte = "calculado a partir dos eventos"
        artilheiros = [{"jogador_id": i["jogador_id"], "nome": i["nome"], "time_id": i["time_id"], "gols": i["total"]}
                       for i in _ranking_eventos(partidas, "gol", "jogador", "jogador_id")]
    if assistencias is None:
        assistencias = [{"jogador_id": i["jogador_id"], "nome": i["nome"], "time_id": i["time_id"], "assistencias": i["total"]}
                        for i in _ranking_eventos(partidas, "gol", "assistencia", "assistencia_id")]
    if cartoes is None:
        am = _ranking_eventos(partidas, "amarelo", "jogador", "jogador_id")
        vm = _ranking_eventos(partidas, "vermelho", "jogador", "jogador_id")
        cartoes = {"amarelos": [{**i, "amarelos": i.pop("total")} for i in am],
                   "vermelhos": [{**i, "vermelhos": i.pop("total")} for i in vm]}
    por_time: dict = {t["id"]: {"time_id": t["id"], "amarelos": 0, "vermelhos": 0, "posse": [], "jogos": 0} for t in times}
    for p in partidas:
        if p["status"] != STATUS_ENCERRADO:
            continue
        am_m, vm_m, am_v, vm_v = cartoes_partida(p)
        est = p.get("estatisticas") or {}
        for tid, am, vm, lado in ((p["mandante_id"], am_m, vm_m, "mandante"), (p["visitante_id"], am_v, vm_v, "visitante")):
            reg = por_time.setdefault(tid, {"time_id": tid, "amarelos": 0, "vermelhos": 0, "posse": [], "jogos": 0})
            reg["amarelos"] += am
            reg["vermelhos"] += vm
            reg["jogos"] += 1
            posse = (est.get(lado) or {}).get("posse")
            if posse is not None:
                reg["posse"].append(posse)
    clubes = []
    for reg in por_time.values():
        posse = reg.pop("posse")
        reg["posse_media"] = round(sum(posse) / len(posse), 1) if posse else None
        clubes.append(reg)
    return {
        "artilheiros": artilheiros[:30], "assistencias": assistencias[:30],
        "cartoes": {"jogadores": {"amarelos": cartoes["amarelos"][:30], "vermelhos": cartoes["vermelhos"][:30]},
                    "times": sorted(clubes, key=lambda c: (-c["amarelos"], -c["vermelhos"]))},
        "fonte": fonte,
    }
