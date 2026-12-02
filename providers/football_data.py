"""Alternativa gratuita: football-data.org (v4), competição BSA.

Limites do plano gratuito: 10 requisições por minuto e placares com atraso.
Cobre calendário, placares, classificação e artilharia; NÃO traz cartões,
estatísticas de jogo, escalações, lesionados nem transferências. O site
mostra aviso nas telas que dependem desses dados, e o desempate por cartões
fica sem efeito (todos zerados) — isso é avisado no meta.json.
"""
from __future__ import annotations

from competicoes import estado_copa
from providers.base import (
    Cache, ErroProvedor, HttpClient, LimiteDiarioAtingido, Provider, herdar_detalhes,
    iso_utc, nova_partida, precisa_detalhes, resultado_letra,
)
from utils import STATUS_ADIADO, STATUS_AGENDADO, STATUS_AO_VIVO, STATUS_ENCERRADO, fmt_br

STATUS = {
    "SCHEDULED": STATUS_AGENDADO, "TIMED": STATUS_AGENDADO,
    "IN_PLAY": STATUS_AO_VIVO, "PAUSED": STATUS_AO_VIVO, "LIVE": STATUS_AO_VIVO,
    "FINISHED": STATUS_ENCERRADO, "AWARDED": STATUS_ENCERRADO,
    "POSTPONED": STATUS_ADIADO, "SUSPENDED": STATUS_ADIADO, "CANCELLED": STATUS_ADIADO,
}
HORA = 3600


class FootballDataProvider(Provider):
    nome = "football_data"
    capacidades = {
        "estatisticas": False, "eventos": False, "escalacoes": False, "cartoes": False,
        "forma_externa": True, "desfalques": False, "transferencias": False,
        "competicoes_externas": True, "historico": True, "confronto_direto": False,
    }

    def __init__(self, temporada: int, cache: Cache, config: dict, chave: str):
        super().__init__(temporada, cache, config)
        if not chave:
            raise ErroProvedor("Chave ausente: defina FOOTBALL_DATA_KEY no .env (ou no Secret da Action).")
        self.cfg = config["football_data"]
        self.comp = self.cfg["competicao"]
        self.http = HttpClient(self.cfg["base_url"], {"X-Auth-Token": chave},
                               intervalo_min=self.cfg.get("intervalo_seg", 6.5),
                               limite_execucao=self.cfg.get("limite_execucao"))

    def _get(self, caminho: str, params: dict | None, chave: str | None = None, ttl: float | None = 0):
        if chave and ttl != 0:
            dados = self.cache.ler(chave, ttl)
            if dados is not None:
                return dados
        dados = self.http.get(caminho, params)
        if chave:
            self.cache.gravar(chave, dados)
        return dados

    def validar_temporada(self) -> dict:
        dados = self._get(f"competitions/{self.comp}", None, f"comp_{self.comp}", 24 * HORA)
        anos = [int((s.get("startDate") or "0")[:4]) for s in dados.get("seasons", [])]
        if self.temporada not in anos:
            self.avisar(f"football-data.org ainda não lista a temporada {self.temporada} da Série A.")
        self.avisar("Fonte football-data.org: sem cartões, estatísticas, escalações e desfalques; "
                    "telas que dependem disso mostram aviso.")
        return {"plano": "football-data.org", "temporadas": anos}

    def times(self) -> list[dict]:
        dados = self._get(f"competitions/{self.comp}/teams", {"season": self.temporada},
                          f"times_{self.temporada}", 168 * HORA)
        out = []
        for t in dados.get("teams", []):
            cores = [c.strip() for c in (t.get("clubColors") or "").split("/") if c.strip()] or None
            out.append({
                "id": t["id"], "nome": t.get("shortName") or t.get("name"), "sigla": t.get("tla"),
                "cidade": (t.get("address") or "").split(",")[-1].strip() or None,
                "estadio": t.get("venue"), "cores": cores, "escudo_url": t.get("crest"),
            })
        return out

    @staticmethod
    def _normalizar(m: dict) -> dict:
        status = STATUS.get(m.get("status"), STATUS_AGENDADO)
        ft = (m.get("score") or {}).get("fullTime") or {}
        juizes = m.get("referees") or []
        p = nova_partida(
            m["id"], m.get("matchday"), iso_utc(m.get("utcDate")), status,
            m["homeTeam"]["id"], m["awayTeam"]["id"],
            ft.get("home") if status in (STATUS_ENCERRADO, STATUS_AO_VIVO) else None,
            ft.get("away") if status in (STATUS_ENCERRADO, STATUS_AO_VIVO) else None,
            m.get("venue"), juizes[0].get("name") if juizes else None,
        )
        # não há estatísticas nem eventos nesta fonte: "detalhado" só evita rebuscas
        p["detalhado"] = status == STATUS_ENCERRADO
        return p

    def partidas(self, anteriores: list[dict], forcar: bool = False):
        dados = self._get(f"competitions/{self.comp}/matches", {"season": self.temporada},
                          f"matches_{self.temporada}", 0 if forcar else 0.4 * HORA)
        ant = {p["id"]: p for p in anteriores}
        partidas = []
        for m in dados.get("matches", []):
            p = self._normalizar(m)
            if not precisa_detalhes(p, ant.get(p["id"])):
                herdar_detalhes(p, ant.get(p["id"]))
            partidas.append(p)
        return partidas, {}

    def artilheiros(self):
        dados = self._get(f"competitions/{self.comp}/scorers", {"season": self.temporada, "limit": 50},
                          f"scorers_{self.temporada}", 6 * HORA)
        return [{
            "jogador_id": s["player"]["id"], "nome": s["player"]["name"], "time_id": s["team"]["id"],
            "jogos": s.get("playedMatches"), "gols": s.get("goals") or 0,
            "assistencias": s.get("assists") or 0, "penaltis": s.get("penalties") or 0,
        } for s in dados.get("scorers", [])]

    def assistencias(self):
        lista = sorted(self.artilheiros() or [], key=lambda j: j["assistencias"], reverse=True)
        return [j for j in lista if j["assistencias"]]

    def forma_externa(self, times: list[dict]):
        out = {}
        for t in times:
            try:
                dados = self._get(f"teams/{t['id']}/matches", {"status": "FINISHED", "limit": 7},
                                  f"forma_{t['id']}", 12 * HORA)
            except (LimiteDiarioAtingido, ErroProvedor) as exc:
                self.avisar(f"Forma externa incompleta: {exc}")
                break
            jogos = []
            for m in dados.get("matches", []):
                ft = (m.get("score") or {}).get("fullTime") or {}
                casa = m["homeTeam"]["id"] == t["id"]
                adv = m["awayTeam"] if casa else m["homeTeam"]
                gp, gc = (ft.get("home"), ft.get("away")) if casa else (ft.get("away"), ft.get("home"))
                if gp is None:
                    continue
                comp = m.get("competition") or {}
                jogos.append({
                    "competicao": comp.get("name"), "competicao_id": comp.get("code"),
                    "data_utc": iso_utc(m.get("utcDate")), "data": fmt_br(m.get("utcDate")),
                    "adversario": adv.get("shortName") or adv.get("name"), "adversario_id": adv.get("id"),
                    "gols_pro": gp, "gols_contra": gc, "mando": "casa" if casa else "fora",
                    "resultado": resultado_letra(gp, gc), "brasileirao": comp.get("code") == self.comp,
                })
            out[str(t["id"])] = sorted(jogos, key=lambda j: j["data_utc"] or "", reverse=True)[:7]
        self.avisar("football-data.org só cobre algumas competições: a forma externa pode não incluir "
                    "Copa do Brasil, Sul-Americana e estaduais.")
        return out

    def competicoes_externas(self, ids_serie_a: set):
        out = {}
        elos = self.config.get("elo_externo", {})
        for chave, codigo in self.cfg.get("codigos_externos", {}).items():
            try:
                dados = self._get(f"competitions/{codigo}/matches", {"season": self.temporada},
                                  f"copa_{codigo}_{self.temporada}", 6 * HORA)
            except (LimiteDiarioAtingido, ErroProvedor) as exc:
                self.avisar(f"Sem dados da {chave}: {exc}")
                continue
            jogos = []
            for m in dados.get("matches", []):
                ft = (m.get("score") or {}).get("fullTime") or {}
                pen = (m.get("score") or {}).get("penalties") or {}
                jogos.append({
                    "fase": m.get("stage"), "data_utc": iso_utc(m.get("utcDate")),
                    "status": STATUS.get(m.get("status"), STATUS_AGENDADO),
                    "m_id": m["homeTeam"]["id"], "m_nome": m["homeTeam"].get("shortName") or m["homeTeam"].get("name"),
                    "v_id": m["awayTeam"]["id"], "v_nome": m["awayTeam"].get("shortName") or m["awayTeam"].get("name"),
                    "gm": ft.get("home"), "gv": ft.get("away"), "pen_m": pen.get("home"), "pen_v": pen.get("away"),
                })
            out[chave] = estado_copa(chave, jogos, ids_serie_a, elos.get(chave, 1500))
            out[chave]["fonte"] = "football-data.org"
        self.avisar("Copa do Brasil e Sul-Americana não existem no football-data.org: "
                    "preencha os cenários em config/overrides.json.")
        return out

    def historico(self, inicio: int, fim: int) -> dict:
        out = {}
        for ano in range(inicio, fim + 1):
            try:
                dados = self._get(f"competitions/{self.comp}/matches", {"season": ano}, f"historico_{ano}", None)
            except LimiteDiarioAtingido:
                break
            except ErroProvedor as exc:
                self.avisar(f"Temporada {ano} indisponível no football-data.org: {exc}")
                continue
            times, partidas = {}, []
            for m in dados.get("matches", []):
                if STATUS.get(m.get("status")) != STATUS_ENCERRADO:
                    continue
                ft = (m.get("score") or {}).get("fullTime") or {}
                times[str(m["homeTeam"]["id"])] = m["homeTeam"].get("shortName") or m["homeTeam"].get("name")
                times[str(m["awayTeam"]["id"])] = m["awayTeam"].get("shortName") or m["awayTeam"].get("name")
                partidas.append([m.get("matchday"), iso_utc(m.get("utcDate")), m["homeTeam"]["id"],
                                 m["awayTeam"]["id"], ft.get("home"), ft.get("away")])
            if partidas:
                out[str(ano)] = {"times": times, "partidas": partidas}
        return out

    def classificacao_oficial(self):
        dados = self._get(f"competitions/{self.comp}/standings", {"season": self.temporada},
                          f"standings_{self.temporada}", 6 * HORA)
        tabelas = dados.get("standings") or []
        total = next((t for t in tabelas if t.get("type") == "TOTAL"), None)
        if not total:
            return None
        return [{"time_id": l["team"]["id"], "pos": l["position"], "P": l["points"]} for l in total["table"]]
