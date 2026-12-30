import copy
import random

from vagas import calcular_vagas, donos_das_competicoes

IDS = list(range(1, 21))  # posição = id


def zona_de(res, pos):
    return res["zonas"].get(pos, {}).get("zona")


def faixa(res, zona):
    return sorted(t for t, z in res["zonas"].items() if z["zona"] == zona)


def so_rotas(cfg, ativas):
    cfg = copy.deepcopy(cfg)
    for r in cfg["rotas"]:
        r["ativa"] = r["id"] in ativas
    return cfg


def test_sem_rotas_base(cfg_vagas):
    res = calcular_vagas(IDS, so_rotas(cfg_vagas, []), {})
    assert faixa(res, "lib_grupos") == [1, 2, 3, 4]
    assert faixa(res, "lib_preliminar") == [5, 6]
    assert faixa(res, "sula") == list(range(7, 13))
    assert faixa(res, "rebaixamento") == [17, 18, 19, 20]
    assert res["g_tabela"] == 6


def test_caso1_campeao_libertadores_em_primeiro(cfg_vagas):
    cfg = so_rotas(cfg_vagas, ["lib_campeao"])
    res = calcular_vagas(IDS, cfg, {"lib_campeao": 1})
    assert faixa(res, "lib_grupos") == [1, 2, 3, 4, 5]
    assert faixa(res, "lib_preliminar") == [6, 7]
    assert faixa(res, "sula") == list(range(8, 14))
    assert res["g_tabela"] == 6
    assert res["via_copas"] == 1
    assert res["zonas"][7]["origem"] == "herdada"


def test_caso2_finalistas_cdb_em_2_e_18(cfg_vagas):
    cfg = so_rotas(cfg_vagas, ["cdb_campeao", "cdb_vice"])
    for donos in ({"cdb_campeao": 2, "cdb_vice": 18}, {"cdb_campeao": 18, "cdb_vice": 2}):
        res = calcular_vagas(IDS, cfg, donos)
        lib = faixa(res, "lib_grupos") + faixa(res, "lib_preliminar")
        assert sorted(lib) == list(range(1, 9))
        assert faixa(res, "sula") == list(range(9, 15))
        assert zona_de(res, 18) == "rebaixamento"


def test_caso3_finalistas_em_11_e_18(cfg_vagas):
    cfg = so_rotas(cfg_vagas, ["cdb_campeao", "cdb_vice"])
    for donos in ({"cdb_campeao": 11, "cdb_vice": 18}, {"cdb_campeao": 18, "cdb_vice": 11}):
        res = calcular_vagas(IDS, cfg, donos)
        lib = sorted(faixa(res, "lib_grupos") + faixa(res, "lib_preliminar"))
        assert lib == [1, 2, 3, 4, 5, 6, 7, 11]
        assert faixa(res, "sula") == [8, 9, 10, 12, 13, 14]
        assert res["zonas"][11]["origem"] in ("cdb_campeao", "cdb_vice")
    # campeão em 11 entra na fase de grupos; vice vai à preliminar (o campeão
    # rebaixado não tem vaga de grupos, então o vice não herda)
    res = calcular_vagas(IDS, cfg, {"cdb_campeao": 11, "cdb_vice": 18})
    assert zona_de(res, 11) == "lib_grupos"
    res = calcular_vagas(IDS, cfg, {"cdb_campeao": 18, "cdb_vice": 11})
    assert zona_de(res, 11) == "lib_preliminar"


def test_dono_com_duas_rotas_ocupa_uma_vaga(cfg_vagas):
    # as classificações não se acumulam: a segunda rota do mesmo clube não abre outra vaga
    cfg = so_rotas(cfg_vagas, ["lib_campeao", "cdb_campeao"])
    res = calcular_vagas(IDS, cfg, {"lib_campeao": 10, "cdb_campeao": 10})
    lib = sorted(faixa(res, "lib_grupos") + faixa(res, "lib_preliminar"))
    assert lib == [1, 2, 3, 4, 5, 6, 10]
    assert res["lib_total"] == 7


def test_estrangeiro_nao_gera_vaga_e_serie_b_ocupa(cfg_vagas):
    cfg = so_rotas(cfg_vagas, ["lib_campeao", "cdb_campeao"])
    res = calcular_vagas(IDS, cfg, {"lib_campeao": "EXT", "cdb_campeao": "BR:Clube da Série B"})
    lib = sorted(faixa(res, "lib_grupos") + faixa(res, "lib_preliminar"))
    assert lib == [1, 2, 3, 4, 5, 6]
    assert res["lib_total"] == 7


def test_rota_indefinida_marca_pode_mudar(cfg_vagas):
    cfg = so_rotas(cfg_vagas, ["cdb_campeao"])
    res = calcular_vagas(IDS, cfg, {"cdb_campeao": None})
    lib = sorted(faixa(res, "lib_grupos") + faixa(res, "lib_preliminar"))
    assert lib == [1, 2, 3, 4, 5, 6]
    assert res["zonas"][7]["pode_mudar"] is True
    assert res["zonas"][1]["pode_mudar"] is False


def test_vice_herda_grupos_quando_ativo(cfg_vagas):
    cfg = so_rotas(cfg_vagas, ["cdb_campeao", "cdb_vice"])
    for r in cfg["rotas"]:
        if r["id"] == "cdb_vice":
            r["herda_ativo"] = True
    res = calcular_vagas(IDS, cfg, {"cdb_campeao": 2, "cdb_vice": 12})
    assert zona_de(res, 12) == "lib_grupos"


def test_propriedades_aleatorias(cfg_vagas):
    rnd = random.Random(42)
    rotas = [r["id"] for r in cfg_vagas["rotas"]]
    for _ in range(500):
        ativas = [r for r in rotas if rnd.random() < 0.6]
        cfg = so_rotas(cfg_vagas, ativas)
        donos = {r: rnd.randint(1, 20) for r in ativas}
        res = calcular_vagas(IDS, cfg, donos)
        lib = faixa(res, "lib_grupos") + faixa(res, "lib_preliminar")
        assert len(lib) == min(6 + len(set(donos.values())), 8)
        assert faixa(res, "rebaixamento") == [17, 18, 19, 20]
        assert len(faixa(res, "sula")) == 6
        # nenhum clube em duas zonas: dicionário garante; confere que zonas não se sobrepõem
        todos = lib + faixa(res, "sula") + faixa(res, "rebaixamento")
        assert len(todos) == len(set(todos))


def test_finalistas_cdb_ja_classificados_antes_da_final(cfg_vagas):
    cfg = so_rotas(cfg_vagas, ["lib_campeao", "cdb_campeao", "cdb_vice"])
    comps = {
        "libertadores": {"status": "definido", "campeao": 2, "vice": "EXT"},
        "copa_do_brasil": {"status": "final", "finalistas": [2, 15]},
    }
    for finalistas in ([2, 15], [15, 2]):
        comps["copa_do_brasil"]["finalistas"] = finalistas
        donos = donos_das_competicoes(cfg, comps)
        # o finalista que já tem vaga de grupos fica como campeão provisório
        assert donos == {"lib_campeao": 2, "cdb_campeao": 2, "cdb_vice": 15}
    res = calcular_vagas(IDS, cfg, donos)
    # o finalista em 15º herda a vaga direta: o campeão (2) já tem vaga de grupos
    assert zona_de(res, 15) == "lib_grupos"
    assert res["zonas"][15]["origem"] == "cdb_vice"
    assert res["zonas"][2]["origem"] == "lib_campeao"
    assert not res["rotas_indefinidas"]


def test_cenario_2026_palmeiras_e_gremio(cfg_vagas):
    """Palmeiras (2º) campeão da Libertadores e finalista da Copa do Brasil com o
    Grêmio (15º): G5 na fase de grupos + Palmeiras e Grêmio; 6º e 7º na pré."""
    cfg = so_rotas(cfg_vagas, ["lib_campeao", "cdb_campeao", "cdb_vice"])
    esperado_grupos = [1, 2, 3, 4, 5, 15]
    esperado_pre = [6, 7]
    cenarios = [
        {"cdb_campeao": 2, "cdb_vice": 15},   # Palmeiras campeão: Grêmio herda a vaga direta
        {"cdb_campeao": 15, "cdb_vice": 2},   # Grêmio campeão
    ]
    for cdb in cenarios:
        res = calcular_vagas(IDS, cfg, {"lib_campeao": 2, **cdb})
        assert faixa(res, "lib_grupos") == esperado_grupos
        assert faixa(res, "lib_preliminar") == esperado_pre
        assert res["lib_total"] == 8
        assert res["cortes"]["lib_tabela"] == 7
        assert res["zonas"][5]["origem"] == "tabela"


def test_maximo_de_oito_clubes(cfg_vagas):
    cfg = so_rotas(cfg_vagas, ["lib_campeao", "cdb_campeao", "cdb_vice"])
    res = calcular_vagas(IDS, cfg, {"lib_campeao": 10, "cdb_campeao": 11, "cdb_vice": 12})
    lib = sorted(faixa(res, "lib_grupos") + faixa(res, "lib_preliminar"))
    assert res["lib_total"] == 8
    assert lib == [1, 2, 3, 4, 5, 10, 11, 12]


def test_vice_herda_grupos_quando_campeao_tem_titulo_da_libertadores(cfg_vagas):
    cfg = so_rotas(cfg_vagas, ["lib_campeao", "cdb_campeao", "cdb_vice"])
    res = calcular_vagas(IDS, cfg, {"lib_campeao": 9, "cdb_campeao": 9, "cdb_vice": 12})
    assert zona_de(res, 12) == "lib_grupos"
    sem = calcular_vagas(IDS, cfg, {"lib_campeao": 3, "cdb_campeao": 9, "cdb_vice": 12})
    assert zona_de(sem, 12) == "lib_preliminar"


def test_finalistas_ignorados_se_fases_diferentes(cfg_vagas):
    cfg = so_rotas(cfg_vagas, ["cdb_campeao", "cdb_vice"])
    for r in cfg["rotas"]:
        if r["id"] == "cdb_vice":
            r["fase"] = "preliminar"
    donos = donos_das_competicoes(cfg, {"copa_do_brasil": {"status": "final", "finalistas": [2, 15]}})
    assert donos == {"cdb_campeao": None, "cdb_vice": None}


def test_override_de_copa_respeita_temporada():
    from competicoes import aplicar_overrides
    ov = {"competicoes_externas": {"copa_do_brasil": {"temporada": 2026, "status": "final", "finalistas": [1, 2]}}}
    assert aplicar_overrides({}, ov, 2026)["copa_do_brasil"]["finalistas"] == [1, 2]
    assert "copa_do_brasil" not in aplicar_overrides({}, ov, 2027)


def test_override_por_ano_substitui_o_que_veio_da_fonte():
    from competicoes import aplicar_overrides
    ov = {"competicoes_externas": {"2024": {"libertadores": {"status": "definido", "campeao": 7, "vice": "EXT"}}}}
    antigo = {"libertadores": {"status": "definido", "campeao": 1769, "situacao": {"1769": "campeão"}}}
    out = aplicar_overrides(antigo, ov, 2024)["libertadores"]
    assert out["campeao"] == 7 and out["situacao"] == {} and out["fonte"].startswith("manual")
    assert aplicar_overrides({}, ov, 2023) == {}


def test_regras_da_temporada_desliga_vice_da_copa_do_brasil(cfg_vagas):
    from vagas import regras_da_temporada
    cfg = copy.deepcopy(cfg_vagas)
    cfg["por_temporada"] = {"2024": {"rotas": {"cdb_vice": {"ativa": False}}, "libertadores": {"max_clubes": 9}}}
    r24 = regras_da_temporada(cfg, 2024)
    assert not next(r for r in r24["rotas"] if r["id"] == "cdb_vice")["ativa"]
    assert r24["libertadores"]["max_clubes"] == 9
    assert r24["libertadores"]["grupos_tabela"] == cfg["libertadores"]["grupos_tabela"]
    assert regras_da_temporada(cfg, 2026) is cfg
    assert next(r for r in cfg["rotas"] if r["id"] == "cdb_vice")["ativa"] == cfg_vagas["rotas"][2]["ativa"]  # não altera o original
    # só o campeão da Copa do Brasil ganha vaga: o vice fica pela tabela
    donos = donos_das_competicoes(r24, {"copa_do_brasil": {"status": "definido", "campeao": 15, "vice": 16}})
    assert "cdb_vice" not in donos
    res = calcular_vagas(IDS, r24, donos)
    assert zona_de(res, 15) == "lib_grupos" and zona_de(res, 16) != "lib_grupos"


def test_acumula_rotas_clube_com_dois_titulos_abre_duas_vagas(cfg_vagas):
    # 2022: o Flamengo (5º) ganhou Libertadores e Copa do Brasil; o 8º foi à pré-Libertadores
    cfg = so_rotas(cfg_vagas, {"lib_campeao", "cdb_campeao"})
    donos = {"lib_campeao": 5, "cdb_campeao": 5}
    atual = calcular_vagas(IDS, cfg, donos)
    assert atual["lib_total"] == 7 and zona_de(atual, 8) == "sula"
    cfg["libertadores"]["acumula_rotas"] = True
    antiga = calcular_vagas(IDS, cfg, donos)
    assert antiga["lib_total"] == 8
    assert faixa(antiga, "lib_grupos") == [1, 2, 3, 4, 5, 6]
    assert faixa(antiga, "lib_preliminar") == [7, 8]
