"""Monte Carlo do restante do campeonato (versão Python, usada para gravar o
snapshot de probabilidades a cada execução).

Espelha `Core.simular` do site: mesma entrada, mesmas regras (desempate
completo da seção 5 e motor de vagas com sorteio das rotas externas ainda
indefinidas). O site roda a mesma conta num Web Worker quando você mexe nos
pesos ou fixa resultados.
"""
from __future__ import annotations

import bisect
import math
import random

from classificacao import acumular, ordenar
from modelo import matriz_placar
from utils import STATUS_ENCERRADO
from vagas import ZONA_LIB_GRUPOS, ZONA_LIB_PRELIMINAR, ZONA_REBAIXAMENTO, ZONA_SULA, calcular_vagas, donos_das_competicoes


def montar_base_simulacao(partidas: list[dict], times: list[dict], modelo, vagas_cfg: dict, competicoes: dict) -> dict:
    """Tudo o que a simulação precisa, menos os λ dos jogos restantes
    (que dependem dos pesos escolhidos). Vai também para o site."""
    regs = acumular(partidas, None, times)
    base, h2h = {}, {}
    for tid, r in regs.items():
        base[str(tid)] = {k: r[k] for k in ("P", "J", "V", "E", "D", "GP", "GC", "CA", "CV")}
        for _, adv, pts, _ in r["_jogos"]:
            chave = f"{tid}|{adv}"
            h2h[chave] = h2h.get(chave, 0) + pts
    donos = donos_das_competicoes(vagas_cfg, competicoes)
    donos_fixos = {k: v for k, v in donos.items() if v is not None}
    externas = {}
    for chave, comp in (competicoes or {}).items():
        if comp.get("status") == "definido" or not comp.get("participantes"):
            continue
        participantes = []
        for p in comp["participantes"]:
            elo = p.get("elo")
            if p.get("tipo") == "serie_a":
                elo = modelo.elo.get(p["id"], 1500)
            participantes.append({**p, "elo": round(elo or 1500, 1)})
        externas[chave] = {"participantes": participantes, "chaveamento": comp.get("chaveamento"),
                           "ida_e_volta": comp.get("ida_e_volta", True), "final_jogo_unico": comp.get("final_jogo_unico", True)}
    return {
        "times": [t["id"] for t in times], "nomes": {str(t["id"]): t["nome"] for t in times},
        "base": base, "h2h_base": h2h, "cartoes": {str(t): v for t, v in modelo.taxa_cartoes.items()},
        "rho": round(modelo.rho, 4), "max_gols": modelo.p["max_gols"], "donos_fixos": donos_fixos,
        "externas": externas, "par_copas": modelo.p["copas"],
    }


def jogos_restantes(partidas: list[dict]) -> list[dict]:
    return [p for p in partidas if p["status"] != STATUS_ENCERRADO]


# ------------------------------------------------------------ sorteios

def _poisson(lmb: float, rnd: random.Random) -> int:
    lim, k, p = math.exp(-lmb), 0, 1.0
    while True:
        p *= rnd.random()
        if p <= lim:
            return k
        k += 1


def _lambda_elo(ea: float, eb: float, casa: int, par: dict) -> float:
    return math.exp(par["mu"] + casa * par["casa"] / 2 + par["beta"] * (ea - eb))


def _confronto(a: dict, b: dict, ida_volta: bool, par: dict, rnd: random.Random):
    if ida_volta:
        ga = _poisson(_lambda_elo(a["elo"], b["elo"], 1, par), rnd) + _poisson(_lambda_elo(a["elo"], b["elo"], -1, par), rnd)
        gb = _poisson(_lambda_elo(b["elo"], a["elo"], -1, par), rnd) + _poisson(_lambda_elo(b["elo"], a["elo"], 1, par), rnd)
    else:
        ga = _poisson(_lambda_elo(a["elo"], b["elo"], 0, par), rnd)
        gb = _poisson(_lambda_elo(b["elo"], a["elo"], 0, par), rnd)
    if ga != gb:
        return (a, b) if ga > gb else (b, a)
    pa = min(0.65, max(0.35, 0.5 + (a["elo"] - b["elo"]) / 2000))
    return (a, b) if rnd.random() < pa else (b, a)


def simular_copa(comp: dict, par: dict, rnd: random.Random):
    """Campeão e vice sorteados a partir dos clubes vivos (igual a Core.simularCopa)."""
    por_id = {p["id"]: p for p in comp["participantes"]}
    vivos, vice = [], None
    if comp.get("chaveamento"):
        final = len(comp["chaveamento"]) * 2 == 2
        for a_id, b_id in comp["chaveamento"]:
            a, b = por_id.get(a_id), por_id.get(b_id) if b_id is not None else None
            if a and b:
                ida_volta = (not comp.get("final_jogo_unico", True)) if final else comp.get("ida_e_volta", True) is not False
                venc, perd = _confronto(a, b, ida_volta, par, rnd)
                vivos.append(venc)
                if final:
                    vice = perd
            elif a:
                vivos.append(a)
    else:
        vivos = comp["participantes"][:]
        rnd.shuffle(vivos)
    if not vivos:
        return None
    while len(vivos) > 1:
        prox = []
        if len(vivos) % 2 == 1:
            vivos.sort(key=lambda p: -p["elo"])
            prox.append(vivos.pop(0))
        eh_final = len(vivos) == 2 and not prox
        for i in range(0, len(vivos), 2):
            iv = (not comp.get("final_jogo_unico", True)) if eh_final else comp.get("ida_e_volta", True) is not False
            venc, perd = _confronto(vivos[i], vivos[i + 1], iv, par, rnd)
            prox.append(venc)
            if eh_final:
                vice = perd
        vivos = prox
    return {"campeao": vivos[0], "vice": vice}


def _codigo(p: dict | None):
    if not p:
        return None
    if p.get("tipo") == "serie_a":
        return p["id"]
    if p.get("tipo") == "br":
        return f"BR:{p['nome']}"
    return "EXT"


def _donos_simulados(entrada: dict, vagas_cfg: dict, rnd: random.Random) -> dict:
    donos = dict(entrada.get("donos_fixos") or {})
    resultado = {nome: simular_copa(comp, entrada["par_copas"], rnd) for nome, comp in (entrada.get("externas") or {}).items()}
    for rota in vagas_cfg["rotas"]:
        if not rota.get("ativa") or rota["id"] in donos:
            continue
        res = resultado.get(rota["competicao"])
        donos[rota["id"]] = _codigo(res["vice"] if rota["posicao"] == "vice" else res["campeao"]) if res else None
    return donos


# ------------------------------------------------------------ simulação

def simular(entrada: dict, jogos: list[dict], vagas_cfg: dict, n: int = 10000, semente: int | None = None) -> dict:
    """jogos: [{id, m, v, lm, lv}] dos jogos restantes."""
    rnd = random.Random(semente)
    times = entrada["times"]
    idx = {t: i for i, t in enumerate(times)}
    nt = len(times)
    cdfs = []
    for j in jogos:
        M = matriz_placar(j["lm"], j["lv"], entrada["rho"], entrada["max_gols"])
        acum, s, n_g = [], 0.0, len(M)
        for i in range(n_g):
            for k in range(n_g):
                s += M[i][k]
                acum.append(s)
        cdfs.append((acum, n_g))
    base = entrada["base"]
    cart = entrada["cartoes"]
    cont = {t: {"titulo": 0, "lib_grupos": 0, "lib_qualquer": 0, "lib_cenario": 0, "sula": 0,
                "rebaixamento": 0, "top4": 0, "pontos": 0, "posicoes": [0] * nt} for t in times}
    pares = [(idx[j["m"]], idx[j["v"]]) for j in jogos]
    cdf_cartao: dict = {}

    def tabela_poisson(lmb: float) -> list[float]:
        # sortear por CDF pré-calculada é bem mais rápido que o método de Knuth em laço
        if lmb not in cdf_cartao:
            acum, s, p = [], 0.0, math.exp(-lmb)
            for k in range(15):
                s += p
                acum.append(s)
                p = p * lmb / (k + 1)
            cdf_cartao[lmb] = acum
        return cdf_cartao[lmb]

    taxas = []
    for j in jogos:
        tm, tv = cart.get(str(j["m"]), [2.2, 0.12]), cart.get(str(j["v"]), [2.2, 0.12])
        taxas.append(tuple(tabela_poisson(x) for x in (tm[0], tm[1], tv[0], tv[1])))
    sortear = lambda acum: min(bisect.bisect_left(acum, rnd.random() * acum[-1]), len(acum) - 1)
    for _ in range(n):
        P = [base.get(str(t), {}).get("P", 0) for t in times]
        V = [base.get(str(t), {}).get("V", 0) for t in times]
        GP = [base.get(str(t), {}).get("GP", 0) for t in times]
        SG = [GP[i] - base.get(str(t), {}).get("GC", 0) for i, t in enumerate(times)]
        CA = [base.get(str(t), {}).get("CA", 0) for t in times]
        CV = [base.get(str(t), {}).get("CV", 0) for t in times]
        resultados = []
        for k, (acum, n_g) in enumerate(cdfs):
            u = rnd.random() * acum[-1]
            pos = min(bisect.bisect_left(acum, u), len(acum) - 1)
            gm, gv = divmod(pos, n_g)
            a, b = pares[k]
            GP[a] += gm
            GP[b] += gv
            SG[a] += gm - gv
            SG[b] += gv - gm
            if gm > gv:
                P[a] += 3
                V[a] += 1
            elif gm < gv:
                P[b] += 3
                V[b] += 1
            else:
                P[a] += 1
                P[b] += 1
            am, vm, av, vv = taxas[k]
            CA[a] += sortear(am)
            CV[a] += sortear(vm)
            CA[b] += sortear(av)
            CV[b] += sortear(vv)
            resultados.append((gm, gv))

        def h2h(x, y, _res=resultados):
            tot = entrada["h2h_base"].get(f"{x}|{y}", 0)
            for q, jq in enumerate(jogos):
                gm, gv = _res[q]
                if jq["m"] == x and jq["v"] == y:
                    tot += 3 if gm > gv else 1 if gm == gv else 0
                elif jq["m"] == y and jq["v"] == x:
                    tot += 3 if gv > gm else 1 if gm == gv else 0
            return tot

        regs = {t: {"time_id": t, "nome": entrada["nomes"][str(t)], "P": P[i], "V": V[i], "SG": SG[i],
                    "GP": GP[i], "CA": CA[i], "CV": CV[i]} for i, t in enumerate(times)}
        ordem = [r["time_id"] for r in ordenar(regs, h2h)[0]]
        vg = calcular_vagas(ordem, vagas_cfg, _donos_simulados(entrada, vagas_cfg, rnd))
        for i, t in enumerate(ordem):
            c, z = cont[t], vg["zonas"].get(t, {})
            c["posicoes"][i] += 1
            c["pontos"] += regs[t]["P"]
            if i == 0:
                c["titulo"] += 1
            if i < 4:
                c["top4"] += 1
            zona = z.get("zona")
            if zona == ZONA_LIB_GRUPOS:
                c["lib_grupos"] += 1
            if zona in (ZONA_LIB_GRUPOS, ZONA_LIB_PRELIMINAR):
                c["lib_qualquer"] += 1
                if z.get("origem") != "tabela":
                    c["lib_cenario"] += 1
            if zona == ZONA_SULA:
                c["sula"] += 1
            if zona == ZONA_REBAIXAMENTO:
                c["rebaixamento"] += 1
    saida = {}
    for t in times:
        c = cont[t]
        saida[str(t)] = {
            "titulo": c["titulo"] / n, "lib_grupos": c["lib_grupos"] / n, "lib_qualquer": c["lib_qualquer"] / n,
            "lib_cenario": c["lib_cenario"] / n, "sula": c["sula"] / n, "rebaixamento": c["rebaixamento"] / n,
            "top4": c["top4"] / n, "pontos_esperados": c["pontos"] / n,
            "posicao_esperada": sum((i + 1) * q for i, q in enumerate(c["posicoes"])) / n,
            "posicoes": [q / n for q in c["posicoes"]],
        }
    return {"n": n, "clubes": saida}


def erro_monte_carlo(p: float, n: int) -> float:
    """Meia-largura do intervalo de 95% em pontos percentuais."""
    return 100 * 1.96 * math.sqrt(max(p * (1 - p), 1e-9) / n)
