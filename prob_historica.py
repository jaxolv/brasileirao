"""Probabilidade histórica (P_hist): regressão logística regularizada treinada
nas temporadas anteriores (2006 em diante).

"Com X pontos na rodada R, a Y pontos do 16º, quantos clubes historicamente
caíram?" — essa é a pergunta que P_hist responde. Poucas variáveis, L2 e
validação deixando uma temporada de fora (no backtest.py), porque a amostra
é pequena (~80 rebaixados e ~20 campeões em 20 temporadas). Nunca é usada
sozinha: entra na combinação empilhada com a simulação.
"""
from __future__ import annotations

import math

from utils import TOTAL_RODADAS, stable_hash

ALVOS = ("titulo", "top4", "rebaixamento")
VARIAVEIS = ["posicao", "aproveitamento", "dif_1o", "dif_4o", "dif_16o", "fracao_jogada"]


def _sigmoide(z: float) -> float:
    if z >= 0:
        return 1 / (1 + math.exp(-z))
    e = math.exp(z)
    return e / (1 + e)


def caracteristicas(pontos: int, jogos: int, pos: int, p1: int, p4: int, p16: int) -> list[float]:
    resto = max(TOTAL_RODADAS - jogos, 0)
    escala = math.sqrt(resto + 1)
    return [
        (pos - 1) / 19,
        pontos / (3 * jogos) if jogos else 0.5,
        (pontos - p1) / escala,
        (pontos - p4) / escala,
        (pontos - p16) / escala,
        jogos / TOTAL_RODADAS,
    ]


def linhas_treino(historico_temporadas: dict, passo: int = 1, excluir: str | None = None) -> list[tuple]:
    """(x, alvos, ano) para cada clube, temporada e rodada."""
    linhas = []
    for ano, t in historico_temporadas.get("temporadas", {}).items():
        if ano == excluir:
            continue
        d = t["desfecho"]
        alvo = {}
        for tid in t["clubes"]:
            tid_i = int(tid)
            alvo[tid] = (int(tid_i == d["campeao"]), int(tid_i in d["g4"]), int(tid_i in d["rebaixados"]))
        for r in range(0, TOTAL_RODADAS - 1, passo):
            tabela = sorted(t["clubes"].items(), key=lambda kv: kv[1]["posicao"][r])
            pts = [c["pontos"][r] for _, c in tabela]
            for tid, c in tabela:
                x = caracteristicas(c["pontos"][r], c["jogos"][r], c["posicao"][r], pts[0], pts[3], pts[15])
                linhas.append((x, alvo[tid], ano))
    return linhas


def _resolver(A: list[list[float]], b: list[float]) -> list[float]:
    """Eliminação de Gauss com pivoteamento (sistemas pequenos, sem numpy)."""
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[piv] = M[piv], M[c]
        if abs(M[c][c]) < 1e-12:
            continue
        for r in range(n):
            if r != c:
                f = M[r][c] / M[c][c]
                for k in range(c, n + 1):
                    M[r][k] -= f * M[c][k]
    return [M[i][n] / M[i][i] if abs(M[i][i]) > 1e-12 else 0.0 for i in range(n)]


def _inversa(A: list[list[float]]) -> list[list[float]]:
    n = len(A)
    cols = [_resolver(A, [1.0 if i == j else 0.0 for i in range(n)]) for j in range(n)]
    return [[cols[j][i] for j in range(n)] for i in range(n)]


def ajustar_logistica(X: list[list[float]], y: list[int], lam: float = 1.0, iteracoes: int = 25) -> dict:
    """IRLS (Newton) com penalidade L2; intercepto não é penalizado."""
    k = len(X[0])
    medias = [sum(x[i] for x in X) / len(X) for i in range(k)]
    desv = [max(math.sqrt(sum((x[i] - medias[i]) ** 2 for x in X) / len(X)), 1e-9) for i in range(k)]
    Z = [[1.0] + [(x[i] - medias[i]) / desv[i] for i in range(k)] for x in X]
    d = k + 1
    beta = [0.0] * d
    hess = [[0.0] * d for _ in range(d)]
    for _ in range(iteracoes):
        grad = [0.0] * d
        hess = [[0.0] * d for _ in range(d)]
        for z, yi in zip(Z, y):
            p = _sigmoide(sum(b * zi for b, zi in zip(beta, z)))
            w = max(p * (1 - p), 1e-9)
            r = yi - p
            for i in range(d):
                grad[i] += r * z[i]
                wi = w * z[i]
                linha = hess[i]
                for j in range(i, d):
                    linha[j] += wi * z[j]
        for i in range(d):
            for j in range(i):
                hess[i][j] = hess[j][i]
        for i in range(1, d):
            hess[i][i] += lam
            grad[i] -= lam * beta[i]
        passo = _resolver(hess, grad)
        beta = [b + s for b, s in zip(beta, passo)]
        if max(abs(s) for s in passo) < 1e-6:
            break
    return {"beta": beta, "medias": medias, "desvios": desv, "cov": _inversa(hess), "n": len(y), "eventos": sum(y)}


def prever(modelo: dict, x: list[float]) -> tuple[float, float, float]:
    """Probabilidade e intervalo de 95% (método delta na escala logit)."""
    z = [1.0] + [(xi - m) / s for xi, m, s in zip(x, modelo["medias"], modelo["desvios"])]
    eta = sum(b * zi for b, zi in zip(modelo["beta"], z))
    var = sum(z[i] * modelo["cov"][i][j] * z[j] for i in range(len(z)) for j in range(len(z)))
    se = math.sqrt(max(var, 0))
    return _sigmoide(eta), _sigmoide(eta - 1.96 * se), _sigmoide(eta + 1.96 * se)


def treinar(historico_temporadas: dict, cfg: dict, excluir: str | None = None) -> dict | None:
    linhas = linhas_treino(historico_temporadas, cfg.get("rodadas_treino_passo", 1), excluir)
    if len(linhas) < 500:
        return None
    X = [l[0] for l in linhas]
    modelos = {}
    for i, alvo in enumerate(ALVOS):
        modelos[alvo] = ajustar_logistica(X, [l[1][i] for l in linhas], cfg.get("regularizacao", 1.0))
    temporadas = {l[2] for l in linhas}
    return {"alvos": modelos, "n_temporadas": len(temporadas), "variaveis": VARIAVEIS,
            "n_eventos": {a: modelos[a]["eventos"] // max(1, (TOTAL_RODADAS - 1) // cfg.get("rodadas_treino_passo", 1)) for a in ALVOS}}


def treinar_com_cache(historico_temporadas: dict, cfg: dict, anterior: dict | None, origem: str = "") -> dict | None:
    """Só re-treina quando o histórico, a fonte ou a configuração mudam."""
    desfechos = {a: t["desfecho"] for a, t in historico_temporadas.get("temporadas", {}).items()}
    chave = stable_hash({"desfechos": desfechos, "cfg": cfg, "origem": origem})
    if anterior and anterior.get("chave") == chave:
        return anterior
    modelo = treinar(historico_temporadas, cfg)
    if modelo:
        modelo["chave"] = chave
    return modelo


def p_hist_atual(modelo: dict, tabela: list[dict]) -> dict:
    """P_hist de cada clube a partir da tabela atual."""
    if not modelo or len(tabela) < 16:
        return {}
    pts = [l["P"] for l in tabela]
    saida = {}
    for l in tabela:
        x = caracteristicas(l["P"], l["J"], l["pos"], pts[0], pts[3], pts[15])
        saida[str(l["time_id"])] = {a: [round(v, 4) for v in prever(modelo["alvos"][a], x)] for a in ALVOS}
    return saida


def combinar(p_sim: float, p_hist: float | None, pesos: dict) -> float:
    """Empilhamento: sigmoide(a·logit(P_sim) + b·logit(P_hist) + c)."""
    logit = lambda p: math.log(min(max(p, 1e-4), 1 - 1e-4) / (1 - min(max(p, 1e-4), 1 - 1e-4)))
    if p_hist is None:
        return p_sim
    return _sigmoide(pesos.get("a", 1.0) * logit(p_sim) + pesos.get("b", 0.0) * logit(p_hist) + pesos.get("c", 0.0))
