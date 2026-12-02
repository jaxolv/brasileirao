"""Normalização dos provedores com respostas simuladas (sem internet nem chave).
O formato segue a documentação pública de cada API."""
from competicoes import estado_copa
from providers.api_football import ApiFootballProvider
from providers.base import Cache
from providers.football_data import FootballDataProvider
from utils import load_config


def fixture(fid, rodada, casa, fora, gc, gf, status="FT", data="2027-02-01T22:00:00+00:00"):
    return {"fixture": {"id": fid, "referee": "Árbitro X", "date": data, "venue": {"name": "Estádio"}, "status": {"short": status, "elapsed": 90}},
            "league": {"id": 71, "round": f"Regular Season - {rodada}", "name": "Serie A"},
            "teams": {"home": {"id": casa, "name": f"T{casa}"}, "away": {"id": fora, "name": f"T{fora}"}},
            "goals": {"home": gc, "away": gf}, "score": {"penalty": {"home": None, "away": None}}}


class FakeHttp:
    def __init__(self, respostas):
        self.respostas, self.contador, self.por_endpoint = respostas, 0, {}

    def get(self, caminho, params=None):
        self.contador += 1
        chave = caminho + ("?ids" if params and "ids" in params else "")
        return {"response": self.respostas[chave], "errors": []}


def provedor_api(tmp_path, respostas):
    p = ApiFootballProvider(2027, Cache("api_football", base=tmp_path), load_config("provedor.json"), "chave-falsa")
    p.http = FakeHttp(respostas)
    return p


def test_api_football_partidas_e_detalhes(tmp_path):
    lista = [fixture(1, 1, 10, 20, 2, 1), fixture(2, 1, 30, 40, None, None, "NS", "2027-02-02T22:00:00+00:00"),
             fixture(3, 2, 10, 30, None, None, "PST")]
    detalhe = dict(fixture(1, 1, 10, 20, 2, 1))
    detalhe["statistics"] = [
        {"team": {"id": 10}, "statistics": [{"type": "Ball Possession", "value": "58%"}, {"type": "Shots on Goal", "value": 6},
                                            {"type": "Yellow Cards", "value": 2}, {"type": "Red Cards", "value": None}]},
        {"team": {"id": 20}, "statistics": [{"type": "Ball Possession", "value": "42%"}, {"type": "Yellow Cards", "value": 3}]}]
    detalhe["events"] = [
        {"time": {"elapsed": 10, "extra": None}, "team": {"id": 10}, "player": {"id": 7, "name": "Fulano"}, "assist": {"id": 8, "name": "Ciclano"}, "type": "Goal", "detail": "Normal Goal"},
        {"time": {"elapsed": 45, "extra": 2}, "team": {"id": 20}, "player": {"id": 9, "name": "Beltrano"}, "assist": {}, "type": "Card", "detail": "Second Yellow card"},
        {"time": {"elapsed": 80, "extra": None}, "team": {"id": 20}, "player": {"id": 5, "name": "X"}, "assist": {}, "type": "Goal", "detail": "Missed Penalty"}]
    detalhe["players"] = [{"team": {"id": 10}, "players": [{"player": {"id": 7, "name": "Fulano"}, "statistics": [{"games": {"minutes": 90, "position": "F", "substitute": False}, "goals": {"total": 1, "assists": 0}}]}]}]
    p = provedor_api(tmp_path, {"fixtures": lista, "fixtures?ids": [detalhe]})
    partidas, jogadores = p.partidas([], forcar=True)
    por_id = {x["id"]: x for x in partidas}
    assert por_id[1]["status"] == "encerrado" and por_id[1]["rodada"] == 1 and por_id[1]["detalhado"]
    assert por_id[1]["data"] == "01/02/2027 19:00"  # UTC → Brasília
    assert por_id[1]["estatisticas"]["mandante"]["posse"] == 58 and por_id[1]["estatisticas"]["mandante"]["vermelhos"] == 0
    tipos = [(e["tipo"], e["minuto"]) for e in por_id[1]["eventos"]]
    assert tipos == [("gol", 10), ("vermelho", 47)]  # pênalti perdido não é gol
    assert por_id[2]["status"] == "agendado" and por_id[2]["gols_mandante"] is None
    assert por_id[3]["status"] == "adiado"
    assert jogadores[1][0]["minutos"] == 90


def test_incremental_nao_rebusca_detalhes(tmp_path):
    lista = [fixture(1, 1, 10, 20, 2, 1)]
    p = provedor_api(tmp_path, {"fixtures": lista})
    anterior = [{"id": 1, "status": "encerrado", "gols_mandante": 2, "gols_visitante": 1, "detalhado": True,
                 "estatisticas": {"mandante": {}, "visitante": {}}, "eventos": [{"tipo": "gol"}]}]
    partidas, _ = p.partidas(anterior, forcar=False)
    assert p.http.contador == 1 and partidas[0]["eventos"] == [{"tipo": "gol"}]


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


def test_football_data_normaliza(tmp_path):
    p = FootballDataProvider(2027, Cache("football_data", base=tmp_path), load_config("provedor.json"), "chave-falsa")
    m = {"id": 5, "utcDate": "2027-04-10T21:30:00Z", "status": "FINISHED", "matchday": 3,
         "homeTeam": {"id": 1, "name": "A"}, "awayTeam": {"id": 2, "name": "B"},
         "score": {"fullTime": {"home": 0, "away": 2}}, "referees": [{"name": "Juiz"}]}
    x = p._normalizar(m)
    assert x["status"] == "encerrado" and x["gols_visitante"] == 2 and x["rodada"] == 3 and x["arbitro"] == "Juiz"
    assert x["estatisticas"] is None  # fonte sem estatísticas: o site mostra aviso
