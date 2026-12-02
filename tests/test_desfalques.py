from conftest import jogo
from desfalques import calcular_suspensoes


def com_cartoes(p, eventos):
    p["eventos"] = eventos
    p["estatisticas"] = None
    return p


def amarelo(time, jid):
    return {"tipo": "amarelo", "time_id": time, "jogador_id": jid, "jogador": f"J{jid}"}


def test_terceiro_amarelo_suspende_proximo_jogo():
    partidas = [com_cartoes(jogo(i, i, 1, 2, 1, 0), [amarelo(1, 10)]) for i in range(1, 4)]
    s = calcular_suspensoes(partidas)["suspensos"]
    assert s["1"][0]["jogador_id"] == 10 and s["1"][0]["motivo"] == "3º cartão amarelo"


def test_suspensao_cumprida_some():
    partidas = [com_cartoes(jogo(i, i, 1, 2, 1, 0), [amarelo(1, 10)]) for i in range(1, 4)]
    partidas.append(jogo(4, 4, 1, 3, 0, 0))
    assert "1" not in calcular_suspensoes(partidas)["suspensos"]


def test_vermelho_suspende_e_zera_amarelos_do_jogo():
    p = com_cartoes(jogo(1, 1, 1, 2, 0, 0), [amarelo(1, 7), amarelo(1, 7),
                                            {"tipo": "vermelho", "time_id": 1, "jogador_id": 7, "jogador": "J7"}])
    r = calcular_suspensoes([p])
    assert r["suspensos"]["1"][0]["motivo"] == "cartão vermelho"
    assert "1" not in r["pendurados"]
