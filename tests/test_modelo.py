import math
from datetime import datetime, timezone

from conftest import jogo, times_ficticios
from modelo import (Insumos, Modelo, ajustar_poisson, matriz_placar, multiplicadores, percentuais_de, pesos_do_cfg,
                    resumo_placar, versao_modelo)
from utils import load_config


def test_matriz_placar_soma_um_e_dixon_coles():
    M = matriz_placar(1.4, 1.1, -0.1)
    assert abs(sum(map(sum, M)) - 1) < 1e-9
    sem = matriz_placar(1.4, 1.1, 0.0)
    assert M[0][0] > sem[0][0]  # ρ negativo aumenta 0-0 (correção para placares baixos)


def test_resumo_coerente():
    r = resumo_placar(2.0, 0.6, -0.05)
    assert r["p_mandante"] > r["p_visitante"]
    assert abs(r["p_mandante"] + r["p_empate"] + r["p_visitante"] - 1) < 1e-9
    assert len(r["top5"]) == 5


def test_ajuste_poisson_recupera_forca_relativa():
    jogos = []
    for _ in range(10):
        jogos += [(1, 2, 3, 0, 1.0), (2, 1, 0, 2, 1.0), (1, 3, 2, 1, 1.0), (3, 2, 1, 1, 1.0), (2, 3, 0, 1, 1.0), (3, 1, 0, 2, 1.0)]
    fit = ajustar_poisson(jogos)
    assert fit["a"][1] > fit["a"][3] > fit["a"][2]
    assert fit["d"][1] > fit["d"][2]


def test_prior_domina_sem_jogos_e_encolhimento():
    fit = ajustar_poisson([(1, 2, 5, 0, 1.0)], prior={"a": {1: 0.0, 2: 0.0}, "d": {1: 0.0, 2: 0.0}}, k_prior=50)
    assert abs(fit["a"][1]) < 0.15  # um jogo não arrasta a força para longe do prior


def test_modelo_explica_lambda_por_fatores():
    times = times_ficticios(4)
    partidas = [jogo(i, i, 1 + i % 4, 1 + (i + 1) % 4, i % 3, (i + 1) % 2) for i in range(1, 13)]
    futura = dict(jogo(99, 13, 1, 2, 0, 0), status="agendado", gols_mandante=None, gols_visitante=None,
                  data_utc="2027-03-01T20:00:00Z")
    partidas.append(futura)
    cfg = load_config("modelo.json")
    ins = Insumos(partidas=partidas, historico={}, temporada=2027, agora=datetime(2027, 2, 15, tzinfo=timezone.utc), times=times)
    m = Modelo(cfg).ajustar(ins)
    prev = m.prever(futura)
    lm = math.exp(m.mu + sum(m.pesos_padrao[f] * c[0] for f, c in prev["contrib"].items()))
    assert abs(lm - prev["lambda"][0]) < 1e-3
    assert abs(sum(prev["probs"]) - 1) < 1e-3
    assert prev["confianca"] in ("baixa", "média", "alta")


def test_versao_muda_com_pesos_e_nao_com_textos():
    cfg = load_config("modelo.json")
    v1 = versao_modelo(cfg)
    cfg["fatores"]["fator_casa"]["descricao"] = "outro texto"
    assert versao_modelo(cfg) == v1
    cfg["fatores"]["fator_casa"]["percentual"] = 30
    assert versao_modelo(cfg) != v1


def test_percentual_e_a_fatia_do_efeito_total():
    influencia = {"a": 0.2, "b": 0.05, "c": 0.01}
    m = multiplicadores({"a": 50, "b": 30, "c": 20}, {}, influencia, 0.5)
    efeito = {f: m[f] * influencia[f] for f in m}
    total = sum(efeito.values())
    assert abs(total - 0.5) < 0.01  # a escala total é preservada
    assert abs(efeito["a"] / total - 0.50) < 0.01 and abs(efeito["c"] / total - 0.20) < 0.01


def test_percentuais_normalizados_e_desligado_redistribui():
    influencia = {"a": 0.2, "b": 0.1}
    assert multiplicadores({"a": 2, "b": 2}, {}, influencia, 0.3) == multiplicadores({"a": 50, "b": 50}, {}, influencia, 0.3)
    m = multiplicadores({"a": 50, "b": 50}, {"b": False}, influencia, 0.3)
    assert m["b"] == 0.0 and m["a"] == 1.5  # 100% do efeito vai para o fator ligado


def test_percentuais_de_e_o_inverso():
    influencia = {"a": 0.22, "b": 0.34, "c": 0.006}
    mult = {"a": 1.0, "b": 0.8, "c": 0.5}
    pct, escala = percentuais_de(mult, influencia)
    assert abs(sum(pct.values()) - 100) < 0.05
    assert multiplicadores(pct, {}, influencia, escala) == mult


def test_config_em_percentuais_reproduz_os_multiplicadores():
    cfg = load_config("modelo.json")
    assert abs(sum(v["percentual"] for v in cfg["fatores"].values() if v["ativo"]) - 100) < 0.05
    antigo = {"fatores": {f: {"ativo": v["ativo"], "peso": pesos_do_cfg(cfg)[f]} for f, v in cfg["fatores"].items()},
              "parametros": cfg["parametros"], "combinacao": cfg["combinacao"]}
    assert versao_modelo(antigo) == versao_modelo(cfg)  # formato antigo com os mesmos multiplicadores = mesma versão
