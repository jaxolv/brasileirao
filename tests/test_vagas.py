import copy
import random

from vagas import calcular_vagas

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
    assert res["g_tabela"] == 7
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
    # campeão em 11 entra na fase de grupos
    res = calcular_vagas(IDS, cfg, {"cdb_campeao": 11, "cdb_vice": 18})
    assert zona_de(res, 11) == "lib_grupos"
    res = calcular_vagas(IDS, cfg, {"cdb_campeao": 18, "cdb_vice": 11})
    assert zona_de(res, 11) == "lib_preliminar"


def test_dono_com_duas_rotas_ocupa_uma_vaga(cfg_vagas):
    cfg = so_rotas(cfg_vagas, ["lib_campeao", "cdb_campeao"])
    res = calcular_vagas(IDS, cfg, {"lib_campeao": 10, "cdb_campeao": 10})
    lib = sorted(faixa(res, "lib_grupos") + faixa(res, "lib_preliminar"))
    assert lib == [1, 2, 3, 4, 5, 6, 7, 10]
    assert res["lib_total"] == 8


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
        assert len(lib) == 6 + len(ativas)
        assert faixa(res, "rebaixamento") == [17, 18, 19, 20]
        assert len(faixa(res, "sula")) == 6
        # nenhum clube em duas zonas: dicionário garante; confere que zonas não se sobrepõem
        todos = lib + faixa(res, "sula") + faixa(res, "rebaixamento")
        assert len(todos) == len(set(todos))
