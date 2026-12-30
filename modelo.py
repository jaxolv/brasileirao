"""Modelo de previsão de partidas (transparente e explicável).

log λ = μ + Σ_f peso_f · c_f, onde c_f é a contribuição calibrada de cada
fator (em escala log de gols esperados). Isso permite:
- explicar a previsão fator a fator (gráfico em cascata);
- mudar pesos no site e recalcular sem refazer o ajuste;
- desligar fatores sem quebrar nada.

Fatores (config/modelo.json):
 desempenho_temporada  força Dixon-Coles com decaimento + Elo + forma + chutes no gol
 outras_competicoes    forma em copas/estaduais + cansaço
 fator_casa            vantagem de mando estimada dos dados + ajuste por clube + torcida
 desfalques            lesionados, suspensos e vendidos ponderados pela importância
 adversario_recente    momento do adversário (7 jogos, todas as competições)
 anos_anteriores       prior das 3 temporadas anteriores (encolhimento jogos/(jogos+k))
 retrospecto           últimos 10 confrontos diretos (fraco, com encolhimento forte)

Probabilidades de placar: Poisson com correção de Dixon-Coles (ρ) para
placares baixos.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from utils import STATUS_ENCERRADO, parse_iso, stable_hash

FATORES = ["desempenho_temporada", "outras_competicoes", "fator_casa", "desfalques",
           "adversario_recente", "anos_anteriores", "retrospecto"]
BACKTESTAVEIS = {"desempenho_temporada", "fator_casa", "anos_anteriores", "retrospecto"}


def versao_modelo(cfg: dict) -> str:
    """Hash do que muda a previsão (ignora textos e o bloco de qualidade).
    Usa os multiplicadores efetivos: percentuais que dão o mesmo modelo dão a mesma versão."""
    mult = pesos_do_cfg(cfg)
    fatores = {k: {"ativo": v["ativo"], "peso": mult[k] if v["ativo"] else v.get("peso", 0.0)} for k, v in cfg["fatores"].items()}
    return stable_hash({"fatores": fatores, "parametros": cfg["parametros"], "combinacao": cfg["combinacao"]})


def usa_percentuais(cfg: dict) -> bool:
    return any("percentual" in v for v in cfg["fatores"].values())


def multiplicadores(percentuais: dict, ativos: dict, influencia: dict, escala: float) -> dict:
    """Converte a divisão em percentuais no multiplicador de cada fator.

    percentual = fatia do efeito total do modelo que cabe ao fator (os
    ligados somam 100%; se não somarem, são normalizados). influencia_ref é
    o efeito médio do fator com multiplicador 1 numa temporada inteira
    (média de |contribuição do mandante − do visitante|), e escala é o
    efeito total que o modelo distribui entre os fatores. Então
        multiplicador = (percentual / Σ percentuais ligados) × escala / influencia_ref
    e, em média, o fator responde por exatamente o percentual escolhido.
    Arredondado a 2 casas, igual no site."""
    soma = sum(max(percentuais.get(f, 0.0), 0.0) for f in percentuais if ativos.get(f, True))
    out = {}
    for f in percentuais:
        ref = influencia.get(f) or 0.0
        if not ativos.get(f, True) or soma <= 0 or ref <= 0:
            out[f] = 0.0
            continue
        out[f] = round(max(percentuais[f], 0.0) / soma * escala / ref, 2)
    return out


def percentuais_de(mult: dict, influencia: dict) -> tuple[dict, float]:
    """Inverso de `multiplicadores`: a divisão percentual e a escala que reproduzem esses multiplicadores."""
    efeito = {f: mult.get(f, 0.0) * (influencia.get(f) or 0.0) for f in mult}
    escala = sum(efeito.values())
    return {f: round(100 * e / escala, 2) if escala else 0.0 for f, e in efeito.items()}, round(escala, 4)


def pesos_do_cfg(cfg: dict) -> dict:
    """Multiplicador efetivo de cada fator (0 para os desligados)."""
    fat = cfg["fatores"]
    if not usa_percentuais(cfg):  # formato antigo: 'peso' já é o multiplicador
        return {f: (v["peso"] if v.get("ativo", True) else 0.0) for f, v in fat.items()}
    return multiplicadores({f: float(v.get("percentual", 0.0)) for f, v in fat.items()},
                           {f: v.get("ativo", True) for f, v in fat.items()},
                           {f: float(v.get("influencia_ref", 0.0)) for f, v in fat.items()},
                           float((cfg.get("percentuais") or {}).get("escala", 0.0)))


# ------------------------------------------------------------ probabilidades de placar

def _poisson_vetor(lmb: float, n: int) -> list[float]:
    v, p = [], math.exp(-lmb)
    for k in range(n + 1):
        v.append(p)
        p = p * lmb / (k + 1)
    return v


def _tau(i: int, j: int, lm: float, lv: float, rho: float) -> float:
    if i == 0 and j == 0:
        return 1 - lm * lv * rho
    if i == 0 and j == 1:
        return 1 + lm * rho
    if i == 1 and j == 0:
        return 1 + lv * rho
    if i == 1 and j == 1:
        return 1 - rho
    return 1.0


def matriz_placar(lm: float, lv: float, rho: float, max_gols: int = 10) -> list[list[float]]:
    pm, pv = _poisson_vetor(lm, max_gols), _poisson_vetor(lv, max_gols)
    M = [[max(pm[i] * pv[j] * _tau(i, j, lm, lv, rho), 0.0) for j in range(max_gols + 1)] for i in range(max_gols + 1)]
    s = sum(map(sum, M))
    return [[x / s for x in linha] for linha in M]


def resumo_placar(lm: float, lv: float, rho: float, max_gols: int = 10) -> dict:
    M = matriz_placar(lm, lv, rho, max_gols)
    pm = pe = pv = 0.0
    lista = []
    for i, linha in enumerate(M):
        for j, x in enumerate(linha):
            if i > j:
                pm += x
            elif i == j:
                pe += x
            else:
                pv += x
            lista.append((i, j, x))
    lista.sort(key=lambda t: -t[2])
    return {"p_mandante": pm, "p_empate": pe, "p_visitante": pv,
            "top5": [[i, j, round(x, 4)] for i, j, x in lista[:5]], "provavel": [lista[0][0], lista[0][1]]}


# ------------------------------------------------------------ ajuste Poisson

def ajustar_poisson(jogos: list[tuple], iteracoes: int = 40, h_inicial: float = 0.3,
                    prior: dict | None = None, k_prior: float = 0.0) -> dict:
    """Ataque/defesa por clube (modelo log-linear de Maher/Dixon-Coles).

    jogos: [(mandante, visitante, gm, gv, peso)]. Atualizações alternadas
    convergem para a máxima verossimilhança de Poisson, sem bibliotecas.
    Com `prior` ({"a": {}, "d": {}}) e `k_prior` > 0, cada clube ganha
    k_prior "jogos fictícios" com a força do prior (estimativa MAP): com
    poucos jogos a força fica perto do prior; com muitos, perto dos dados.
    Isso evita forças extremas no começo do campeonato."""
    if not jogos:
        return {"mu": math.log(1.25), "h": h_inicial, "a": {}, "d": {}, "n": {}}
    times = sorted({j[0] for j in jogos} | {j[1] for j in jogos})
    a = {t: 0.0 for t in times}
    d = {t: 0.0 for t in times}
    total_w = sum(j[4] for j in jogos)
    mu = math.log(max(sum((j[2] + j[3]) * j[4] for j in jogos) / (2 * total_w), 0.3))
    h = h_inicial
    n = {t: 0 for t in times}
    for m, v, *_ in jogos:
        n[m] += 1
        n[v] += 1
    pa = (prior or {}).get("a", {})
    pd = (prior or {}).get("d", {})
    k0 = max(k_prior, 0.25)  # 0.25 jogo fictício neutro já evita log(0)
    for _ in range(iteracoes):
        base = math.exp(mu)
        num = {t: k0 * base * math.exp(pa.get(t, 0.0)) for t in times}
        den = {t: k0 * base for t in times}
        for m, v, gm, gv, w in jogos:
            num[m] += w * gm
            den[m] += w * math.exp(mu + h / 2 - d[v])
            num[v] += w * gv
            den[v] += w * math.exp(mu - h / 2 - d[m])
        a = {t: math.log(num[t] / den[t]) for t in times}
        media = sum(a.values()) / len(a)
        a = {t: x - media for t, x in a.items()}
        num = {t: k0 * base * math.exp(-pd.get(t, 0.0)) for t in times}
        den = {t: k0 * base for t in times}
        for m, v, gm, gv, w in jogos:
            num[v] += w * gm
            den[v] += w * math.exp(mu + h / 2 + a[m])
            num[m] += w * gv
            den[m] += w * math.exp(mu - h / 2 + a[v])
        d = {t: -math.log(num[t] / den[t]) for t in times}
        media = sum(d.values()) / len(d)
        d = {t: x - media for t, x in d.items()}
        H = sum(w * gm for _, _, gm, _, w in jogos)
        A = sum(w * gv for _, _, _, gv, w in jogos)
        EH = sum(w * math.exp(a[m] - d[v]) for m, v, _, _, w in jogos)
        EA = sum(w * math.exp(a[v] - d[m]) for m, v, _, _, w in jogos)
        h = math.log(max(H, 0.5) * EA / (max(A, 0.5) * EH))
        mu = math.log((H + A) / (EH * math.exp(h / 2) + EA * math.exp(-h / 2)))
    return {"mu": mu, "h": h, "a": a, "d": d, "n": n}


def estimar_rho(jogos: list[tuple], params: dict, lo: float, hi: float) -> float:
    """ρ de Dixon-Coles por busca em grade (só afeta placares 0-0, 1-0, 0-1, 1-1)."""
    melhor, melhor_ll = 0.0, -1e18
    passos = int(round((hi - lo) / 0.01))
    for k in range(passos + 1):
        rho = lo + k * 0.01
        ll = 0.0
        for m, v, gm, gv, w in jogos:
            if gm > 1 or gv > 1:
                continue
            lm = math.exp(params["mu"] + params["h"] / 2 + params["a"].get(m, 0) - params["d"].get(v, 0))
            lv = math.exp(params["mu"] - params["h"] / 2 + params["a"].get(v, 0) - params["d"].get(m, 0))
            t = _tau(gm, gv, lm, lv, rho)
            if t <= 0:
                ll = -1e18
                break
            ll += w * math.log(t)
        if ll > melhor_ll:
            melhor, melhor_ll = rho, ll
    return melhor


# ------------------------------------------------------------ Elo

def atualizar_elo(elo: dict, m, v, gm: int, gv: int, k: float, casa: float) -> None:
    em, ev = elo[m], elo[v]
    esperado = 1 / (1 + 10 ** ((ev - (em + casa)) / 400))
    real = 1.0 if gm > gv else 0.5 if gm == gv else 0.0
    mult = math.log(abs(gm - gv) + 1) + 1  # goleadas mexem mais no rating
    delta = k * mult * (real - esperado)
    elo[m] = em + delta
    elo[v] = ev - delta


_MEMO: dict = {}


def _memo(chave, funcao):
    """Guarda cálculos que não dependem da rodada (prior, Elo histórico):
    a reconstrução rodada a rodada reaproveita em vez de refazer 38 vezes."""
    if chave not in _MEMO:
        _MEMO[chave] = funcao()
    return _MEMO[chave]


def elo_historico(historico: dict, p: dict) -> dict:
    """Elo acumulado desde 2006, com regressão à média a cada temporada."""
    def calcular():
        elo: dict = {}
        for ano in sorted(historico, key=int):
            ids = {int(t) for t in historico[ano]["times"]}
            for t in list(elo):
                elo[t] = 1500 + (1 - p["elo_regressao"]) * (elo[t] - 1500)
            for t in ids:
                elo.setdefault(t, p["elo_inicial_promovido"])
            for linha in sorted(historico[ano]["partidas"], key=lambda l: l[1] or ""):
                _, _, m, v, gm, gv = linha
                if gm is None:
                    continue
                atualizar_elo(elo, m, v, gm, gv, p["elo_k"], p["elo_casa"])
        return {t: 1500 + (1 - p["elo_regressao"]) * (x - 1500) for t, x in elo.items()}
    chave = ("elo", id(historico), len(historico), stable_hash([p["elo_regressao"], p["elo_inicial_promovido"], p["elo_k"], p["elo_casa"]]))
    return _memo(chave, calcular)


def calcular_elo(historico: dict, jogos_atuais: list[tuple], times_atuais: list, p: dict) -> dict:
    elo = dict(elo_historico(historico, p))
    for t in times_atuais:
        elo.setdefault(t, p["elo_inicial_promovido"])
    for m, v, gm, gv, _ in jogos_atuais:
        atualizar_elo(elo, m, v, gm, gv, p["elo_k"], p["elo_casa"])
    return elo


# ------------------------------------------------------------ insumos

@dataclass
class Insumos:
    partidas: list[dict]
    historico: dict
    temporada: int
    agora: datetime
    times: list[dict] = field(default_factory=list)
    forma_externa: dict = field(default_factory=dict)
    desfalques: dict = field(default_factory=dict)
    jogadores_partidas: dict = field(default_factory=dict)
    overrides: dict = field(default_factory=dict)
    h2h_api: dict = field(default_factory=dict)
    capacidades: dict = field(default_factory=dict)
    retrospectivo: bool = False


def _pontos(gp: int, gc: int) -> int:
    return 3 if gp > gc else 1 if gp == gc else 0


class Modelo:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.p = cfg["parametros"]
        self.versao = versao_modelo(cfg)
        self.pesos_padrao = pesos_do_cfg(cfg)

    # ---------------------------------------------------- ajuste
    def ajustar(self, ins: Insumos) -> "Modelo":
        p = self.p
        self.ins = ins
        self.times = [t["id"] for t in ins.times] or sorted({x["mandante_id"] for x in ins.partidas})
        self.encerradas = sorted(
            (x for x in ins.partidas if x["status"] == STATUS_ENCERRADO and x["gols_mandante"] is not None),
            key=lambda x: x["data_utc"] or "")
        self._ajustar_prior()
        meia_vida = p["meia_vida_dias"]
        jogos = []
        for x in self.encerradas:
            dias = max((ins.agora - parse_iso(x["data_utc"])).total_seconds() / 86400, 0)
            jogos.append((x["mandante_id"], x["visitante_id"], x["gols_mandante"], x["gols_visitante"], 0.5 ** (dias / meia_vida)))
        self.jogos_temporada = jogos
        fit = ajustar_poisson(jogos, h_inicial=self.prior["h"], prior=self.prior, k_prior=p["k_encolhimento"]) if jogos else None
        n_liga = len(jogos)
        s_liga = n_liga / (n_liga + p["k_casa_liga"])
        self.mu = (fit["mu"] * s_liga + self.prior["mu"] * (1 - s_liga)) if fit else self.prior["mu"]
        self.H = (fit["h"] * s_liga + self.prior["h"] * (1 - s_liga)) if fit else self.prior["h"]
        self.fit = fit or {"a": {}, "d": {}, "n": {}}
        self.n_jogos = {t: 0 for t in self.times}
        for m, v, *_ in jogos:
            self.n_jogos[m] = self.n_jogos.get(m, 0) + 1
            self.n_jogos[v] = self.n_jogos.get(v, 0) + 1
        self.rho = estimar_rho(jogos + self.prior["jogos_rho"], {"mu": self.mu, "h": self.H, "a": self.fit["a"], "d": self.fit["d"]},
                               p["rho_min"], p["rho_max"]) if (jogos or self.prior["jogos_rho"]) else -0.05
        self.elo = calcular_elo(ins.historico, jogos, self.times, p)
        self._ajustar_casa_clubes()
        self._ajustar_forma()
        self._importancia_jogadores()
        self._cartoes()
        return self

    def _ajustar_prior(self) -> None:
        """Força média de cada clube nas últimas 3 temporadas (peso decrescente)."""
        p = self.p
        anos = sorted((a for a in self.ins.historico if int(a) < self.ins.temporada), key=int, reverse=True)[:len(p["prior_anos_pesos"])]
        acum: dict = {}
        mus, hs, jogos_rho = [], [], []
        for peso, ano in zip(p["prior_anos_pesos"], anos):
            linhas = [l for l in self.ins.historico[ano]["partidas"] if l[4] is not None]
            jogos = [(l[2], l[3], l[4], l[5], 1.0) for l in linhas]
            fit = _memo(("prior", id(self.ins.historico), ano, len(linhas)), lambda j=jogos: ajustar_poisson(j, iteracoes=30))
            mus.append((peso, fit["mu"]))
            hs.append((peso, fit["h"]))
            if ano == anos[0]:
                jogos_rho = [(m, v, gm, gv, 0.5) for m, v, gm, gv, _ in jogos]
            for t in fit["a"]:
                acc = acum.setdefault(t, [0.0, 0.0, 0.0])
                acc[0] += peso * fit["a"][t]
                acc[1] += peso * fit["d"][t]
                acc[2] += peso
        promovido = p["prior_promovido"]
        # forças de anos anteriores regridem à média (times mudam de um ano para outro)
        reg = 1 - p.get("prior_regressao", 0.0)
        self.prior = {
            "a": {t: reg * (v[0] / v[2]) for t, v in acum.items()},
            "d": {t: reg * (v[1] / v[2]) for t, v in acum.items()},
            "mu": (sum(w * x for w, x in mus) / sum(w for w, _ in mus)) if mus else math.log(1.25),
            "h": (sum(w * x for w, x in hs) / sum(w for w, _ in hs)) if hs else 0.3,
            "jogos_rho": jogos_rho,
            "anos": anos,
        }
        ultimos = {int(t) for t in self.ins.historico[anos[0]]["times"]} if anos else set()
        for t in self.times:
            if t not in ultimos:
                # promovido: média histórica (se houver) puxada para o padrão de promovido
                a0, d0 = self.prior["a"].get(t), self.prior["d"].get(t)
                self.prior["a"][t] = promovido["ataque"] if a0 is None else (a0 + promovido["ataque"]) / 2
                self.prior["d"][t] = promovido["defesa"] if d0 is None else (d0 + promovido["defesa"]) / 2

    def _encolhimento(self, t) -> float:
        n = self.n_jogos.get(t, 0)
        return n / (n + self.p["k_encolhimento"])

    def _ajustar_casa_clubes(self) -> None:
        """Ajuste de mando por clube: (saldo em casa − saldo fora) acima da
        média da liga, com encolhimento — clubes com poucos jogos ficam perto de 0."""
        casa, fora = {}, {}
        for m, v, gm, gv, _ in self.jogos_temporada:
            casa.setdefault(m, []).append(gm - gv)
            fora.setdefault(v, []).append(gv - gm)
        todos_c = [x for l in casa.values() for x in l]
        todos_f = [x for l in fora.values() for x in l]
        media_liga = (sum(todos_c) / len(todos_c) - sum(todos_f) / len(todos_f)) if todos_c and todos_f else 0.0
        k = self.p["casa_k_clube"]
        self.casa_clube = {}
        for t in self.times:
            c, f = casa.get(t, []), fora.get(t, [])
            if not c or not f:
                self.casa_clube[t] = 0.0
                continue
            bruto = (sum(c) / len(c) - sum(f) / len(f)) - media_liga
            n = min(len(c), len(f))
            self.casa_clube[t] = bruto * n / (n + k) / 2

    def _lambda_base(self, m, v) -> tuple[float, float]:
        """λ sem fatores de momento (usado para medir a forma recente)."""
        a, d = self._forca(m), self._forca(v)
        lm = math.exp(self.mu + self.H / 2 + a[0] - d[1])
        lv = math.exp(self.mu - self.H / 2 + d[0] - a[1])
        return lm, lv

    def _forca(self, t) -> tuple[float, float]:
        """Força final (MAP: dados da temporada + prior)."""
        if t in self.fit["a"]:
            return self.fit["a"][t], self.fit["d"][t]
        return self.prior["a"].get(t, 0.0), self.prior["d"].get(t, 0.0)

    def _ajustar_forma(self) -> None:
        """Forma recente (gols acima/abaixo do esperado) e chutes no gol."""
        n = self.p["forma_jogos"]
        por_time: dict = {}
        for x in self.encerradas:
            lm, lv = self._lambda_base(x["mandante_id"], x["visitante_id"])
            por_time.setdefault(x["mandante_id"], []).append((x["gols_mandante"] - lm, x["gols_visitante"] - lv))
            por_time.setdefault(x["visitante_id"], []).append((x["gols_visitante"] - lv, x["gols_mandante"] - lm))
        self.forma = {}
        for t in self.times:
            ult = por_time.get(t, [])[-n:]
            if not ult:
                self.forma[t] = (0.0, 0.0)
                continue
            fator = len(ult) / (len(ult) + 3)
            self.forma[t] = (fator * sum(r[0] for r in ult) / len(ult), fator * sum(r[1] for r in ult) / len(ult))
        # chutes no gol como aproximação de xG (quando a fonte tem estatísticas)
        sot_pro, sot_contra = {}, {}
        for x in self.encerradas:
            est = x.get("estatisticas") or {}
            cm, cv = (est.get("mandante") or {}).get("chutes_no_gol"), (est.get("visitante") or {}).get("chutes_no_gol")
            if cm is None or cv is None:
                continue
            sot_pro.setdefault(x["mandante_id"], []).append(cm)
            sot_contra.setdefault(x["mandante_id"], []).append(cv)
            sot_pro.setdefault(x["visitante_id"], []).append(cv)
            sot_contra.setdefault(x["visitante_id"], []).append(cm)
        todos = [c for l in sot_pro.values() for c in l]
        media = sum(todos) / len(todos) if todos else None
        self.chutes = {}
        for t in self.times:
            pro, contra = sot_pro.get(t, []), sot_contra.get(t, [])
            if not media or not pro:
                self.chutes[t] = (0.0, 0.0)
                continue
            s = len(pro) / (len(pro) + 6)
            self.chutes[t] = (s * math.log((sum(pro) / len(pro) + 0.5) / (media + 0.5)),
                              s * math.log((sum(contra) / len(contra) + 0.5) / (media + 0.5)))

    def _importancia_jogadores(self) -> None:
        """Importância de cada jogador: participação em gols/assistências,
        minutos e pontos por jogo do time com e sem ele (com encolhimento)."""
        p = self.p
        resultado = {}
        for x in self.encerradas:
            resultado[str(x["id"])] = {x["mandante_id"]: _pontos(x["gols_mandante"], x["gols_visitante"]),
                                       x["visitante_id"]: _pontos(x["gols_visitante"], x["gols_mandante"])}
        gols_time, jogos_time = {}, {}
        for x in self.encerradas:
            for t, g in ((x["mandante_id"], x["gols_mandante"]), (x["visitante_id"], x["gols_visitante"])):
                gols_time[t] = gols_time.get(t, 0) + g
                jogos_time[t] = jogos_time.get(t, 0) + 1
        jog: dict = {}
        for pid, linhas in self.ins.jogadores_partidas.items():
            if pid not in resultado:
                continue
            for l in linhas:
                j = jog.setdefault(l["jogador_id"], {"id": l["jogador_id"], "nome": l["nome"], "time_id": l["time_id"],
                                                     "pos": l.get("posicao"), "min": 0, "jogos": 0, "g": 0, "a": 0, "com": []})
                j["min"] += l.get("minutos") or 0
                j["g"] += l.get("gols") or 0
                j["a"] += l.get("assistencias") or 0
                if (l.get("minutos") or 0) >= 45:
                    j["jogos"] += 1
                    j["com"].append(pid)
        self.jogadores: dict = {}
        for j in jog.values():
            t = j["time_id"]
            nj = jogos_time.get(t, 0)
            if not nj:
                continue
            com = set(j["com"])
            pts_com = [resultado[pid][t] for pid in com if t in resultado[pid]]
            pts_sem = [resultado[pid][t] for pid in resultado if t in resultado[pid] and pid not in com]
            delta = 0.0
            if pts_com and pts_sem:
                bruto = sum(pts_com) / len(pts_com) - sum(pts_sem) / len(pts_sem)
                m = min(len(pts_com), len(pts_sem))
                delta = bruto * m / (m + 6)
            share = (j["g"] + 0.7 * j["a"]) / max(gols_time.get(t, 0), 1) * j["jogos"] / (j["jogos"] + 5)
            min_share = j["min"] / (90 * nj)
            ataque = math.log(max(0.6, 1 - p["desfalque_coef"] * share - p["desfalque_ppg_coef"] * max(0.0, delta)))
            defesa = 0.0
            if j["pos"] == "G" and min_share > 0.5:
                defesa = p["goleiro_coef"] * min_share
            elif j["pos"] == "D" and min_share > 0.6:
                defesa = p["defensor_coef"] * min_share
            self.jogadores.setdefault(t, []).append({
                "id": j["id"], "nome": j["nome"], "pos": j["pos"], "gols": j["g"], "assistencias": j["a"],
                "minutos": j["min"], "delta_ppg": round(delta, 3),
                "efeito": [round(ataque, 4), round(defesa, 4)],
            })
        for t in self.jogadores:
            self.jogadores[t].sort(key=lambda j: (j["efeito"][0] - j["efeito"][1]))

    def _cartoes(self) -> None:
        from classificacao import cartoes_partida
        padrao = self.p["cartoes_padrao"]
        soma = {}
        for x in self.encerradas:
            am_m, vm_m, am_v, vm_v = cartoes_partida(x)
            for t, am, vm in ((x["mandante_id"], am_m, vm_m), (x["visitante_id"], am_v, vm_v)):
                s = soma.setdefault(t, [0, 0, 0])
                s[0] += am
                s[1] += vm
                s[2] += 1
        self.taxa_cartoes = {}
        for t in self.times:
            am, vm, n = soma.get(t, [0, 0, 0])
            k = 5  # encolhe para a média padrão com poucos jogos
            self.taxa_cartoes[t] = [round((am + k * padrao["amarelos"]) / (n + k), 3),
                                    round((vm + k * padrao["vermelhos"]) / (n + k), 3)]

    # ---------------------------------------------------- fatores por partida
    def _jogos_do_time_antes(self, t, data: datetime) -> list[tuple]:
        """(data, mando) de todos os jogos do clube antes da data, em todas as competições."""
        jogos = []
        for x in self.ins.partidas:
            if t not in (x["mandante_id"], x["visitante_id"]) or not x.get("data_utc"):
                continue
            d = parse_iso(x["data_utc"])
            if d < data and (x["status"] == STATUS_ENCERRADO or d > self.ins.agora):
                jogos.append((d, "casa" if x["mandante_id"] == t else "fora", True))
        for j in self.ins.forma_externa.get(str(t), []):
            if j.get("brasileirao"):
                continue
            d = parse_iso(j.get("data_utc"))
            if d and d < data:
                jogos.append((d, j.get("mando"), False))
        return sorted(jogos)

    def _cansaco(self, t, data: datetime) -> float:
        p = self.p
        if self.ins.retrospectivo or data - self.ins.agora > timedelta(days=p["cansaco_janela_dias"]):
            return 0.0
        jogos = self._jogos_do_time_antes(t, data)
        if not jogos:
            return 0.0
        descanso = (data - jogos[-1][0]).total_seconds() / 86400
        ultimos14 = [j for j in jogos if (data - j[0]).days < 14]
        viagens = sum(1 for j in ultimos14 if j[1] == "fora")
        return (p["cansaco_coef"] * max(0.0, 4 - descanso) / 4
                + p["jogos14_coef"] * max(0, len(ultimos14) - 3)
                + p["viagem_coef"] * max(0, viagens - 2))

    def _forma_externa(self, t, data: datetime) -> float:
        p = self.p
        jogos = [j for j in self.ins.forma_externa.get(str(t), []) if not j.get("brasileirao")
                 and (parse_iso(j.get("data_utc")) or data) < data][:7]
        if not jogos:
            return 0.0
        ppg = sum(_pontos(j["gols_pro"], j["gols_contra"]) for j in jogos) / len(jogos)
        saldo = sum(j["gols_pro"] - j["gols_contra"] for j in jogos) / len(jogos)
        bruto = 0.5 * (ppg - p["externa_neutro_ppg"]) / p["externa_neutro_ppg"] + 0.5 * saldo / 2
        return bruto * len(jogos) / (len(jogos) + 3)

    def _momento(self, t, data: datetime) -> float:
        """Pontos por jogo nos últimos 7 jogos (todas as competições), centrado."""
        jogos = [j for j in self.ins.forma_externa.get(str(t), []) if (parse_iso(j.get("data_utc")) or data) < data]
        if not jogos:
            jogos_br = [x for x in self.encerradas if t in (x["mandante_id"], x["visitante_id"])
                        and parse_iso(x["data_utc"]) < data][-7:]
            jogos = [{"gols_pro": x["gols_mandante"] if x["mandante_id"] == t else x["gols_visitante"],
                      "gols_contra": x["gols_visitante"] if x["mandante_id"] == t else x["gols_mandante"]} for x in jogos_br]
        jogos = jogos[:7]
        if not jogos:
            return 0.0
        ppg = sum(_pontos(j["gols_pro"], j["gols_contra"]) for j in jogos) / len(jogos)
        return (ppg - 1.4) / 1.4 * len(jogos) / (len(jogos) + 3)

    def _proximo_jogo(self, t):
        futuros = [x for x in self.ins.partidas if x["status"] != STATUS_ENCERRADO and x.get("data_utc")
                   and t in (x["mandante_id"], x["visitante_id"]) and parse_iso(x["data_utc"]) > self.ins.agora]
        return min(futuros, key=lambda x: x["data_utc"])["id"] if futuros else None

    def ausentes(self, t, partida: dict) -> list[dict]:
        """Jogadores fora desta partida, com o motivo."""
        if self.ins.retrospectivo:
            return []
        data = parse_iso(partida.get("data_utc")) or self.ins.agora
        info = self.ins.desfalques.get(str(t)) or {}
        fora = []
        proximo = self._proximo_jogo(t)
        n_sem_data = self.p["desfalque_lesao_jogos_sem_data"]
        for l in info.get("lesionados", []) + info.get("manuais", []):
            ate = parse_iso(l["ate"] + "T23:59:59-03:00") if l.get("ate") else None
            if ate is not None:
                ok = data <= ate
            else:
                ok = data <= self.ins.agora + timedelta(days=4 * n_sem_data)
            if ok and l.get("tipo") != "dúvida":
                fora.append({**l, "motivo_tipo": "lesão" if l in info.get("lesionados", []) else "manual"})
        if partida.get("id") == proximo:
            fora += [{**s, "motivo_tipo": "suspensão"} for s in info.get("suspensos", [])]
        fora += [{**v, "motivo_tipo": "vendido"} for v in info.get("vendidos", [])]
        return fora

    def _efeito_desfalques(self, t, partida: dict) -> tuple[float, float, list]:
        importancia = {j["id"]: j for j in self.jogadores.get(t, [])}
        por_nome = {j["nome"].casefold(): j for j in self.jogadores.get(t, [])}
        ataque = defesa = 0.0
        usados, vistos = [], set()
        for a in self.ausentes(t, partida):
            j = importancia.get(a.get("jogador_id")) or por_nome.get((a.get("nome") or "").casefold())
            if not j or j["id"] in vistos:
                continue
            vistos.add(j["id"])
            ataque += j["efeito"][0]
            defesa += j["efeito"][1]
            usados.append({"id": j["id"], "nome": j["nome"], "motivo": a.get("motivo_tipo"), "efeito": j["efeito"]})
        return ataque, defesa, usados

    def _retrospecto(self, m, v, data: datetime) -> tuple[float, list]:
        jogos = []
        chave = "-".join(str(x) for x in sorted((m, v)))
        if chave in self.ins.h2h_api:
            for j in self.ins.h2h_api[chave]:
                dj = parse_iso(j.get("data_utc"))
                if dj and dj < self.ins.agora:
                    jogos.append((j["data_utc"], j["mandante_id"], j["visitante_id"], j["gols_mandante"], j["gols_visitante"]))
        else:
            for ano, dados in self.ins.historico.items():
                for r, d, a, b, ga, gb in dados["partidas"]:
                    if {a, b} == {m, v} and ga is not None:
                        jogos.append((d, a, b, ga, gb))
            for x in self.encerradas:
                if {x["mandante_id"], x["visitante_id"]} == {m, v} and parse_iso(x["data_utc"]) < data:
                    jogos.append((x["data_utc"], x["mandante_id"], x["visitante_id"], x["gols_mandante"], x["gols_visitante"]))
        jogos = sorted(jogos, key=lambda j: j[0] or "", reverse=True)[:10]
        if not jogos:
            return 0.0, []
        pm = sum(_pontos(ga, gb) if a == m else _pontos(gb, ga) for _, a, b, ga, gb in jogos)
        pv = sum(_pontos(gb, ga) if a == m else _pontos(ga, gb) for _, a, b, ga, gb in jogos)
        x = (pm - pv) / (3 * len(jogos))
        k = self.p["retrospecto_k"]
        return x * len(jogos) / (len(jogos) + k), [list(j) for j in jogos]

    def _modificador_torcida(self, partida: dict) -> tuple[float, str]:
        ov = ((self.ins.overrides.get("partidas") or {}).get(str(partida.get("id"))) or {})
        tipo = ov.get("mando", "normal")
        return self.p["torcida"].get(tipo, 1.0), tipo

    def contribuicoes(self, partida: dict) -> dict:
        """c_f de cada fator para (mandante, visitante), em escala log."""
        p = self.p
        m, v = partida["mandante_id"], partida["visitante_id"]
        data = parse_iso(partida.get("data_utc")) or self.ins.agora
        e = p["elo_mistura"]
        # a força MAP mistura temporada e prior; o prior (peso 1 − s) vai para
        # "anos anteriores" e o restante para "desempenho na temporada"
        sm, sv = self._encolhimento(m), self._encolhimento(v)
        am, dm = self._forca(m)
        av, dv = self._forca(v)
        pam, pdm = self.prior["a"].get(m, 0.0), self.prior["d"].get(m, 0.0)
        pav, pdv = self.prior["a"].get(v, 0.0), self.prior["d"].get(v, 0.0)
        elo_termo = p["elo_beta"] * (self.elo.get(m, 1500) - self.elo.get(v, 1500)) / 2
        fm, fv = self.forma.get(m, (0, 0)), self.forma.get(v, (0, 0))
        cm_, cv_ = self.chutes.get(m, (0, 0)), self.chutes.get(v, (0, 0))
        c = {}
        c["desempenho_temporada"] = (
            (1 - e) * ((am - (1 - sm) * pam) - (dv - (1 - sv) * pdv)) + e * elo_termo
            + p["forma_coef"] * (fm[0] + fv[1]) + p["chutes_coef"] * (cm_[0] + cv_[1]),
            (1 - e) * ((av - (1 - sv) * pav) - (dm - (1 - sm) * pdm)) - e * elo_termo
            + p["forma_coef"] * (fv[0] + fm[1]) + p["chutes_coef"] * (cv_[0] + cm_[1]),
        )
        c["anos_anteriores"] = (
            (1 - e) * ((1 - sm) * pam - (1 - sv) * pdv),
            (1 - e) * ((1 - sv) * pav - (1 - sm) * pdm),
        )
        mod, _ = self._modificador_torcida(partida)
        # casa_clube de v positivo = v rende bem mais em casa do que fora → favorece o mandante
        borda = self.H * mod + p["casa_coef_clube"] * (self.casa_clube.get(m, 0.0) + self.casa_clube.get(v, 0.0)) * (mod > 0)
        c["fator_casa"] = (borda / 2, -borda / 2)
        ext_m, ext_v = self._forma_externa(m, data), self._forma_externa(v, data)
        fad_m, fad_v = self._cansaco(m, data), self._cansaco(v, data)
        c["outras_competicoes"] = (
            p["externa_coef"] * (ext_m - ext_v) / 2 - fad_m + 0.5 * fad_v,
            p["externa_coef"] * (ext_v - ext_m) / 2 - fad_v + 0.5 * fad_m,
        )
        atq_m, def_m, _ = self._efeito_desfalques(m, partida)
        atq_v, def_v, _ = self._efeito_desfalques(v, partida)
        c["desfalques"] = (atq_m + def_v, atq_v + def_m)
        mom_m, mom_v = self._momento(m, data), self._momento(v, data)
        c["adversario_recente"] = (-p["adversario_coef"] * mom_v, -p["adversario_coef"] * mom_m)
        ret, _ = self._retrospecto(m, v, data)
        c["retrospecto"] = (p["retrospecto_coef"] * ret / 2, -p["retrospecto_coef"] * ret / 2)
        return {f: [round(x[0], 5), round(x[1], 5)] for f, x in c.items()}

    def confianca(self, partida: dict) -> str:
        m, v = partida["mandante_id"], partida["visitante_id"]
        n = min(self.n_jogos.get(m, 0), self.n_jogos.get(v, 0))
        faltando = [k for k in ("estatisticas", "desfalques", "forma_externa") if not self.ins.capacidades.get(k, True)]
        if n < 4:
            return "baixa"
        if n < 10 or faltando:
            return "média"
        return "alta"

    def lambdas(self, contrib: dict, pesos: dict | None = None) -> tuple[float, float]:
        pesos = pesos or self.pesos_padrao
        lm = self.mu + sum(pesos.get(f, 0) * c[0] for f, c in contrib.items())
        lv = self.mu + sum(pesos.get(f, 0) * c[1] for f, c in contrib.items())
        return math.exp(lm), math.exp(lv)

    def prob_elo(self, partida: dict) -> list[float]:
        """Base de comparação 'só Elo': Poisson com λ derivado só do Elo."""
        d = self.p["elo_beta"] * (self.elo.get(partida["mandante_id"], 1500) - self.elo.get(partida["visitante_id"], 1500)) / 2
        r = resumo_placar(math.exp(self.mu + self.H / 2 + d), math.exp(self.mu - self.H / 2 - d), self.rho, self.p["max_gols"])
        return [round(r["p_mandante"], 4), round(r["p_empate"], 4), round(r["p_visitante"], 4)]

    def prever(self, partida: dict, pesos: dict | None = None) -> dict:
        contrib = self.contribuicoes(partida)
        lm, lv = self.lambdas(contrib, pesos)
        r = resumo_placar(lm, lv, self.rho, self.p["max_gols"])
        return {
            "lambda": [round(lm, 4), round(lv, 4)],
            "probs": [round(r["p_mandante"], 4), round(r["p_empate"], 4), round(r["p_visitante"], 4)],
            "provavel": r["provavel"], "top5": r["top5"], "contrib": contrib,
            "confianca": self.confianca(partida), "base_elo": self.prob_elo(partida),
        }

    # ---------------------------------------------------- saída para o site
    def saida(self, partidas_futuras: list[dict], partidas_encerradas: list[dict]) -> dict:
        p = self.p
        futuras, retro, ausencias, retrospectos = {}, {}, {}, {}
        for x in partidas_futuras:
            futuras[str(x["id"])] = {"c": self.contribuicoes(x), "confianca": self.confianca(x), "base_elo": self.prob_elo(x)}
            aus = {}
            for t in (x["mandante_id"], x["visitante_id"]):
                usados = self._efeito_desfalques(t, x)[2]
                if usados:
                    aus[str(t)] = usados
            if aus:
                ausencias[str(x["id"])] = aus
            chave = "-".join(str(t) for t in sorted((x["mandante_id"], x["visitante_id"])))
            if chave not in retrospectos:
                retrospectos[chave] = self._retrospecto(x["mandante_id"], x["visitante_id"], parse_iso(x["data_utc"]) or self.ins.agora)[1]
        for x in partidas_encerradas:
            retro[str(x["id"])] = {"c": self.contribuicoes(x), "confianca": self.confianca(x), "base_elo": self.prob_elo(x)}
        return {
            "versao": self.versao, "versao_nome": self.cfg.get("versao_nome"),
            "mu": round(self.mu, 5), "H": round(self.H, 5), "rho": round(self.rho, 4), "max_gols": p["max_gols"],
            "fatores": {f: {"rotulo": v["rotulo"], "descricao": v["descricao"], "peso": self.pesos_padrao[f], "ativo": v["ativo"],
                            "percentual": v.get("percentual"), "influencia_ref": v.get("influencia_ref"),
                            "backtestavel": f in BACKTESTAVEIS} for f, v in self.cfg["fatores"].items()},
            "escala_pesos": (self.cfg.get("percentuais") or {}).get("escala"),
            "partidas": futuras, "retrospectivo": retro, "ausencias": ausencias, "retrospectos": retrospectos,
            "times": {str(t): {"elo": round(self.elo.get(t, 1500), 1), "ataque": round(self._forca(t)[0], 4),
                               "defesa": round(self._forca(t)[1], 4), "casa_clube": round(self.casa_clube.get(t, 0.0), 4),
                               "jogos": self.n_jogos.get(t, 0), "encolhimento": round(self._encolhimento(t), 3),
                               "cartoes": self.taxa_cartoes.get(t)} for t in self.times},
            "jogadores": {str(t): js[:12] for t, js in self.jogadores.items()},
            "par_copas": p["copas"],
            "prior_anos": self.prior["anos"],
        }
