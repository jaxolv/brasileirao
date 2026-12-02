"""Classificação do Brasileirão com os critérios oficiais de desempate.

Esta é a versão de referência em Python. O site tem uma cópia equivalente em
JavaScript (bloco `core-lib` do index.html); o teste
`tests/test_paridade_js.py` roda as duas com os mesmos dados e exige o mesmo
resultado, então qualquer mudança aqui precisa ser espelhada lá.

Critérios, nesta ordem:
 1 pontos, 2 vitórias, 3 saldo, 4 gols marcados,
 5 confronto direto (só quando exatamente 2 clubes empatam nos critérios 1–4),
 6 menos vermelhos, 7 menos amarelos, 8 sorteio (ordem alfabética provisória).
"""
from __future__ import annotations

from typing import Iterable

from utils import STATUS_ENCERRADO

CRITERIOS = [
    "pontos", "vitorias", "saldo", "gols_pro",
    "confronto_direto", "vermelhos", "amarelos", "sorteio",
]
CRITERIO_ROTULO = {
    "pontos": "pontos",
    "vitorias": "número de vitórias",
    "saldo": "saldo de gols",
    "gols_pro": "gols marcados",
    "confronto_direto": "confronto direto",
    "vermelhos": "menos cartões vermelhos",
    "amarelos": "menos cartões amarelos",
    "sorteio": "empate total — sorteio CBF",
}
IDX_CONFRONTO = CRITERIOS.index("confronto_direto")


def cartoes_partida(p: dict) -> tuple[int, int, int, int]:
    """(amarelos_mandante, vermelhos_mandante, amarelos_visitante, vermelhos_visitante).

    Prefere as estatísticas oficiais da partida; se não houver, conta pelos
    eventos. Assim o desempate funciona mesmo em provedores sem estatísticas.
    """
    est = p.get("estatisticas") or {}
    m, v = est.get("mandante") or {}, est.get("visitante") or {}
    if m.get("amarelos") is not None and v.get("amarelos") is not None:
        return (
            int(m.get("amarelos") or 0), int(m.get("vermelhos") or 0),
            int(v.get("amarelos") or 0), int(v.get("vermelhos") or 0),
        )
    am_m = vm_m = am_v = vm_v = 0
    for ev in p.get("eventos") or []:
        tipo = ev.get("tipo")
        if tipo not in ("amarelo", "vermelho"):
            continue
        is_home = ev.get("time_id") == p["mandante_id"]
        if tipo == "amarelo":
            if is_home:
                am_m += 1
            else:
                am_v += 1
        else:
            if is_home:
                vm_m += 1
            else:
                vm_v += 1
    return am_m, vm_m, am_v, vm_v


def partida_no_filtro(p: dict, filtro: dict | None) -> bool:
    """Só partidas encerradas entram na tabela; o filtro recorta rodada/data."""
    if p.get("status") != STATUS_ENCERRADO:
        return False
    if p.get("gols_mandante") is None or p.get("gols_visitante") is None:
        return False
    if not filtro:
        return True
    r = p.get("rodada") or 0
    if filtro.get("rodada_min") is not None and r < filtro["rodada_min"]:
        return False
    if filtro.get("rodada_max") is not None and r > filtro["rodada_max"]:
        return False
    if filtro.get("ate_dia") is not None and (p.get("dia") or "") > filtro["ate_dia"]:
        return False
    return True


def _novo_registro(time_id, nome: str) -> dict:
    return {
        "time_id": time_id, "nome": nome, "P": 0, "J": 0, "V": 0, "E": 0, "D": 0,
        "GP": 0, "GC": 0, "SG": 0, "CA": 0, "CV": 0, "_jogos": [],
    }


def _aplicar(reg: dict, gp: int, gc: int, am: int, vm: int, adversario, data_ord: str) -> None:
    reg["J"] += 1
    reg["GP"] += gp
    reg["GC"] += gc
    reg["CA"] += am
    reg["CV"] += vm
    if gp > gc:
        reg["V"] += 1
        reg["P"] += 3
        res, pts = "V", 3
    elif gp == gc:
        reg["E"] += 1
        reg["P"] += 1
        res, pts = "E", 1
    else:
        reg["D"] += 1
        res, pts = "D", 0
    reg["_jogos"].append((data_ord, adversario, pts, res))


def acumular(partidas: Iterable[dict], filtro: dict | None = None,
             times: list[dict] | None = None) -> dict:
    """Soma estatísticas por clube. Com filtro `mando`, cada clube só conta
    os jogos naquele mando (recortes 'Mandante' e 'Visitante')."""
    mando = (filtro or {}).get("mando")
    regs: dict = {}
    for t in times or []:
        regs[t["id"]] = _novo_registro(t["id"], t.get("nome") or str(t["id"]))
    for p in partidas:
        if not partida_no_filtro(p, filtro):
            continue
        hm, aw = p["mandante_id"], p["visitante_id"]
        for tid in (hm, aw):
            if tid not in regs:
                regs[tid] = _novo_registro(tid, str(tid))
        gm, gv = int(p["gols_mandante"]), int(p["gols_visitante"])
        am_m, vm_m, am_v, vm_v = cartoes_partida(p)
        ordem = (p.get("data_utc") or "") + f"#{p.get('id')}"
        if mando != "visitante":
            _aplicar(regs[hm], gm, gv, am_m, vm_m, aw, ordem)
        if mando != "mandante":
            _aplicar(regs[aw], gv, gm, am_v, vm_v, hm, ordem)
    for reg in regs.values():
        reg["SG"] = reg["GP"] - reg["GC"]
    return regs


def _pontos_contra(reg: dict, adversario) -> int:
    return sum(pts for _, adv, pts, _ in reg["_jogos"] if adv == adversario)


def _chave_base(reg: dict) -> tuple:
    return (reg["P"], reg["V"], reg["SG"], reg["GP"])


def _h2h_padrao(regs: dict):
    return lambda a, b: _pontos_contra(regs[a], b)


def _resolver_grupo(grupo: list[dict], h2h) -> list[dict]:
    """Ordena clubes empatados nos critérios 1–4."""
    if len(grupo) == 1:
        return grupo
    por_nome = lambda r: r["nome"].casefold()
    if len(grupo) == 2:
        a, b = grupo
        pa, pb = h2h(a["time_id"], b["time_id"]), h2h(b["time_id"], a["time_id"])
        if pa != pb:
            return [a, b] if pa > pb else [b, a]
    # 3+ clubes: confronto direto é pulado; vai direto aos cartões
    ordenado = sorted(grupo, key=lambda r: (r["CV"], r["CA"], por_nome(r)))
    return ordenado


def _criterio_entre(x: dict, y: dict, tamanho_grupo: int, h2h) -> int:
    """Índice do critério que separa x (acima) de y (abaixo)."""
    for i, campo in enumerate(("P", "V", "SG", "GP")):
        if x[campo] != y[campo]:
            return i
    if tamanho_grupo == 2 and h2h(x["time_id"], y["time_id"]) != h2h(y["time_id"], x["time_id"]):
        return IDX_CONFRONTO
    if x["CV"] != y["CV"]:
        return CRITERIOS.index("vermelhos")
    if x["CA"] != y["CA"]:
        return CRITERIOS.index("amarelos")
    return CRITERIOS.index("sorteio")


def ordenar(regs: dict, h2h=None) -> tuple[list[dict], dict]:
    """Ordena os registros. `h2h(a, b)` devolve os pontos de `a` contra `b`;
    a simulação passa uma versão própria, mais rápida, com a mesma regra."""
    h2h = h2h or _h2h_padrao(regs)
    lista = sorted(regs.values(), key=lambda r: _chave_base(r), reverse=True)
    resultado: list[dict] = []
    tamanho_por_time: dict = {}
    i = 0
    while i < len(lista):
        j = i
        while j + 1 < len(lista) and _chave_base(lista[j + 1]) == _chave_base(lista[i]):
            j += 1
        grupo = lista[i:j + 1]
        for r in grupo:
            tamanho_por_time[r["time_id"]] = len(grupo)
        resultado.extend(_resolver_grupo(grupo, h2h))
        i = j + 1
    return resultado, tamanho_por_time


def classificar(partidas: Iterable[dict], filtro: dict | None = None,
                times: list[dict] | None = None) -> list[dict]:
    """Retorna as linhas da tabela já ordenadas, com o critério que decidiu
    cada posição (para o tooltip do site)."""
    regs = acumular(partidas, filtro, times)
    h2h = _h2h_padrao(regs)
    ordem, tam = ordenar(regs, h2h)
    linhas = []
    for pos, reg in enumerate(ordem, start=1):
        jogos = sorted(reg["_jogos"])
        linha = {k: v for k, v in reg.items() if not k.startswith("_")}
        linha["pos"] = pos
        linha["aproveitamento"] = round(100 * reg["P"] / (3 * reg["J"]), 1) if reg["J"] else 0.0
        linha["ultimos"] = [res for *_, res in jogos[-5:]]
        linha["desempate"] = {"acima": None, "abaixo": None}
        linhas.append(linha)
    for i in range(len(ordem) - 1):
        x, y = ordem[i], ordem[i + 1]
        tamanho = tam[x["time_id"]] if _chave_base(x) == _chave_base(y) else 0
        c = _criterio_entre(x, y, tamanho, h2h)
        linhas[i]["desempate"]["abaixo"] = c
        linhas[i + 1]["desempate"]["acima"] = c
    for linha in linhas:
        d = linha["desempate"]
        crit = max((c for c in (d["acima"], d["abaixo"]) if c is not None), default=0)
        linha["criterio"] = CRITERIOS[crit]
        linha["sorteio"] = crit == CRITERIOS.index("sorteio") and linha["J"] > 0
    return linhas


def pontos_por_time(linhas: list[dict]) -> dict:
    return {l["time_id"]: l for l in linhas}
