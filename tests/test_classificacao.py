from classificacao import classificar
from conftest import jogo, times_ficticios

T = times_ficticios(6)


def ordem(linhas):
    return [l["time_id"] for l in linhas]


def por_id(linhas):
    return {l["time_id"]: l for l in linhas}


def test_pontuacao_basica():
    linhas = classificar([jogo(1, 1, 1, 2, 2, 0), jogo(2, 1, 3, 4, 1, 1)], times=T[:4])
    t = por_id(linhas)
    assert t[1]["P"] == 3 and t[2]["P"] == 0 and t[3]["P"] == 1
    assert ordem(linhas)[0] == 1 and ordem(linhas)[-1] == 2


def test_desempate_por_vitorias():
    # 1: V + D + E... monta 4 pts com 1V1E vs 4 pts com 0V4E não cabe; usa 1V0E3D? simplifica:
    # Clube 1: 2V (6 pts) em 3 jogos; Clube 2: 1V3E (6 pts) em 4 jogos
    partidas = [
        jogo(1, 1, 1, 5, 1, 0), jogo(2, 2, 1, 6, 1, 0), jogo(3, 3, 1, 3, 0, 5),
        jogo(4, 1, 2, 3, 1, 0), jogo(5, 2, 2, 4, 0, 0), jogo(6, 3, 2, 5, 0, 0), jogo(7, 4, 2, 6, 0, 0),
    ]
    t = por_id(classificar(partidas, times=T))
    assert t[1]["P"] == t[2]["P"] == 6
    assert t[1]["pos"] < t[2]["pos"]
    assert t[1]["criterio"] == "vitorias"


def test_desempate_por_saldo():
    partidas = [jogo(1, 1, 1, 3, 3, 0), jogo(2, 1, 2, 4, 1, 0)]
    t = por_id(classificar(partidas, times=T[:4]))
    assert t[1]["pos"] == 1 and t[2]["pos"] == 2
    assert t[2]["criterio"] == "saldo"


def test_desempate_por_gols_marcados():
    partidas = [jogo(1, 1, 1, 3, 3, 2), jogo(2, 1, 2, 4, 2, 1)]
    t = por_id(classificar(partidas, times=T[:4]))
    assert t[1]["SG"] == t[2]["SG"] == 1
    assert t[1]["pos"] < t[2]["pos"]
    assert t[1]["criterio"] == "gols_pro"


def test_confronto_direto_entre_dois():
    # 1 e 2 empatam em P, V, SG e GP; 2 venceu o confronto direto
    partidas = [
        jogo(1, 1, 1, 2, 0, 1),   # 2 vence 1
        jogo(2, 2, 1, 3, 1, 0),   # 1 vence 3
        jogo(3, 3, 2, 4, 0, 1),   # 2 perde de 4
        jogo(4, 4, 1, 5, 1, 1), jogo(5, 4, 2, 6, 1, 1),
    ]
    t = por_id(classificar(partidas, times=T))
    a, b = t[1], t[2]
    assert (a["P"], a["V"], a["SG"], a["GP"]) == (b["P"], b["V"], b["SG"], b["GP"])
    assert b["pos"] < a["pos"]
    assert b["criterio"] == "confronto_direto"


def test_confronto_direto_ignorado_com_tres():
    # 1, 2 e 3 vencem uma vez cada entre si (1-0): empate triplo em P, V, SG, GP.
    # O confronto direto não vale; decide cartões (3 tem menos vermelhos).
    partidas = [
        jogo(1, 1, 1, 2, 1, 0, cartoes=(0, 1, 0, 1)),
        jogo(2, 2, 2, 3, 1, 0, cartoes=(0, 0, 0, 0)),
        jogo(3, 3, 3, 1, 1, 0, cartoes=(0, 0, 0, 0)),
    ]
    linhas = classificar(partidas, times=T[:3])
    t = por_id(linhas)
    assert t[3]["pos"] == 1  # 0 vermelhos
    assert t[3]["criterio"] == "vermelhos"
    # 1 e 2 seguem empatados até nos cartões → sorteio, mesmo que 1 tenha
    # vencido 2 no confronto direto (critério não vale com 3 empatados)
    assert ordem(linhas)[1:] == [1, 2]
    assert t[1]["sorteio"] and t[2]["sorteio"]


def test_desempate_por_cartoes():
    partidas = [
        jogo(1, 1, 1, 3, 1, 0, cartoes=(3, 0, 0, 0)),
        jogo(2, 1, 2, 4, 1, 0, cartoes=(1, 0, 0, 0)),
    ]
    t = por_id(classificar(partidas, times=T[:4]))
    assert t[2]["pos"] < t[1]["pos"]
    assert t[1]["criterio"] == "amarelos"

    partidas = [
        jogo(1, 1, 1, 3, 1, 0, cartoes=(0, 0, 0, 0)),
        jogo(2, 1, 2, 4, 1, 0, cartoes=(0, 1, 0, 0)),
    ]
    t = por_id(classificar(partidas, times=T[:4]))
    assert t[1]["pos"] < t[2]["pos"] and t[2]["criterio"] == "vermelhos"


def test_empate_total_sorteio():
    partidas = [jogo(1, 1, 2, 3, 1, 0), jogo(2, 1, 1, 4, 1, 0)]
    linhas = classificar(partidas, times=T[:4])
    t = por_id(linhas)
    assert ordem(linhas)[:2] == [1, 2]   # ordem alfabética provisória
    assert t[1]["sorteio"] and t[2]["sorteio"] and t[1]["criterio"] == "sorteio"


def test_recorte_turno_e_mando():
    partidas = [jogo(1, 1, 1, 2, 2, 0), jogo(2, 20, 2, 1, 3, 0)]
    t1 = por_id(classificar(partidas, {"rodada_max": 19}, times=T[:2]))
    t2 = por_id(classificar(partidas, {"rodada_min": 20}, times=T[:2]))
    assert t1[1]["P"] == 3 and t2[2]["P"] == 3
    casa = por_id(classificar(partidas, {"mando": "mandante"}, times=T[:2]))
    assert casa[1]["J"] == 1 and casa[1]["P"] == 3 and casa[2]["P"] == 3


def test_confronto_direto_apenas_no_recorte():
    # No geral, 1 e 2 empatam e 2 vence o confronto direto no 2º turno.
    # No recorte do 1º turno o confronto direto entre eles não existe → cartões.
    partidas = [
        jogo(1, 1, 1, 3, 1, 0, cartoes=(0, 0, 0, 0)),
        jogo(2, 1, 2, 4, 1, 0, cartoes=(2, 0, 0, 0)),
        jogo(3, 20, 1, 2, 0, 1),
    ]
    t = por_id(classificar(partidas, {"rodada_max": 19}, times=T[:4]))
    assert t[1]["pos"] < t[2]["pos"] and t[2]["criterio"] == "amarelos"


def test_ultimos_e_aproveitamento():
    partidas = [jogo(i, i, 1, 2, 1, 0) for i in range(1, 7)]
    t = por_id(classificar(partidas, times=T[:2]))
    assert t[1]["ultimos"] == ["V"] * 5 and t[1]["aproveitamento"] == 100.0


def test_cartoes_pelos_eventos_quando_sem_estatisticas():
    p = jogo(1, 1, 1, 2, 1, 1)
    p["estatisticas"] = None
    p["eventos"] = [{"tipo": "amarelo", "time_id": 1}, {"tipo": "vermelho", "time_id": 2}]
    t = por_id(classificar([p], times=T[:2]))
    assert t[1]["CA"] == 1 and t[2]["CV"] == 1 and t[1]["pos"] == 1
