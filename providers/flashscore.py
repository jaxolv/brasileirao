"""Provedor oficial: banco SQLite gerado pelo coletor do FlashScore (brasileirao.db).

Nada é buscado na internet: o painel lê o banco local, que o coletor atualiza a
cada jogo baixado. O caminho do banco vem de FLASHSCORE_DB (.env) ou de
config/provedor.json → flashscore.banco.

Ids: o FlashScore usa códigos de 8 caracteres (ex.: 'hMn9FTbH'). O painel
trabalha com ids numéricos (Python e JavaScript), então cada código vira um
número fixo e único (base 62 → inteiro, menor que 2^53). O código original
fica em `flashscore_id`.

Jogos futuros: o banco só tem jogos disputados. Numa temporada em andamento,
os confrontos que faltam (turno e returno completo) entram como 'agendados',
com rodada e data estimadas e marcados como provisórios.
"""
from __future__ import annotations

import os
import re
import sqlite3
import zlib
from datetime import datetime, timedelta
from pathlib import Path

from providers.base import Cache, ErroProvedor, Provider, estatistica_vazia, nova_partida
from utils import (ROOT, STATUS_ADIADO, STATUS_AGENDADO, STATUS_ENCERRADO, TZ_BR, log, normalizar_nome,
                   read_json, to_utc_iso)

ALFABETO = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
BASE_EXTRAS = 300_000_000_000_000  # ids de clubes fora do banco: acima de qualquer id base 62 de 8 caracteres

# estatística do painel ← nome no FlashScore (período "Jogo")
ESTATISTICAS = {
    "Posse de bola": "posse", "Total de finalizações": "chutes", "Finalizações no alvo": "chutes_no_gol",
    "Escanteios": "escanteios", "Faltas": "faltas", "Cartões amarelos": "amarelos", "Cartões vermelhos": "vermelhos",
}
POSICOES = {
    "Goleiro": "G", "Zagueiro": "D", "Defensor": "D", "Lateral": "D", "Ala": "D",
    "Meio-campista": "M", "Meia-atacante": "M", "Atacante": "F", "Ponta": "F",
}
# motivos de ausência que são suspensão (o painel calcula suspensões pelos cartões)
MOTIVOS_SUSPENSAO = ("cartao", "cartoes", "suspens")


def id_num(codigo: str | None) -> int | None:
    """'hMn9FTbH' → inteiro fixo (base 62). Vazio → None."""
    if not codigo:
        return None
    n = 0
    for c in codigo:
        i = ALFABETO.find(c)
        if i < 0:
            raise ValueError(f"id do FlashScore inválido: {codigo!r}")
        n = n * 62 + i
    return n


def id_extra(nome: str) -> int:
    """Id fixo para um clube que ainda não está no banco (ex.: promovido da Série B)."""
    return BASE_EXTRAS + zlib.crc32(normalizar_nome(nome).encode("utf-8"))


def _minuto(texto: str | None) -> int | None:
    """"69'" → 69; "90+3'" → 93."""
    m = re.match(r"\s*(\d+)(?:\s*\+\s*(\d+))?", texto or "")
    return int(m.group(1)) + int(m.group(2) or 0) if m else None


def _data_utc(data: str | None, hora: str | None) -> str | None:
    m = re.match(r"^(\d{2})/(\d{2})/(\d{4})$", data or "")
    if not m:
        return None
    h = re.match(r"^(\d{1,2}):(\d{2})$", hora or "")
    dt = datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)),
                  int(h.group(1)) if h else 16, int(h.group(2)) if h else 0, tzinfo=TZ_BR)
    return to_utc_iso(dt)


def _status(texto: str | None) -> str:
    t = normalizar_nome(texto or "")
    if any(s in t for s in ("adiad", "cancel", "abandon", "interromp", "suspens")):
        return STATUS_ADIADO
    if any(s in t for s in ("encerrad", "apos", "w.o", "wo")):
        return STATUS_ENCERRADO
    return STATUS_AGENDADO


class FlashscoreProvider(Provider):
    nome = "flashscore"
    capacidades = {
        "estatisticas": True, "eventos": True, "escalacoes": True, "cartoes": True,
        "forma_externa": False, "desfalques": True, "transferencias": False,
        "competicoes_externas": False, "historico": True, "confronto_direto": False,
    }

    def __init__(self, temporada: int, cache: Cache, config: dict, banco: str | None = None):
        super().__init__(temporada, cache, config)
        self.cfg = config.get("flashscore") or {}
        caminho = banco or os.environ.get("FLASHSCORE_DB", "").strip() or self.cfg.get("banco")
        if not caminho:
            raise ErroProvedor("Banco do FlashScore não configurado: defina FLASHSCORE_DB no .env "
                               "(ex.: FLASHSCORE_DB=C:\\caminho\\do\\coletor\\dados\\brasileirao.db).")
        self.caminho = Path(caminho) if Path(caminho).is_absolute() else ROOT / caminho
        if not self.caminho.is_file():
            raise ErroProvedor(f"Banco do FlashScore não encontrado em {self.caminho}. Confira FLASHSCORE_DB no .env.")
        # só leitura: o painel nunca altera a base oficial
        self.con = sqlite3.connect(f"file:{self.caminho.as_posix()}?mode=ro", uri=True)
        self.con.row_factory = sqlite3.Row
        cad = read_json(ROOT / "config" / "clubes.json", {}) or {}
        self.cadastro = {k: v for k, v in (cad.get("clubes") or {}).items() if not k.startswith("_")}
        self.extras = [e for e in (cad.get("fora_do_banco") or []) if isinstance(e, dict) and e.get("nome")]
        self._cache_partidas = None

    # ------------------------------------------------------------ util
    def _q(self, sql: str, *params) -> list[sqlite3.Row]:
        return self.con.execute(sql, params).fetchall()

    def _clube(self, codigo: str, nome: str) -> dict:
        c = self.cadastro.get(codigo) or {}
        return {"id": id_num(codigo), "flashscore_id": codigo, "nome": c.get("nome") or nome,
                "sigla": c.get("sigla") or self._sigla(nome), "cidade": c.get("cidade"),
                "estadio": c.get("estadio"), "cores": c.get("cores"), "escudo_url": None}

    @staticmethod
    def _sigla(nome: str) -> str:
        letras = re.sub(r"[^A-Za-z]", "", normalizar_nome(nome).upper())
        return (letras[:3] or "???").upper()

    def _clube_extra(self, e: dict) -> dict:
        codigo = e.get("flashscore_id")
        return {"id": id_num(codigo) if codigo else id_extra(e["nome"]), "flashscore_id": codigo,
                "nome": e["nome"], "sigla": e.get("sigla") or self._sigla(e["nome"]), "cidade": e.get("cidade"),
                "estadio": e.get("estadio"), "cores": e.get("cores"), "escudo_url": None}

    def _times_do_ano(self, ano: int) -> list[dict]:
        return [self._clube(r["time_id"], r["nome"])
                for r in self._q("SELECT time_id, nome FROM v_times WHERE ano = ? ORDER BY nome", ano)]

    # ------------------------------------------------------------ validação
    def validar_temporada(self) -> dict:
        n = self._q("SELECT COUNT(*) AS n FROM jogos WHERE ano = ?", self.temporada)[0]["n"]
        if not n:
            anos = [r["ano"] for r in self._q("SELECT DISTINCT ano FROM jogos ORDER BY ano")]
            raise ErroProvedor(f"A temporada {self.temporada} ainda não tem jogos no banco do FlashScore "
                               f"(o banco tem: {', '.join(map(str, anos)) or 'nenhuma'}).")
        ult = self._q("SELECT MAX(importado_em) AS u FROM jogos")[0]["u"]
        log.info("FlashScore (banco local): %s | %d jogos de %s | última importação %s",
                 self.caminho, n, self.temporada, ult)
        self.avisar("Fonte FlashScore (banco local): sem forma em outras competições, copas e transferências. "
                    "Libertadores, Sul-Americana e Copa do Brasil podem ser informadas em config/overrides.json.")
        return {"plano": "FlashScore (banco local)", "requisicoes_hoje": None, "limite_dia": None,
                "banco": str(self.caminho), "jogos_no_banco": n, "ultima_importacao": ult}

    # ------------------------------------------------------------ times
    def times(self) -> list[dict]:
        return self._times_do_ano(self.temporada)

    def times_liga(self, liga: str, ano: int) -> list[dict]:
        if liga == "serie_a":
            times = self._times_do_ano(ano)
            if not times:
                raise ErroProvedor(f"O banco do FlashScore não tem a Série A {ano}.")
            return times
        # Série B não é coletada: candidatos = clubes que já passaram pela Série A no banco
        # (e não estão nela em `ano`) + os de config/clubes.json → "fora_do_banco".
        na_a = {r["time_id"] for r in self._q("SELECT time_id FROM v_times WHERE ano = ?", ano)}
        vistos, out = set(), []
        for r in self._q("SELECT time_id, nome FROM v_times ORDER BY ano DESC"):
            if r["time_id"] in na_a or r["time_id"] in vistos:
                continue
            vistos.add(r["time_id"])
            out.append(self._clube(r["time_id"], r["nome"]))
        nomes = {normalizar_nome(t["nome"]) for t in out}
        out += [self._clube_extra(e) for e in self.extras if normalizar_nome(e["nome"]) not in nomes]
        return out

    # ------------------------------------------------------------ partidas
    def _partidas_do_banco(self) -> tuple[list[dict], dict]:
        if self._cache_partidas is not None:
            return self._cache_partidas
        ano = self.temporada
        jogos = self._q("SELECT * FROM jogos WHERE ano = ? ORDER BY ordem IS NULL, ordem, data_iso, hora, id", ano)
        partidas, lado_id = [], {}
        for j in jogos:
            m, v = id_num(j["id_mandante"]), id_num(j["id_visitante"])
            status = _status(j["status"])
            enc = status == STATUS_ENCERRADO
            p = nova_partida(id_num(j["id"]), j["rodada"], _data_utc(j["data"], j["hora"]), status, m, v,
                             j["placar_mandante"] if enc else None, j["placar_visitante"] if enc else None,
                             (self.cadastro.get(j["id_mandante"]) or {}).get("estadio"), None)
            p["flashscore_id"] = j["id"]
            p["detalhado"] = enc
            partidas.append(p)
            lado_id[j["id"]] = {"mandante": m, "visitante": v}
        por_codigo = {p["flashscore_id"]: p for p in partidas}

        # estatísticas (período "Jogo"; a primeira ocorrência de cada nome vale)
        for r in self._q("""SELECT e.id_jogo, e.estatistica, e.valor_mandante, e.valor_visitante
                              FROM estatisticas e JOIN jogos j ON j.id = e.id_jogo
                             WHERE j.ano = ? AND e.periodo = 'Jogo' ORDER BY e.id_jogo, e.ordem""", ano):
            campo = ESTATISTICAS.get(r["estatistica"])
            p = por_codigo.get(r["id_jogo"])
            if not campo or p is None:
                continue
            est = p["estatisticas"] = p["estatisticas"] or {"mandante": estatistica_vazia(), "visitante": estatistica_vazia()}
            for lado, valor in (("mandante", r["valor_mandante"]), ("visitante", r["valor_visitante"])):
                if est[lado][campo] is None and valor is not None:
                    est[lado][campo] = int(round(float(valor)))

        # eventos: gols (inclusive contra e pênalti) e cartões
        assist: dict = {}
        for r in self._q("""SELECT e.* FROM eventos e JOIN jogos j ON j.id = e.id_jogo
                             WHERE j.ano = ? ORDER BY e.id_jogo, e.ordem""", ano):
            p = por_codigo.get(r["id_jogo"])
            tipo = r["tipo"] or ""
            if p is None:
                continue
            if tipo.startswith("gol"):
                norm, detalhe = "gol", {"gol contra": "contra", "gol de pênalti": "pênalti"}.get(tipo, "normal")
            elif tipo == "cartão amarelo":
                norm, detalhe = "amarelo", "normal"
            elif tipo.startswith("cartão vermelho"):
                norm, detalhe = "vermelho", "2º amarelo" if "2º" in tipo else "normal"
            else:
                continue
            tid = lado_id[r["id_jogo"]].get(r["lado"])
            com_assist = norm == "gol" and detalhe != "contra" and r["jogador_secundario"]
            p["eventos"].append({
                "tipo": norm, "time_id": tid, "jogador": r["jogador"] or None, "jogador_id": id_num(r["jogador_id"]),
                "minuto": (r["minuto_num"] or 0) + (r["acrescimo"] or 0), "detalhe": detalhe,
                "assistencia": r["jogador_secundario"] if com_assist else None,
                "assistencia_id": id_num(r["jogador_secundario_id"]) if com_assist else None,
            })
            if com_assist and r["jogador_secundario_id"]:
                chave = (r["id_jogo"], r["jogador_secundario_id"])
                assist[chave] = assist.get(chave, 0) + 1
        # cartões que a aba de estatísticas não trouxe: contados pelos eventos
        for p in partidas:
            if p["status"] != STATUS_ENCERRADO:
                continue
            est = p["estatisticas"] = p["estatisticas"] or {"mandante": estatistica_vazia(), "visitante": estatistica_vazia()}
            for lado, tid in (("mandante", p["mandante_id"]), ("visitante", p["visitante_id"])):
                for campo, tipo in (("amarelos", "amarelo"), ("vermelhos", "vermelho")):
                    if est[lado][campo] is None:
                        est[lado][campo] = sum(1 for e in p["eventos"] if e["tipo"] == tipo and e["time_id"] == tid)

        # jogadores que entraram em campo (minutos, gols, assistências, posição)
        posicoes = {(r["id_jogo"], r["jogador_id"]): r["posicao"]
                    for r in self._q("""SELECT p.id_jogo, p.jogador_id, p.posicao FROM jogadores p
                                          JOIN jogos j ON j.id = p.id_jogo WHERE j.ano = ?""", ano)}
        jogadores: dict = {}
        for r in self._q("""SELECT s.* FROM escalacoes s JOIN jogos j ON j.id = s.id_jogo
                             WHERE j.ano = ? AND s.situacao IN ('titular', 'reserva') AND s.jogou = 1
                             ORDER BY s.id_jogo, s.ordem""", ano):
            p = por_codigo.get(r["id_jogo"])
            if p is None or p["status"] != STATUS_ENCERRADO:
                continue
            titular = r["situacao"] == "titular"
            entrou = 0 if titular else (_minuto(r["entrou_min"]) or 90)
            saiu = _minuto(r["saiu_min"]) or 90
            pos = "G" if r["goleiro"] else POSICOES.get(posicoes.get((r["id_jogo"], r["jogador_id"])) or "")
            jogadores.setdefault(p["id"], []).append({
                "jogador_id": id_num(r["jogador_id"]) or f"{r['lado']}:{r['jogador']}", "nome": r["jogador"],
                "time_id": lado_id[r["id_jogo"]].get(r["lado"]), "minutos": max(0, min(saiu, 95) - entrou),
                "posicao": pos, "titular": titular, "gols": r["gols"] or 0,
                "assistencias": assist.get((r["id_jogo"], r["jogador_id"]), 0),
            })
        self._cache_partidas = (partidas, jogadores)
        return self._cache_partidas

    def partidas(self, anteriores: list[dict], forcar: bool = False):
        partidas, jogadores = self._partidas_do_banco()
        partidas = [dict(p, eventos=list(p["eventos"])) for p in partidas]
        restantes = self._jogos_restantes(partidas)
        if restantes:
            self.avisar(f"{len(restantes)} jogo(s) que faltam na temporada {self.temporada} entraram com rodada e data "
                        "ESTIMADAS (o banco só tem jogos já disputados).")
        log.info("Partidas do banco: %d disputadas, %d restantes estimadas, %d com jogadores",
                 len(partidas), len(restantes), len(jogadores))
        return partidas + restantes, jogadores

    def _jogos_restantes(self, partidas: list[dict]) -> list[dict]:
        """Confrontos de turno e returno que ainda não aparecem no banco (temporada em andamento)."""
        times = sorted({p["mandante_id"] for p in partidas} | {p["visitante_id"] for p in partidas})
        if len(times) != 20 or len(partidas) >= 380:
            return []
        feitos = {(p["mandante_id"], p["visitante_id"]) for p in partidas}
        faltam = [(m, v) for m in times for v in times if m != v and (m, v) not in feitos]
        r0 = max((p["rodada"] or 0) for p in partidas) + 1
        datas = [p["data_utc"] for p in partidas if p.get("data_utc")]
        base = datetime.fromisoformat(max(datas).replace("Z", "+00:00")) if datas else datetime.now(TZ_BR)
        rodadas: list[list[tuple]] = []
        for par in faltam:          # preenche rodadas sem repetir clube na mesma rodada
            for jogos in rodadas:
                if len(jogos) < 10 and not any(x in (par[0], par[1]) for j in jogos for x in j):
                    jogos.append(par)
                    break
            else:
                rodadas.append([par])
        out = []
        for k, jogos in enumerate(rodadas):
            rodada = r0 + k
            data = to_utc_iso(base + timedelta(days=7 * (k + 1)))
            for i, (m, v) in enumerate(jogos):
                p = nova_partida(int(f"9{self.temporada % 100:02d}{min(rodada, 99):02d}{i:02d}"), rodada, data,
                                 STATUS_AGENDADO, m, v)
                p["provisoria"] = True
                out.append(p)
        return out

    # ------------------------------------------------------------ desfalques
    def lesionados(self) -> list[dict] | None:
        """Indisponíveis informados no último jogo de cada clube (só com a temporada em andamento)."""
        partidas, _ = self._partidas_do_banco()
        if len(partidas) >= 380 or not partidas:
            return []
        ultimo = {}
        for r in self._q("""SELECT id, id_mandante, id_visitante FROM jogos WHERE ano = ?
                             ORDER BY data_iso, hora""", self.temporada):
            ultimo[r["id_mandante"]] = r["id"]
            ultimo[r["id_visitante"]] = r["id"]
        out = []
        for codigo, jid in ultimo.items():
            lado = "mandante" if self._q("SELECT id_mandante FROM jogos WHERE id = ?", jid)[0][0] == codigo else "visitante"
            for r in self._q("""SELECT jogador, jogador_id, motivo_ausencia FROM escalacoes
                                 WHERE id_jogo = ? AND lado = ? AND situacao = 'indisponível'""", jid, lado):
                motivo = r["motivo_ausencia"] or ""
                if any(s in normalizar_nome(motivo) for s in MOTIVOS_SUSPENSAO):
                    continue
                out.append({"time_id": id_num(codigo), "jogador_id": id_num(r["jogador_id"]), "nome": r["jogador"],
                            "motivo": motivo or None, "tipo": "dúvida" if "duvid" in normalizar_nome(motivo) else "fora",
                            "ate": None, "proximo_jogo": None})
        return out

    # ------------------------------------------------------------ histórico
    def historico(self, inicio: int, fim: int) -> dict:
        out = {}
        anos = [r["ano"] for r in self._q("SELECT ano FROM jogos WHERE ano BETWEEN ? AND ? GROUP BY ano "
                                          "HAVING COUNT(*) >= 380", inicio, fim)]
        for ano in anos:
            times, linhas = {}, []
            for j in self._q("""SELECT * FROM jogos WHERE ano = ? AND placar_mandante IS NOT NULL
                                 ORDER BY ordem, data_iso, hora""", ano):
                if _status(j["status"]) != STATUS_ENCERRADO:
                    continue
                m, v = id_num(j["id_mandante"]), id_num(j["id_visitante"])
                times[str(m)], times[str(v)] = j["mandante"], j["visitante"]
                linhas.append([j["rodada"], _data_utc(j["data"], j["hora"]), m, v,
                               j["placar_mandante"], j["placar_visitante"]])
            out[str(ano)] = {"times": times, "partidas": linhas}
        faltam = [a for a in range(inicio, fim + 1) if str(a) not in out]
        if faltam:
            self.avisar(f"Histórico: o banco do FlashScore não tem as temporadas {faltam[0]}–{faltam[-1]}"
                        if len(faltam) > 1 else f"Histórico: o banco do FlashScore não tem a temporada {faltam[0]}.")
        return out

    def baixar_escudo(self, time: dict) -> bytes | None:
        return None   # brasões vêm de data/escudos.json ou de config/overrides.json (arquivo local)
