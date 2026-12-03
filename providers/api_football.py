"""Provedor principal: API-Football (API-Sports), https://v3.football.api-sports.io

Economia de requisições:
- a lista de partidas da temporada sai em 1 chamada;
- os detalhes (estatísticas, eventos, escalações e jogadores) vêm em lotes de
  até 20 partidas com `GET /fixtures?ids=a-b-c` — 380 jogos ≈ 19 chamadas no
  ano, em vez de 760 a 1.140 chamadas endpoint a endpoint;
- tudo fica em cache com validade (config/provedor.json).
Se o seu plano não devolver os detalhes no lote, ligue
`usar_endpoints_individuais` para buscar `fixtures/statistics` e
`fixtures/events` jogo a jogo.
"""
from __future__ import annotations

from datetime import timedelta

from competicoes import estado_copa
from providers.base import (
    Cache, ErroProvedor, HttpClient, LimiteDiarioAtingido, Provider, estatistica_vazia,
    ha_jogo_proximo, herdar_detalhes, iso_utc, nova_partida, precisa_detalhes,
    resultado_letra, rodada_do_texto,
)
from utils import (STATUS_ADIADO, STATUS_AGENDADO, STATUS_AO_VIVO, STATUS_ENCERRADO,
                   fmt_br, log, parse_iso)

STATUS = {
    "TBD": STATUS_AGENDADO, "NS": STATUS_AGENDADO,
    "1H": STATUS_AO_VIVO, "HT": STATUS_AO_VIVO, "2H": STATUS_AO_VIVO, "ET": STATUS_AO_VIVO,
    "BT": STATUS_AO_VIVO, "P": STATUS_AO_VIVO, "LIVE": STATUS_AO_VIVO, "INT": STATUS_AO_VIVO,
    "SUSP": STATUS_AO_VIVO,
    "FT": STATUS_ENCERRADO, "AET": STATUS_ENCERRADO, "PEN": STATUS_ENCERRADO,
    "AWD": STATUS_ENCERRADO, "WO": STATUS_ENCERRADO,
    "PST": STATUS_ADIADO, "CANC": STATUS_ADIADO, "ABD": STATUS_ADIADO,
}
TIPOS_ESTATISTICA = {
    "Ball Possession": "posse", "Total Shots": "chutes", "Shots on Goal": "chutes_no_gol",
    "Corner Kicks": "escanteios", "Fouls": "faltas", "Yellow Cards": "amarelos", "Red Cards": "vermelhos",
}
HORA = 3600


class ApiFootballProvider(Provider):
    nome = "api_football"
    capacidades = {
        "estatisticas": True, "eventos": True, "escalacoes": True, "cartoes": True,
        "forma_externa": True, "desfalques": True, "transferencias": True,
        "competicoes_externas": True, "historico": True, "confronto_direto": True,
    }

    def __init__(self, temporada: int, cache: Cache, config: dict, chave: str):
        super().__init__(temporada, cache, config)
        if not chave:
            raise ErroProvedor("Chave ausente: defina API_FOOTBALL_KEY no .env (ou no Secret da Action).")
        cfg = config["api_football"]
        self.cfg = cfg
        self.liga = cfg["liga_serie_a"]
        self.ttl = {k: v * HORA for k, v in cfg["ttl_horas"].items()}
        self.http = HttpClient(cfg["base_url"], {"x-apisports-key": chave},
                               intervalo_min=cfg.get("intervalo_seg", 2.1),  # plano gratuito: 30 req/min
                               limite_execucao=cfg.get("limite_execucao"))

    # ------------------------------------------------------------ util
    def _get(self, caminho: str, params: dict, chave_cache: str | None = None, ttl: float | None = 0):
        """GET com cache. ttl=0 sempre busca; ttl=None guarda para sempre."""
        if chave_cache and ttl != 0:
            em_cache = self.cache.ler(chave_cache, ttl)
            if em_cache is not None:
                return em_cache
        dados = self.http.get(caminho, params)
        erros = dados.get("errors")
        if erros:
            texto = "; ".join(f"{k}: {v}" for k, v in erros.items()) if isinstance(erros, dict) else str(erros)
            if "request" in texto.lower() and "limit" in texto.lower():
                raise LimiteDiarioAtingido(f"API-Football: {texto}")
            raise ErroProvedor(f"API-Football recusou {caminho}: {texto}")
        resposta = dados.get("response", [])
        if chave_cache:
            self.cache.gravar(chave_cache, resposta)
        return resposta

    # ------------------------------------------------------------ validação
    def validar_temporada(self) -> dict:
        info = {"plano": None, "requisicoes_hoje": None, "limite_dia": None, "cobertura": None}
        try:
            # /status não consome cota
            st = self.http.get("status")
            resp = st.get("response") or {}
            if isinstance(resp, dict):
                info["plano"] = (resp.get("subscription") or {}).get("plan")
                req = resp.get("requests") or {}
                info["requisicoes_hoje"], info["limite_dia"] = req.get("current"), req.get("limit_day")
            self.http.contador -= 1
        except ErroProvedor as exc:
            self.avisar(f"Não foi possível consultar /status: {exc}")
        ligas = self._get("leagues", {"id": self.liga, "season": self.temporada},
                          f"liga_{self.liga}_{self.temporada}", 24 * HORA)
        if not ligas:
            # confirma o id da liga pelo país, caso a API tenha mudado
            candidatas = self._get("leagues", {"country": "Brazil", "season": self.temporada},
                                   f"ligas_brasil_{self.temporada}", 24 * HORA)
            serie_a = [l for l in candidatas if (l.get("league") or {}).get("name") == "Serie A"]
            if not serie_a:
                raise ErroProvedor(
                    f"Temporada {self.temporada} da Série A não está disponível no seu plano da API-Football "
                    "(ou ainda não foi cadastrada). Teste com --temporada 2026 ou --demo.")
            self.liga = serie_a[0]["league"]["id"]
            ligas = serie_a
        temporadas = (ligas[0].get("seasons") or [])
        temp = next((s for s in temporadas if s.get("year") == self.temporada), None)
        if temp:
            info["cobertura"] = temp.get("coverage")
            cob = (temp.get("coverage") or {}).get("fixtures") or {}
            for chave, cap in (("statistics_fixtures", "estatisticas"), ("events", "eventos"), ("lineups", "escalacoes")):
                if cob.get(chave) is False:
                    self.capacidades = {**self.capacidades, cap: False}
                    self.avisar(f"A API não cobre '{chave}' nesta temporada: parte das telas ficará incompleta.")
            if not (temp.get("coverage") or {}).get("injuries", True):
                self.capacidades = {**self.capacidades, "desfalques": False}
        log.info("API-Football: plano=%s, uso hoje=%s/%s, liga=%s", info["plano"],
                 info["requisicoes_hoje"], info["limite_dia"], self.liga)
        return info

    # ------------------------------------------------------------ times
    def times(self) -> list[dict]:
        return self._times(self.liga, self.temporada, f"times_{self.temporada}", self.ttl["times"])

    def times_liga(self, liga: str, ano: int) -> list[dict]:
        id_liga = self.liga if liga == "serie_a" else self.cfg.get("liga_serie_b", 72)
        # temporada encerrada não muda: fica no cache para sempre (ttl=None)
        ttl = None if ano < self.temporada else self.ttl["times"]
        return self._times(id_liga, ano, f"times_{liga}_{ano}", ttl)

    def _times(self, liga: int, ano: int, chave: str, ttl: float | None) -> list[dict]:
        resp = self._get("teams", {"league": liga, "season": ano}, chave, ttl)
        out = []
        for item in resp:
            t, v = item.get("team") or {}, item.get("venue") or {}
            out.append({
                "id": t.get("id"), "nome": t.get("name"), "sigla": t.get("code"),
                "cidade": v.get("city"), "estadio": v.get("name"), "cores": None,
                "escudo_url": t.get("logo"),
            })
        return out

    # ------------------------------------------------------------ partidas
    def _lista_partidas(self, anteriores: list[dict], forcar: bool) -> list:
        ttl = self.ttl["lista_partidas_dia_de_jogo"] if ha_jogo_proximo(anteriores, self.agora) \
            else self.ttl["lista_partidas_normal"]
        return self._get("fixtures", {"league": self.liga, "season": self.temporada},
                         f"fixtures_{self.temporada}", 0 if forcar else ttl)

    @staticmethod
    def _normalizar_fixture(item: dict) -> dict:
        fx, lg, tm, gl = item["fixture"], item.get("league") or {}, item["teams"], item.get("goals") or {}
        status = STATUS.get((fx.get("status") or {}).get("short"), STATUS_AGENDADO)
        p = nova_partida(
            fx["id"], rodada_do_texto(lg.get("round")), iso_utc(fx.get("date")), status,
            tm["home"]["id"], tm["away"]["id"],
            gl.get("home") if status in (STATUS_ENCERRADO, STATUS_AO_VIVO) else None,
            gl.get("away") if status in (STATUS_ENCERRADO, STATUS_AO_VIVO) else None,
            (fx.get("venue") or {}).get("name"), fx.get("referee"),
        )
        if status == STATUS_AO_VIVO:
            p["minuto"] = (fx.get("status") or {}).get("elapsed")
        return p

    def partidas(self, anteriores: list[dict], forcar: bool = False):
        lista = self._lista_partidas(anteriores, forcar)
        por_id_ant = {p["id"]: p for p in anteriores}
        partidas = [self._normalizar_fixture(item) for item in lista]
        jogadores: dict = {}
        pendentes = []
        for p in partidas:
            ant = por_id_ant.get(p["id"])
            if forcar or precisa_detalhes(p, ant):
                pendentes.append(p)
            else:
                herdar_detalhes(p, ant)
        log.info("Partidas: %d no calendário, %d precisam de detalhes", len(partidas), len(pendentes))
        por_id = {p["id"]: p for p in partidas}
        for i in range(0, len(pendentes), 20):
            lote = pendentes[i:i + 20]
            try:
                detalhes = self._get("fixtures", {"ids": "-".join(str(p["id"]) for p in lote)})
            except LimiteDiarioAtingido:
                self.avisar("Cota da API esgotada durante a busca de detalhes; o restante fica para a próxima execução.")
                for p in lote + pendentes[i + 20:]:
                    herdar_detalhes(p, por_id_ant.get(p["id"]))
                break
            for item in detalhes:
                p = por_id.get(item["fixture"]["id"])
                if p is None:
                    continue
                self._aplicar_detalhes(p, item, jogadores)
                if not p["detalhado"] and self.cfg.get("usar_endpoints_individuais"):
                    self._detalhes_individuais(p)
        return partidas, jogadores

    def _aplicar_detalhes(self, p: dict, item: dict, jogadores: dict) -> None:
        estat = item.get("statistics") or []
        eventos = item.get("events") or []
        if estat:
            p["estatisticas"] = self._parse_estatisticas(estat, p)
        p["eventos"] = self._parse_eventos(eventos)
        if item.get("players"):
            jogadores[p["id"]] = self._parse_jogadores(item["players"])
        p["detalhado"] = p["status"] == "encerrado" and bool(estat or eventos)

    def _detalhes_individuais(self, p: dict) -> None:
        estat = self._get("fixtures/statistics", {"fixture": p["id"]})
        eventos = self._get("fixtures/events", {"fixture": p["id"]})
        if estat:
            p["estatisticas"] = self._parse_estatisticas(estat, p)
        p["eventos"] = self._parse_eventos(eventos)
        p["detalhado"] = p["status"] == "encerrado"

    @staticmethod
    def _parse_estatisticas(blocos: list, p: dict) -> dict:
        out = {"mandante": estatistica_vazia(), "visitante": estatistica_vazia()}
        for bloco in blocos:
            lado = "mandante" if (bloco.get("team") or {}).get("id") == p["mandante_id"] else "visitante"
            for st in bloco.get("statistics") or []:
                campo = TIPOS_ESTATISTICA.get(st.get("type"))
                if not campo:
                    continue
                valor = st.get("value")
                if isinstance(valor, str):
                    valor = valor.replace("%", "").strip()
                    valor = int(float(valor)) if valor else None
                if campo in ("amarelos", "vermelhos") and valor is None:
                    valor = 0
                out[lado][campo] = valor
        return out

    @staticmethod
    def _parse_eventos(eventos: list) -> list:
        out = []
        for ev in eventos:
            tipo, det = ev.get("type"), ev.get("detail") or ""
            if tipo == "Goal" and det != "Missed Penalty":
                norm = "gol"
            elif tipo == "Card" and det == "Yellow Card":
                norm = "amarelo"
            elif tipo == "Card" and det in ("Red Card", "Second Yellow card"):
                norm = "vermelho"
            else:
                continue
            tempo = ev.get("time") or {}
            jog, assist = ev.get("player") or {}, ev.get("assist") or {}
            out.append({
                "tipo": norm, "time_id": (ev.get("team") or {}).get("id"),
                "jogador": jog.get("name"), "jogador_id": jog.get("id"),
                "minuto": (tempo.get("elapsed") or 0) + (tempo.get("extra") or 0),
                "detalhe": {"Own Goal": "contra", "Penalty": "pênalti", "Second Yellow card": "2º amarelo"}.get(det, "normal"),
                "assistencia": assist.get("name") if norm == "gol" else None,
                "assistencia_id": assist.get("id") if norm == "gol" else None,
            })
        return out

    @staticmethod
    def _parse_jogadores(blocos: list) -> list:
        out = []
        for bloco in blocos:
            tid = (bloco.get("team") or {}).get("id")
            for pl in bloco.get("players") or []:
                st = (pl.get("statistics") or [{}])[0]
                games, goals = st.get("games") or {}, st.get("goals") or {}
                out.append({
                    "jogador_id": (pl.get("player") or {}).get("id"),
                    "nome": (pl.get("player") or {}).get("name"),
                    "time_id": tid, "minutos": games.get("minutes") or 0,
                    "posicao": games.get("position"), "titular": not games.get("substitute", True),
                    "gols": goals.get("total") or 0, "assistencias": goals.get("assists") or 0,
                })
        return out

    # ------------------------------------------------------------ rankings
    def _ranking(self, endpoint: str) -> list:
        return self._get(f"players/{endpoint}", {"league": self.liga, "season": self.temporada},
                         f"{endpoint}_{self.temporada}", self.ttl["ranking_jogadores"])

    @staticmethod
    def _linha_jogador(item: dict) -> dict:
        st = (item.get("statistics") or [{}])[0]
        return {
            "jogador_id": (item.get("player") or {}).get("id"),
            "nome": (item.get("player") or {}).get("name"),
            "time_id": (st.get("team") or {}).get("id"),
            "jogos": (st.get("games") or {}).get("appearences"),
            "gols": (st.get("goals") or {}).get("total") or 0,
            "assistencias": (st.get("goals") or {}).get("assists") or 0,
            "penaltis": (st.get("penalty") or {}).get("scored") or 0,
            "amarelos": (st.get("cards") or {}).get("yellow") or 0,
            "vermelhos": ((st.get("cards") or {}).get("red") or 0) + ((st.get("cards") or {}).get("yellowred") or 0),
        }

    def artilheiros(self):
        return [self._linha_jogador(i) for i in self._ranking("topscorers")]

    def assistencias(self):
        return [self._linha_jogador(i) for i in self._ranking("topassists")]

    def cartoes(self):
        amarelos = [self._linha_jogador(i) for i in self._ranking("topyellowcards")]
        vermelhos = [self._linha_jogador(i) for i in self._ranking("topredcards")]
        return {"amarelos": amarelos, "vermelhos": vermelhos}

    # ------------------------------------------------------------ desfalques
    def lesionados(self):
        resp = self._get("injuries", {"league": self.liga, "season": self.temporada},
                         f"injuries_{self.temporada}", self.ttl["lesionados"])
        hoje = self.agora - timedelta(hours=3)
        out, vistos = [], set()
        # a API lista o jogador por partida; só interessa quem está fora dos próximos jogos
        for item in sorted(resp, key=lambda i: (i.get("fixture") or {}).get("date") or ""):
            data = parse_iso((item.get("fixture") or {}).get("date"))
            if data is None or data < hoje:
                continue
            pl, tm = item.get("player") or {}, item.get("team") or {}
            chave = (tm.get("id"), pl.get("id"))
            if chave in vistos:
                continue
            vistos.add(chave)
            out.append({
                "time_id": tm.get("id"), "jogador_id": pl.get("id"), "nome": pl.get("name"),
                "motivo": pl.get("reason"),
                "tipo": "dúvida" if pl.get("type") == "Questionable" else "fora",
                "ate": None, "proximo_jogo": fmt_br(data),
            })
        return out

    def vendidos(self, times: list[dict]):
        if not self.cfg.get("buscar_transferencias"):
            return None
        inicio = f"{self.temporada}-01-01"
        out = []
        for t in times:
            try:
                resp = self._get("transfers", {"team": t["id"]}, f"transfers_{t['id']}", self.ttl["transferencias"])
            except LimiteDiarioAtingido:
                self.avisar("Cota esgotada antes de terminar as transferências.")
                break
            for item in resp:
                pl = item.get("player") or {}
                for tr in item.get("transfers") or []:
                    sai = ((tr.get("teams") or {}).get("out") or {}).get("id")
                    if sai == t["id"] and (tr.get("date") or "") >= inicio:
                        out.append({
                            "time_id": t["id"], "jogador_id": pl.get("id"), "nome": pl.get("name"),
                            "destino": ((tr.get("teams") or {}).get("in") or {}).get("name"),
                            "data": tr.get("date"), "tipo": tr.get("type"),
                        })
        return out

    # ------------------------------------------------------------ forma externa
    def forma_externa(self, times: list[dict]):
        out = {}
        for t in times:
            try:
                resp = self._get("fixtures", {"team": t["id"], "last": 7}, f"forma_{t['id']}", self.ttl["forma_externa"])
            except LimiteDiarioAtingido:
                self.avisar("Cota esgotada antes de terminar a forma em outras competições.")
                break
            jogos = []
            for item in resp:
                fx, tm, gl = item["fixture"], item["teams"], item.get("goals") or {}
                if STATUS.get((fx.get("status") or {}).get("short")) != STATUS_ENCERRADO:
                    continue
                casa = tm["home"]["id"] == t["id"]
                adv = tm["away"] if casa else tm["home"]
                gp, gc = (gl.get("home"), gl.get("away")) if casa else (gl.get("away"), gl.get("home"))
                if gp is None or gc is None:
                    continue
                jogos.append({
                    "competicao": (item.get("league") or {}).get("name"),
                    "competicao_id": (item.get("league") or {}).get("id"),
                    "data_utc": iso_utc(fx.get("date")), "data": fmt_br(fx.get("date")),
                    "adversario": adv.get("name"), "adversario_id": adv.get("id"),
                    "gols_pro": gp, "gols_contra": gc, "mando": "casa" if casa else "fora",
                    "resultado": resultado_letra(gp, gc),
                    "brasileirao": (item.get("league") or {}).get("id") == self.liga,
                })
            out[str(t["id"])] = sorted(jogos, key=lambda j: j["data_utc"] or "", reverse=True)
        return out

    # ------------------------------------------------------------ copas
    def competicoes_externas(self, ids_serie_a: set):
        out = {}
        elos = self.config.get("elo_externo", {})
        for chave, liga in self.cfg["ligas_externas"].items():
            try:
                resp = self._get("fixtures", {"league": liga, "season": self.temporada},
                                 f"copa_{chave}_{self.temporada}", self.ttl["competicoes_externas"])
            except (LimiteDiarioAtingido, ErroProvedor) as exc:
                self.avisar(f"Sem dados da {chave}: {exc}")
                continue
            jogos = []
            for item in resp:
                fx, tm, gl = item["fixture"], item["teams"], item.get("goals") or {}
                pen = (item.get("score") or {}).get("penalty") or {}
                jogos.append({
                    "fase": (item.get("league") or {}).get("round"), "data_utc": iso_utc(fx.get("date")),
                    "status": STATUS.get((fx.get("status") or {}).get("short"), STATUS_AGENDADO),
                    "m_id": tm["home"]["id"], "m_nome": tm["home"]["name"],
                    "v_id": tm["away"]["id"], "v_nome": tm["away"]["name"],
                    "gm": gl.get("home"), "gv": gl.get("away"),
                    "pen_m": pen.get("home"), "pen_v": pen.get("away"),
                })
            out[chave] = estado_copa(chave, jogos, ids_serie_a, elos.get(chave, 1500))
            out[chave]["fonte"] = "API-Football"
        return out

    # ------------------------------------------------------------ histórico
    def historico(self, inicio: int, fim: int) -> dict:
        out = {}
        for ano in range(inicio, fim + 1):
            try:
                resp = self._get("fixtures", {"league": self.liga, "season": ano}, f"historico_{ano}", None)
            except LimiteDiarioAtingido:
                self.avisar(f"Cota esgotada no histórico (parou em {ano}); continua na próxima execução.")
                break
            except ErroProvedor as exc:
                self.avisar(f"Temporada {ano} indisponível no seu plano: {exc}")
                continue
            times, partidas = {}, []
            for item in resp:
                fx, tm, gl = item["fixture"], item["teams"], item.get("goals") or {}
                if STATUS.get((fx.get("status") or {}).get("short")) != STATUS_ENCERRADO:
                    continue
                times[str(tm["home"]["id"])] = tm["home"]["name"]
                times[str(tm["away"]["id"])] = tm["away"]["name"]
                partidas.append([rodada_do_texto((item.get("league") or {}).get("round")), iso_utc(fx.get("date")),
                                 tm["home"]["id"], tm["away"]["id"], gl.get("home"), gl.get("away")])
            if partidas:
                out[str(ano)] = {"times": times, "partidas": partidas}
        return out

    def classificacao_oficial(self):
        resp = self._get("standings", {"league": self.liga, "season": self.temporada},
                         f"standings_{self.temporada}", self.ttl["classificacao_oficial"])
        if not resp:
            return None
        tabela = ((resp[0].get("league") or {}).get("standings") or [[]])[0]
        return [{"time_id": l["team"]["id"], "pos": l["rank"], "P": l["points"]} for l in tabela]

    def confronto_direto(self, a, b):
        if not self.cfg.get("buscar_confronto_direto"):
            return None
        par = "-".join(str(x) for x in sorted((a, b)))
        resp = self._get("fixtures/headtohead", {"h2h": par, "last": 10}, f"h2h_{par}", self.ttl["confronto_direto"])
        out = []
        for item in resp:
            fx, tm, gl = item["fixture"], item["teams"], item.get("goals") or {}
            if gl.get("home") is None:
                continue
            out.append({"data": fmt_br(fx.get("date")), "data_utc": iso_utc(fx.get("date")),
                        "competicao": (item.get("league") or {}).get("name"),
                        "mandante_id": tm["home"]["id"], "visitante_id": tm["away"]["id"],
                        "gols_mandante": gl.get("home"), "gols_visitante": gl.get("away")})
        return out
