"""Calibração do modelo em modo walk-forward nas temporadas passadas.

Para cada temporada de teste, prevê cada rodada usando só o que existia
antes dela (resultados das rodadas anteriores + temporadas anteriores) e mede:
- Brier score e log loss das probabilidades de vitória/empate/derrota;
- % de acerto do resultado;
contra duas bases simples: "sempre mandante" (frequências históricas de
mando) e "só Elo".

Depois:
1. escolhe os parâmetros de ajuste (encolhimento e mistura com o Elo) e os pesos dos
   fatores que dá para validar com dados históricos (desempenho na temporada,
   fator casa, anos anteriores e retrospecto) — os demais fatores dependem de
   dados que a API não guarda para o passado e ficam como estão;
2. aprende os pesos do empilhamento P_final = f(P_sim, P_hist), com P_hist
   treinado deixando a temporada de teste de fora (leave-one-season-out);
3. grava os pesos em config/modelo.json (nova versão do modelo) e as métricas
   em data/qualidade_modelo.json (cartão "Qualidade do modelo" do site).

Uso:
  python backtest.py                    # últimas 8 temporadas, ajusta e grava
  python backtest.py --temporadas 12    # mais temporadas (mais lento)
  python backtest.py --sem-ajuste       # só mede, não altera modelo.json
  python backtest.py --sem-stacking     # pula o empilhamento (mais rápido)
  python backtest.py --temporada 2026   # mede/grava para outro ano do painel (padrão: o ano padrão do site)

Lê as temporadas de data/historico/ e grava data/<ano>/qualidade_modelo.json.
"""
from __future__ import annotations

import argparse
import copy
import itertools
import math
import statistics
import sys
import time
from datetime import timedelta

import utils
from historico_temporadas import compactas_para_partidas, ler_historico
from modelo import BACKTESTAVEIS, Insumos, Modelo, percentuais_de, pesos_do_cfg, resumo_placar, versao_modelo
from previsoes import frequencias_mando, metricas
from prob_historica import ALVOS, ajustar_logistica, caracteristicas, prever, treinar
from rodar_api import partidas_ate_rodada
from simulacao import montar_base_simulacao, simular
from utils import STATUS_ENCERRADO, TOTAL_RODADAS, load_config, log, parse_iso, read_json, write_json

GRADE_AJUSTE = {"k_encolhimento": [6, 12, 24], "elo_mistura": [0.4, 0.7]}
GRADE_PESOS = [0.0, 0.5, 0.75, 1.0, 1.25, 1.5]
CHECKPOINTS = [6, 12, 19, 26, 32]


def _times_da_temporada(dados: dict) -> list[dict]:
    return [{"id": int(k), "nome": v} for k, v in dados["times"].items()]


def coletar(historico: dict, temporadas: list[str], cfg: dict) -> list[dict]:
    """Contribuições de cada fator para cada jogo, previstas antes da rodada."""
    linhas = []
    for ano in temporadas:
        anteriores = {a: d for a, d in historico.items() if int(a) < int(ano)}
        partidas = compactas_para_partidas(historico[ano]["partidas"])
        times = _times_da_temporada(historico[ano])
        base_mandante = frequencias_mando(anteriores)
        for r in range(1, TOTAL_RODADAS + 1):
            vista = partidas_ate_rodada(partidas, r - 1)
            da_rodada = [p for p in vista if p["rodada"] == r]
            if not da_rodada:
                continue
            agora = min(parse_iso(p["data_utc"]) for p in da_rodada) - timedelta(hours=6)
            ins = Insumos(partidas=vista, historico=anteriores, temporada=int(ano), agora=agora, times=times,
                          retrospectivo=True, capacidades={})
            modelo = Modelo(cfg).ajustar(ins)
            reais = {p["id"]: p for p in partidas}
            for p in da_rodada:
                real = reais[p["id"]]
                linhas.append({"ano": ano, "rodada": r, "mu": modelo.mu, "rho": modelo.rho, "c": modelo.contribuicoes(p),
                               "elo": modelo.prob_elo(p), "mandante": base_mandante,
                               "gols": [real["gols_mandante"], real["gols_visitante"]]})
    return linhas


def avaliar(linhas: list[dict], pesos: dict, max_gols: int = 10) -> dict:
    soma = {"brier": 0.0, "log_loss": 0.0, "acerto": 0}
    for l in linhas:
        lm = math.exp(l["mu"] + sum(pesos.get(f, 0) * c[0] for f, c in l["c"].items()))
        lv = math.exp(l["mu"] + sum(pesos.get(f, 0) * c[1] for f, c in l["c"].items()))
        r = resumo_placar(lm, lv, l["rho"], max_gols)
        m = metricas([r["p_mandante"], r["p_empate"], r["p_visitante"]], *l["gols"])
        soma["brier"] += m["brier"]
        soma["log_loss"] += m["log_loss"]
        soma["acerto"] += m["acerto_resultado"]
    n = max(len(linhas), 1)
    return {"brier": round(soma["brier"] / n, 4), "log_loss": round(soma["log_loss"] / n, 4),
            "acerto": round(soma["acerto"] / n, 4), "n": len(linhas)}


def avaliar_base(linhas: list[dict], chave: str) -> dict:
    ms = [metricas(l[chave], *l["gols"]) for l in linhas]
    n = max(len(ms), 1)
    return {"brier": round(sum(m["brier"] for m in ms) / n, 4), "log_loss": round(sum(m["log_loss"] for m in ms) / n, 4),
            "acerto": round(sum(m["acerto_resultado"] for m in ms) / n, 4), "n": len(ms)}


def medir_influencia(linhas: list[dict], cfg: dict) -> dict:
    """Efeito médio de cada fator com multiplicador 1: média de |c_mandante − c_visitante|.
    Fatores sem dados no passado mantêm a referência que já está no config."""
    out = {}
    for f, v in cfg["fatores"].items():
        medido = sum(abs(l["c"][f][0] - l["c"][f][1]) for l in linhas) / max(len(linhas), 1)
        out[f] = round(medido, 4) if f in BACKTESTAVEIS and medido > 0 else float(v.get("influencia_ref") or 0.0)
    return out


def otimizar_pesos(linhas: list[dict], pesos: dict) -> tuple[dict, dict]:
    """Busca por coordenadas (duas passadas) só nos fatores validáveis."""
    melhor = dict(pesos)
    melhor_m = avaliar(linhas, melhor)
    for _ in range(2):
        for f in sorted(BACKTESTAVEIS):
            for valor in GRADE_PESOS:
                teste = {**melhor, f: valor}
                m = avaliar(linhas, teste)
                if m["log_loss"] < melhor_m["log_loss"] - 1e-5:
                    melhor, melhor_m = teste, m
    return melhor, melhor_m


def empilhamento(historico: dict, temporadas: list[str], cfg: dict, cfg_vagas: dict, hist_temporadas: dict) -> dict:
    """Aprende P_final = sigmoide(a·logit(P_sim) + b·logit(P_hist) + c) por desfecho."""
    logit = lambda p: math.log(min(max(p, 1e-3), 1 - 1e-3) / (1 - min(max(p, 1e-3), 1 - 1e-3)))
    cfg_hist = {**cfg["historico_prob"], "rodadas_treino_passo": 2}
    X = {a: [] for a in ALVOS}
    Y = {a: [] for a in ALVOS}
    for ano in temporadas:
        if ano not in hist_temporadas.get("temporadas", {}):
            continue
        loso = treinar(hist_temporadas, cfg_hist, excluir=ano)
        if not loso:
            continue
        anteriores = {a: d for a, d in historico.items() if int(a) < int(ano)}
        partidas = compactas_para_partidas(historico[ano]["partidas"])
        times = _times_da_temporada(historico[ano])
        desfecho = hist_temporadas["temporadas"][ano]["desfecho"]
        for r in CHECKPOINTS:
            vista = partidas_ate_rodada(partidas, r)
            datas = [parse_iso(p["data_utc"]) for p in vista if p["status"] == STATUS_ENCERRADO]
            ins = Insumos(partidas=vista, historico=anteriores, temporada=int(ano), agora=max(datas) + timedelta(hours=3),
                          times=times, retrospectivo=True, capacidades={})
            modelo = Modelo(cfg).ajustar(ins)
            base = montar_base_simulacao(vista, times, modelo, cfg_vagas, {})
            jogos = []
            for p in vista:
                if p["status"] != STATUS_ENCERRADO:
                    lm, lv = modelo.lambdas(modelo.contribuicoes(p))
                    jogos.append({"id": p["id"], "m": p["mandante_id"], "v": p["visitante_id"], "lm": lm, "lv": lv})
            sim = simular(base, jogos, cfg_vagas, n=400, semente=r)
            from classificacao import classificar
            tabela = classificar(vista, None, times)
            pts = [l["P"] for l in tabela]
            for l in tabela:
                tid = str(l["time_id"])
                x = caracteristicas(l["P"], l["J"], l["pos"], pts[0], pts[3], pts[15])
                alvos = {"titulo": int(l["time_id"] == desfecho["campeao"]), "top4": int(l["time_id"] in desfecho["g4"]),
                         "rebaixamento": int(l["time_id"] in desfecho["rebaixados"])}
                for a in ALVOS:
                    ph = prever(loso["alvos"][a], x)[0]
                    X[a].append([logit(sim["clubes"][tid][a]), logit(ph)])
                    Y[a].append(alvos[a])
        log.info("Empilhamento: temporada %s pronta", ano)
    saida = {}
    for a in ALVOS:
        if len(Y[a]) < 100 or sum(Y[a]) < 5:
            saida[a] = {"a": 1.0, "b": 0.0, "c": 0.0, "n": len(Y[a]), "motivo": "amostra insuficiente"}
            continue
        mod = ajustar_logistica(X[a], Y[a], lam=0.5)
        # volta da escala padronizada para os coeficientes brutos
        b0, b1, b2 = mod["beta"]
        (m1, m2), (s1, s2) = mod["medias"], mod["desvios"]
        coef = {"a": round(b1 / s1, 4), "b": round(b2 / s2, 4), "c": round(b0 - b1 * m1 / s1 - b2 * m2 / s2, 4)}
        ll = lambda prob: -statistics.mean(math.log(max(p if y else 1 - p, 1e-6)) for p, y in zip(prob, Y[a]))
        sig = lambda z: 1 / (1 + math.exp(-z))
        p_sim = [sig(x[0]) for x in X[a]]
        p_hist = [sig(x[1]) for x in X[a]]
        p_fin = [sig(coef["a"] * x[0] + coef["b"] * x[1] + coef["c"]) for x in X[a]]
        saida[a] = {**coef, "n": len(Y[a]), "eventos": sum(Y[a]),
                    "log_loss": {"simulacao": round(ll(p_sim), 4), "historica": round(ll(p_hist), 4), "combinada": round(ll(p_fin), 4)}}
    return saida


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Backtest walk-forward e calibração do modelo.")
    ap.add_argument("--temporadas", type=int, default=8)
    ap.add_argument("--sem-ajuste", action="store_true")
    ap.add_argument("--sem-stacking", action="store_true")
    ap.add_argument("--temporada", type=int, default=None, help="ano do painel (padrão: o do data/temporadas.json)")
    ap.add_argument("--saida", default=None, help="pasta raiz dos dados (padrão: data/)")
    args = ap.parse_args(argv)
    utils.setup_logging()
    if args.saida:
        utils.set_data_root(args.saida)
    indice = read_json(utils.root_path("temporadas.json"), {}) or {}
    ano = args.temporada or indice.get("padrao")
    if not ano:
        log.error("Nenhuma temporada gerada ainda. Rode antes: python rodar_api.py (ou --demo).")
        return 1
    utils.usar_temporada(ano)
    meta = read_json(utils.data_path("meta.json"), {}) or {}
    historico = {a: d for a, d in ler_historico(meta.get("provedor") or indice.get("provedor") or "").items() if int(a) < int(ano)}
    hist_temporadas = read_json(utils.data_path("historico_temporadas.json"), {}) or {}
    validas = sorted(hist_temporadas.get("temporadas", {}), key=int)
    candidatas = [a for a in validas if sum(1 for b in historico if int(b) < int(a)) >= 3]
    temporadas = candidatas[-args.temporadas:]
    if not temporadas:
        log.error("Sem temporadas suficientes. Rode antes: python rodar_api.py (ou --demo).")
        return 1
    cfg = load_config("modelo.json")
    cfg_vagas = load_config("vagas.json")
    t0 = time.time()
    log.info("Backtest em %d temporadas: %s", len(temporadas), ", ".join(temporadas))

    pesos_atuais = pesos_do_cfg(cfg)
    resultados = []
    combos = list(itertools.product(GRADE_AJUSTE["k_encolhimento"], GRADE_AJUSTE["elo_mistura"]))
    atual_par = (cfg["parametros"]["k_encolhimento"], cfg["parametros"]["elo_mistura"])
    if atual_par not in combos:
        combos.insert(0, atual_par)  # sempre mede também a configuração atual
    for k, mistura in combos:
        cfg_teste = copy.deepcopy(cfg)
        cfg_teste["parametros"].update(k_encolhimento=k, elo_mistura=mistura)
        linhas = coletar(historico, temporadas, cfg_teste)
        pesos, m = otimizar_pesos(linhas, pesos_atuais)
        resultados.append({"k_encolhimento": k, "elo_mistura": mistura, "pesos": pesos, "metricas": m, "linhas": linhas})
        log.info("k=%s mistura Elo=%s → log loss %.4f, Brier %.4f (%.0fs)", k, mistura, m["log_loss"], m["brier"], time.time() - t0)
    atual = next(r for r in resultados if (r["k_encolhimento"], r["elo_mistura"]) == atual_par)
    melhor = min(resultados, key=lambda r: r["metricas"]["log_loss"])
    linhas = melhor["linhas"]
    m_padrao = avaliar(atual["linhas"], pesos_atuais)
    qualidade = {
        "gerado_em": utils.to_utc_iso(utils.now_utc()), "temporadas": temporadas, "n_jogos": len(linhas),
        "provedor": meta.get("provedor"), "modo": meta.get("modo"),
        "modelo_antes": m_padrao, "modelo": melhor["metricas"],
        "elo": avaliar_base(linhas, "elo"), "mandante": avaliar_base(linhas, "mandante"),
        "por_temporada": [{"ano": a, **avaliar([l for l in linhas if l["ano"] == a], melhor["pesos"]),
                           "elo": avaliar_base([l for l in linhas if l["ano"] == a], "elo")["brier"],
                           "mandante": avaliar_base([l for l in linhas if l["ano"] == a], "mandante")["brier"]}
                          for a in temporadas],
        "parametros_escolhidos": {"k_encolhimento": melhor["k_encolhimento"], "elo_mistura": melhor["elo_mistura"]},
        "pesos_escolhidos": melhor["pesos"],
        "fatores_nao_validados": sorted(set(cfg["fatores"]) - BACKTESTAVEIS),
        "aviso": "Previsões são estimativas probabilísticas, não garantias, e não constituem recomendação de apostas.",
    }
    novo = copy.deepcopy(cfg)
    influencia = medir_influencia(linhas, cfg)
    pct, escala = percentuais_de(melhor["pesos"], influencia)
    qualidade["percentuais_escolhidos"] = pct
    if not args.sem_ajuste:
        novo["parametros"].update(qualidade["parametros_escolhidos"])
        for f, v in novo["fatores"].items():
            v.pop("peso", None)
            v["influencia_ref"] = influencia[f]
            if v.get("ativo", True):
                v["percentual"] = pct[f]
        novo.setdefault("percentuais", {})["escala"] = escala
    if not args.sem_stacking:
        hist_cfg = novo
        stack = empilhamento(historico, temporadas, hist_cfg, cfg_vagas, hist_temporadas)
        qualidade["empilhamento"] = stack
        if not args.sem_ajuste:
            for a in ALVOS:
                novo["combinacao"][a] = {k: stack[a][k] for k in ("a", "b", "c")}
            novo["combinacao"]["aprendido_em"] = qualidade["gerado_em"]
    if not args.sem_ajuste and versao_modelo(novo) != versao_modelo(cfg):
        base_nome = cfg.get("versao_nome", "v1").split("-bt")[0]
        novo["versao_nome"] = f"{base_nome}-bt{qualidade['gerado_em'][:10]}"
        write_json(utils.config_path("modelo.json"), novo)
        qualidade["nova_versao"] = versao_modelo(novo)
        log.info("modelo.json atualizado: nova versão %s (%s)", qualidade["nova_versao"], novo["versao_nome"])
    write_json(utils.data_path("qualidade_modelo.json"), qualidade)
    log.info("Modelo: %s | Elo: %s | Mandante: %s", qualidade["modelo"], qualidade["elo"], qualidade["mandante"])
    log.info("Backtest concluído em %.0fs", time.time() - t0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
