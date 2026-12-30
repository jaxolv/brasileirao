from datetime import datetime, timedelta, timezone

from conftest import jogo, times_ficticios
from modelo import Insumos, Modelo
from previsoes import acrescentar_snapshot, atualizar_previsoes
from utils import load_config

AGORA = datetime(2027, 2, 10, 12, tzinfo=timezone.utc)


def cenario(cfg=None):
    times = times_ficticios(4)
    partidas = [jogo(i, 1, 1 + (i % 2) * 2, 2 + (i % 2) * 2, 1, 0) for i in (1, 2)]
    futura = dict(jogo(10, 2, 1, 3, 0, 0), status="agendado", gols_mandante=None, gols_visitante=None,
                  data_utc=(AGORA + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ"))
    partidas.append(futura)
    cfg = cfg or load_config("modelo.json")
    m = Modelo(cfg).ajustar(Insumos(partidas=partidas, historico={}, temporada=2027, agora=AGORA, times=times))
    return partidas, futura, m


def test_primeira_e_ultima_e_congelamento_apos_apito():
    partidas, futura, m = cenario()
    reg = atualizar_previsoes(None, partidas, m, AGORA, [0.45, 0.28, 0.27])
    tipos = sorted(r["tipo"] for r in reg["registros"] if r["partida_id"] == 10)
    assert tipos == ["primeira", "ultima"]
    primeira = next(r for r in reg["registros"] if r["tipo"] == "primeira")
    # nova execução antes do jogo: a primeira não muda, a última é atualizada
    reg = atualizar_previsoes(reg, partidas, m, AGORA + timedelta(hours=5), [0.45, 0.28, 0.27])
    assert next(r for r in reg["registros"] if r["tipo"] == "primeira") == primeira
    ultima_antes = next(r for r in reg["registros"] if r["tipo"] == "ultima")
    # depois do apito: nada é reescrito
    depois = AGORA + timedelta(days=3)
    reg = atualizar_previsoes(reg, partidas, m, depois, [0.45, 0.28, 0.27])
    assert next(r for r in reg["registros"] if r["tipo"] == "ultima")["gerado_em"] == ultima_antes["gerado_em"]
    # jogo encerrado: só o resultado é preenchido
    futura.update(status="encerrado", gols_mandante=2, gols_visitante=1)
    reg = atualizar_previsoes(reg, partidas, m, depois, [0.45, 0.28, 0.27])
    ult = next(r for r in reg["registros"] if r["tipo"] == "ultima")
    assert ult["resultado"]["gols"] == [2, 1] and ult["probs"] == ultima_antes["probs"]
    assert "brier" in ult["resultado"] and "log_loss" in ult["resultado"]


def test_nova_versao_nao_reescreve_antigas():
    partidas, _, m = cenario()
    reg = atualizar_previsoes(None, partidas, m, AGORA, [0.45, 0.28, 0.27])
    cfg = load_config("modelo.json")
    cfg["fatores"]["fator_casa"]["percentual"] = 25
    _, _, m2 = cenario(cfg)
    reg = atualizar_previsoes(reg, partidas, m2, AGORA, [0.45, 0.28, 0.27])
    versoes = {r["versao"] for r in reg["registros"]}
    assert len(versoes) == 2 and len(reg["versoes"]) == 2


def test_snapshot_idempotente():
    hist = {}
    snap = {"rodada": 1, "gerado_em": "x", "chave": "abc", "reconstruido": False, "clubes": {}}
    assert acrescentar_snapshot(hist, snap) is True
    assert acrescentar_snapshot(hist, dict(snap)) is False
    assert acrescentar_snapshot(hist, dict(snap, chave="def", gerado_em="y")) is True


# ------------------------------------------------------------ rodadas passadas

def test_copas_so_entram_na_reconstrucao_a_partir_da_data():
    from competicoes import copas_conhecidas
    comps = {"libertadores": {"status": "definido", "campeao": 1, "vale_desde": "2025-11-29"},
             "copa_do_brasil": {"status": "definido", "campeao": 2},
             "sulamericana": {"status": "indefinido", "participantes": []}}
    assert set(copas_conhecidas(comps, "2025-08-01")) == {"sulamericana"}
    assert set(copas_conhecidas(comps, "2025-11-29")) == {"libertadores", "sulamericana"}


def test_modelo_da_rodada_nao_guarda_foto_contaminada():
    from modelo_rodadas import guardar_rodada, ler_rodadas
    saida = {"partidas": {"9": {}}}
    partidas = [{"id": 1, "rodada": 6, "status": "encerrado", "data_utc": "2027-01-01T00:00:00Z"}]
    dados = ler_rodadas(None, 2027, "real", "x")
    assert not guardar_rodada(dados, saida, partidas, 5, False)          # já há jogo da rodada 6 encerrado
    assert not guardar_rodada(dados, {"partidas": {}}, partidas, 38, False)  # nada por jogar
    assert not guardar_rodada(dados, saida, [], 0, False)                # pré-temporada
    assert dados["rodadas"] == {}
    assert ler_rodadas({**dados, "temporada": 2026}, 2027, "real", "x")["temporada"] == 2027
