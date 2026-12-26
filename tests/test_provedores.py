"""Provedor FlashScore com um banco SQLite de teste (mesmas tabelas do coletor)
e o estado das copas."""
import sqlite3

import pytest

from competicoes import estado_copa
from providers.base import Cache, ErroProvedor
from providers.flashscore import FlashscoreProvider, id_extra, id_num
from utils import load_config

ESQUEMA = """
CREATE TABLE jogos (id TEXT PRIMARY KEY, ano INTEGER, ordem INTEGER, rodada INTEGER, data TEXT, data_iso TEXT, hora TEXT,
    mandante TEXT, visitante TEXT, id_mandante TEXT, id_visitante TEXT, placar_mandante INTEGER, placar_visitante INTEGER,
    status TEXT, importado_em TEXT);
CREATE TABLE estatisticas (id_jogo TEXT, ordem INTEGER, periodo TEXT, setor TEXT, estatistica TEXT,
    valor_mandante NUMERIC, valor_visitante NUMERIC);
CREATE TABLE eventos (id_jogo TEXT, ordem INTEGER, minuto_num INTEGER, acrescimo INTEGER, tipo TEXT, lado TEXT,
    jogador TEXT, jogador_id TEXT, jogador_secundario TEXT, jogador_secundario_id TEXT);
CREATE TABLE escalacoes (id_jogo TEXT, ordem INTEGER, lado TEXT, jogador TEXT, jogador_id TEXT, situacao TEXT,
    goleiro INTEGER, entrou_min TEXT, saiu_min TEXT, jogou INTEGER, motivo_ausencia TEXT, gols INTEGER);
CREATE TABLE jogadores (id_jogo TEXT, ordem INTEGER, jogador_id TEXT, posicao TEXT);
CREATE VIEW v_times AS
SELECT ano, time_id, MAX(nome) AS nome FROM (
    SELECT ano, id_mandante AS time_id, mandante AS nome FROM jogos
    UNION ALL SELECT ano, id_visitante, visitante FROM jogos) GROUP BY ano, time_id;
"""
INSERIR_JOGO = "INSERT INTO jogos VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"


def criar_banco(caminho):
    con = sqlite3.connect(caminho)
    con.executescript(ESQUEMA)
    con.executemany(INSERIR_JOGO, [
        ("jogo0001", 2026, 1, 1, "28/01/2026", "2026-01-28", "19:00", "Alfa", "Beta", "timeAAAA", "timeBBBB", 2, 1, "Encerrado", "x"),
        ("jogo0002", 2026, 2, 1, "29/01/2026", "2026-01-29", "21:30", "Gama", "Delta", "timeCCCC", "timeDDDD", 0, 0, "Encerrado", "x"),
    ])
    con.executemany("INSERT INTO estatisticas VALUES (?,?,?,?,?,?,?)", [
        ("jogo0001", 1, "Jogo", "Destaques", "Posse de bola", 58, 42),
        ("jogo0001", 2, "Jogo", "Destaques", "Total de finalizações", 14, 9),
        ("jogo0001", 3, "Jogo", "Finalizações", "Total de finalizações", 99, 99),   # repetida: vale a primeira
        ("jogo0001", 4, "1º Tempo", "Destaques", "Posse de bola", 60, 40),          # período ignorado
        ("jogo0001", 5, "Jogo", "Destaques", "Cartões amarelos", 1, 3),
    ])
    con.executemany("INSERT INTO eventos VALUES (?,?,?,?,?,?,?,?,?,?)", [
        ("jogo0001", 1, 10, 0, "gol", "mandante", "Fulano", "jogFulan", "Ciclano", "jogCicla"),
        ("jogo0001", 2, 45, 2, "cartão vermelho (2º amarelo)", "visitante", "Beltrano", "jogBeltr", "", ""),
        ("jogo0001", 3, 60, 0, "gol contra", "mandante", "Beltrano", "jogBeltr", "", ""),
        ("jogo0001", 4, 80, 0, "gol de pênalti", "visitante", "Zé", "jogZeeee", "", ""),
        ("jogo0001", 5, 85, 0, "pênalti perdido", "visitante", "Zé", "jogZeeee", "", ""),
        ("jogo0001", 6, 88, 0, "substituição", "mandante", "Novo", "jogNovoo", "Fulano", "jogFulan"),
    ])
    con.executemany("INSERT INTO escalacoes VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", [
        ("jogo0001", 1, "mandante", "Goleirão", "jogGolei", "titular", 1, "", "", 1, "", 0),
        ("jogo0001", 2, "mandante", "Fulano", "jogFulan", "titular", 0, "", "88'", 1, "", 1),
        ("jogo0001", 3, "mandante", "Novo", "jogNovoo", "reserva", 0, "88'", "", 1, "", 0),
        ("jogo0001", 4, "mandante", "Banco", "jogBanco", "reserva", 0, "", "", 0, "", 0),
        ("jogo0001", 5, "mandante", "Ciclano", "jogCicla", "titular", 0, "", "", 1, "", 0),
        ("jogo0001", 6, "visitante", "Machucado", "jogMachu", "indisponível", 0, "", "", 0, "Lesão no joelho", 0),
        ("jogo0001", 7, "visitante", "Suspenso", "jogSuspe", "indisponível", 0, "", "", 0, "Cartões amarelos", 0),
    ])
    con.execute("INSERT INTO jogadores VALUES ('jogo0001', 1, 'jogFulan', 'Atacante')")
    con.commit()
    con.close()
    return caminho


def novo_provedor(tmp_path, banco, ano=2026):
    return FlashscoreProvider(ano, Cache("flashscore", base=tmp_path), load_config("provedor.json"), banco=str(banco))


@pytest.fixture
def banco(tmp_path):
    return criar_banco(tmp_path / "brasileirao.db")


def test_id_num_e_fixo_unico_e_seguro_para_javascript():
    assert id_num("hMn9FTbH") == id_num("hMn9FTbH") != id_num("hMn9FTbh")
    assert id_num("zzzzzzzz") < 2 ** 53 and id_extra("Novorizontino") < 2 ** 53
    assert id_extra("Novorizontino") > id_num("zzzzzzzz") and id_num("") is None


def test_partidas_estatisticas_eventos_e_jogadores(tmp_path, banco):
    partidas, jogadores = novo_provedor(tmp_path, banco).partidas([], forcar=True)
    j = {x.get("flashscore_id"): x for x in partidas}["jogo0001"]
    assert j["id"] == id_num("jogo0001") and j["status"] == "encerrado" and j["detalhado"]
    assert j["mandante_id"] == id_num("timeAAAA") and (j["gols_mandante"], j["gols_visitante"]) == (2, 1)
    assert j["data"] == "28/01/2026 19:00" and j["data_utc"] == "2026-01-28T22:00:00Z"   # Brasília → UTC
    est = j["estatisticas"]
    assert est["mandante"]["posse"] == 58 and est["mandante"]["chutes"] == 14     # primeira ocorrência, período Jogo
    assert est["visitante"]["amarelos"] == 3 and est["visitante"]["vermelhos"] == 1  # vermelho contado pelos eventos
    tipos = [(e["tipo"], e["minuto"], e["detalhe"], e["time_id"]) for e in j["eventos"]]
    assert tipos == [("gol", 10, "normal", id_num("timeAAAA")), ("vermelho", 47, "2º amarelo", id_num("timeBBBB")),
                     ("gol", 60, "contra", id_num("timeAAAA")), ("gol", 80, "pênalti", id_num("timeBBBB"))]
    assert j["eventos"][0]["assistencia_id"] == id_num("jogCicla") and j["eventos"][2]["assistencia"] is None
    linhas = {l["nome"]: l for l in jogadores[j["id"]]}
    assert "Banco" not in linhas                                         # não entrou em campo
    assert linhas["Goleirão"]["posicao"] == "G" and linhas["Goleirão"]["minutos"] == 90
    assert linhas["Fulano"]["minutos"] == 88 and linhas["Fulano"]["gols"] == 1 and linhas["Fulano"]["posicao"] == "F"
    assert linhas["Novo"]["minutos"] == 2 and not linhas["Novo"]["titular"]
    assert linhas["Ciclano"]["assistencias"] == 1


def test_poucos_clubes_nao_inventa_jogos(tmp_path, banco):
    partidas, _ = novo_provedor(tmp_path, banco).partidas([])
    assert len(partidas) == 2


def test_temporada_em_andamento_completa_os_jogos_que_faltam(tmp_path):
    clubes = [f"clube{c:03d}" for c in range(20)]
    jogos = [(f"r1j{k:05d}", 2026, 1 + k, 1, "01/02/2026", "2026-02-01", "16:00", clubes[2 * k], clubes[2 * k + 1],
              clubes[2 * k], clubes[2 * k + 1], 1, 0, "Encerrado", "x") for k in range(10)]
    caminho = tmp_path / "b.db"
    con = sqlite3.connect(caminho)
    con.executescript(ESQUEMA)
    con.executemany(INSERIR_JOGO, jogos)
    con.commit()
    con.close()
    p = novo_provedor(tmp_path, caminho)
    partidas, _ = p.partidas([])
    futuras = [x for x in partidas if x["status"] == "agendado"]
    assert len(partidas) == 380 and len(futuras) == 370 and all(x["provisoria"] for x in futuras)
    assert min(x["rodada"] for x in futuras) == 2 and p.avisos
    por_rodada = {}
    for x in futuras:   # ninguém joga duas vezes na mesma rodada
        por_rodada.setdefault(x["rodada"], []).extend([x["mandante_id"], x["visitante_id"]])
    assert all(len(v) == len(set(v)) for v in por_rodada.values())
    assert len({(x["mandante_id"], x["visitante_id"]) for x in partidas}) == 380
    assert len({x["id"] for x in partidas}) == 380


def test_times_desfalques_historico_e_validacao(tmp_path, banco):
    p = novo_provedor(tmp_path, banco)
    assert p.validar_temporada()["jogos_no_banco"] == 2
    nomes = {t["nome"]: t for t in p.times()}
    assert set(nomes) == {"Alfa", "Beta", "Gama", "Delta"} and nomes["Alfa"]["flashscore_id"] == "timeAAAA"
    les = p.lesionados()
    assert [(l["nome"], l["motivo"]) for l in les] == [("Machucado", "Lesão no joelho")]   # suspenso fica de fora
    assert p.historico(2020, 2025) == {}                  # temporada incompleta não vira histórico
    with pytest.raises(ErroProvedor):
        novo_provedor(tmp_path, banco, ano=2031).validar_temporada()
    with pytest.raises(ErroProvedor):
        novo_provedor(tmp_path, tmp_path / "nao-existe.db")


def test_estado_copa_final_definida_e_em_andamento():
    def j(fase, a, b, ga, gb, st="encerrado", data="2027-11-01T20:00:00Z", pa=None, pb=None):
        return {"fase": fase, "data_utc": data, "status": st, "m_id": a, "m_nome": f"C{a}", "v_id": b, "v_nome": f"C{b}",
                "gm": ga, "gv": gb, "pen_m": pa, "pen_v": pb}
    jogos = [j("Semi-finals", 1, 2, 1, 0, data="2027-10-01T20:00:00Z"), j("Semi-finals", 2, 1, 1, 1, data="2027-10-08T20:00:00Z"),
             j("Final", 1, 99, 1, 1, pa=4, pb=3)]
    c = estado_copa("libertadores", jogos, {1, 2}, 1600)
    assert c["status"] == "definido" and c["campeao"] == 1 and c["vice"] == "EXT"
    andamento = estado_copa("copa_do_brasil", [j("Semi-finals", 1, 2, None, None, st="agendado")], {1}, 1450)
    assert andamento["status"] == "indefinido" and andamento["chaveamento"] == [[1, 2]]
    tipos = {p["id"]: p["tipo"] for p in andamento["participantes"]}
    assert tipos == {1: "serie_a", 2: "br"}
