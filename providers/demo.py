"""Modo demo: temporadas sintéticas, sem chave e sem internet.

Gera clubes fictícios (com brasões geométricos feitos em código), as
temporadas anteriores, estatísticas, eventos, jogadores, lesionados,
vendidos, forma em outras competições e copas. Tudo é determinístico pela
semente, para os testes serem estáveis.

O mundo fictício segue o calendário real do painel: a temporada
ULTIMA_COMPLETA (2026) está encerrada e a seguinte (2027) ainda não começou
(pré-temporada, com 4 rebaixados e 4 promovidos). A 2026 que aparece como
histórico em 2027 é exatamente a mesma do `--demo --temporada 2026`.
Com `rodada` dá para ver qualquer temporada pela metade (um jogo ao vivo, um
adiado e um disputado fora de ordem), como fazem os testes.
"""
from __future__ import annotations

import math
import random
from datetime import datetime, timedelta

from calendario import tabela_rodadas as _tabela_rodadas
from classificacao import classificar
from competicoes import estado_copa
from escudos import escudo_geometrico
from providers.base import Cache, Provider, estatistica_vazia, nova_partida, resultado_letra
from utils import TZ_BR, STATUS_ADIADO, STATUS_AGENDADO, STATUS_AO_VIVO, STATUS_ENCERRADO, fmt_br, to_utc_iso

CLUBES = [
    ("Atlético Serrano", "SER", "Belo Horizonte", "Arena Serrana", ["#0b5d1e", "#f2c200"]),
    ("EC Maré Alta", "MAR", "Salvador", "Estádio da Maré", ["#004c97", "#ffffff"]),
    ("Sociedade Ventania", "VEN", "Porto Alegre", "Estádio dos Ventos", ["#7a0019", "#ffffff"]),
    ("Real Cerrado", "CER", "Goiânia", "Arena do Cerrado", ["#2e7d32", "#ffffff"]),
    ("União Litorânea", "LIT", "Recife", "Estádio da Orla", ["#c62828", "#111111"]),
    ("Paulistânia FC", "PAU", "São Paulo", "Arena Paulistânia", ["#111111", "#ffffff"]),
    ("Clube Guanabara", "GUA", "Rio de Janeiro", "Estádio da Baía", ["#0d47a1", "#e53935"]),
    ("Caiçara EC", "CAI", "Santos", "Vila Caiçara", ["#ffffff", "#111111"]),
    ("Tropeiros AC", "TRO", "Curitiba", "Arena Tropeira", ["#bf360c", "#111111"]),
    ("Jangadeiros SC", "JAN", "Fortaleza", "Estádio do Mucuripe", ["#1565c0", "#d32f2f"]),
    ("Pantanal FC", "PAN", "Cuiabá", "Arena Pantaneira", ["#33691e", "#fdd835"]),
    ("Araucária EC", "ARA", "Lages", "Estádio Pinheiro", ["#1b5e20", "#ffffff"]),
    ("Mandacaru FC", "MAN", "Natal", "Arena Mandacaru", ["#558b2f", "#fbc02d"]),
    ("Boitatá EC", "BOI", "Campinas", "Estádio Boitatá", ["#e65100", "#111111"]),
    ("Cometa AC", "COM", "Belém", "Estádio do Cometa", ["#283593", "#ffffff"]),
    ("Ipê Amarelo FC", "IPE", "Brasília", "Arena do Ipê", ["#f9a825", "#1b5e20"]),
    ("Barra Funda SC", "BAR", "São Paulo", "Estádio da Barra", ["#6a1b9a", "#ffffff"]),
    ("Vale do Aço EC", "ACO", "Ipatinga", "Arena do Aço", ["#455a64", "#ffeb3b"]),
    ("Capibaribe FC", "CAP", "Recife", "Estádio do Rio", ["#00838f", "#ffffff"]),
    ("Farol SC", "FAR", "Florianópolis", "Estádio do Farol", ["#0277bd", "#ffffff"]),
    ("Pinheiral AC", "PIN", "Curitiba", "Estádio Pinheiral", ["#004d40", "#ffffff"]),
    ("Sertanejo EC", "SRT", "Juazeiro do Norte", "Arena Sertaneja", ["#8d6e63", "#ffffff"]),
    ("Pampeiro FC", "PMP", "Pelotas", "Estádio do Pampa", ["#1a237e", "#ffd600"]),
    ("Ribeira EC", "RIB", "Ribeirão Preto", "Estádio da Ribeira", ["#b71c1c", "#ffffff"]),
    ("Cachoeira FC", "CAC", "Manaus", "Arena das Águas", ["#00695c", "#ff8f00"]),
    ("Mineração AC", "MIN", "Belo Horizonte", "Estádio da Mina", ["#212121", "#ff6f00"]),
    ("Correnteza SC", "COR", "Joinville", "Arena Correnteza", ["#01579b", "#111111"]),
    ("Coqueiral FC", "COQ", "Maceió", "Estádio do Coqueiral", ["#2e7d32", "#c62828"]),
    ("Bandeirante EC", "BAN", "Sorocaba", "Estádio Bandeirante", ["#c62828", "#ffffff"]),
    ("Itapuã SC", "ITA", "Salvador", "Arena Itapuã", ["#0097a7", "#ffeb3b"]),
    ("Lagoa Azul FC", "LAG", "Aracaju", "Estádio da Lagoa", ["#1976d2", "#ffffff"]),
    ("Planalto AC", "PLA", "Campo Grande", "Arena do Planalto", ["#4e342e", "#ffffff"]),
]
ESTRANGEIROS = [
    (901, "Club Atlético Pampa (ARG)", 1720), (902, "Deportivo Andino (COL)", 1660),
    (903, "Racing del Plata (URU)", 1610), (904, "Universitario Austral (CHI)", 1590),
    (905, "Cerro Grande (PAR)", 1570), (906, "Sporting Pacífico (PER)", 1540),
]
NOMES = ["Lucas", "Gabriel", "Rafael", "Pedro", "Matheus", "Thiago", "Bruno", "Diego", "Felipe", "Caio",
         "Vitor", "Igor", "Renan", "Danilo", "Everton", "Jonas", "Luan", "Murilo", "Otávio", "Ramon",
         "Samuel", "Tiago", "Wesley", "Yago", "André", "Breno", "Cauã", "Davi", "Enzo", "Heitor"]
SOBRENOMES = ["Almeida", "Barbosa", "Cardoso", "Duarte", "Esteves", "Farias", "Gomes", "Henriques", "Lacerda",
              "Macedo", "Nogueira", "Pacheco", "Queiroga", "Rezende", "Sampaio", "Teixeira", "Valadares",
              "Xavier", "Moreira", "Bittencourt", "Coutinho", "Fontes", "Guedes", "Leal", "Prado", "Siqueira"]
POSICOES = ["G"] * 2 + ["D"] * 8 + ["M"] * 7 + ["F"] * 6
PESO_GOL = {"G": 0.0, "D": 0.6, "M": 2.2, "F": 5.0}
PESO_CARTAO = {"G": 0.3, "D": 2.0, "M": 1.6, "F": 0.8}
HORARIOS = [(5, 16, 0), (5, 18, 30), (5, 21, 0), (6, 11, 0), (6, 11, 0), (6, 16, 0),
            (6, 18, 30), (6, 18, 30), (6, 20, 30), (7, 20, 0)]  # (dia da semana, hora, minuto)
ULTIMA_COMPLETA = 2026
TOTAL = 38
CASA, MU = 0.34, math.log(1.25)


def _poisson(lmb: float, rnd: random.Random) -> int:
    lim, k, p = math.exp(-lmb), 0, 1.0
    while True:
        p *= rnd.random()
        if p <= lim:
            return k
        k += 1


class DemoProvider(Provider):
    nome = "demo"
    capacidades = {k: True for k in Provider.capacidades}

    def __init__(self, temporada: int, cache: Cache, config: dict | None = None, semente: int = 2027,
                 rodada: int | None = None):
        super().__init__(temporada, cache, config)
        self.rnd = random.Random(semente)
        self.semente = semente
        self.clubes = {101 + i: {"id": 101 + i, "nome": c[0], "sigla": c[1], "cidade": c[2], "estadio": c[3], "cores": c[4]}
                       for i, c in enumerate(CLUBES)}
        self.forca = {cid: [self.rnd.gauss(0, 0.22), self.rnd.gauss(0, 0.22)] for cid in self.clubes}
        self._historico = self._gerar_historico(min(temporada, ULTIMA_COMPLETA))
        # temporadas depois da última completa: a anterior é gerada por inteiro (igual ao
        # --temporada dela), vira histórico, e a tabela final decide quem cai e quem sobe
        for ano in range(ULTIMA_COMPLETA, temporada):
            self._gerar_ano(ano, self._serie_a_atual, TOTAL)
            compactas = [[p["rodada"], p["data_utc"], p["mandante_id"], p["visitante_id"], p["gols_mandante"], p["gols_visitante"]]
                         for p in self._partidas]
            self._historico[str(ano)] = {"times": {str(c): self.clubes[c]["nome"] for c in self._serie_a_atual}, "partidas": compactas}
            self._serie_a_atual = self._virada(compactas, self._serie_a_atual)
        if rodada is None:
            rodada = TOTAL if temporada <= ULTIMA_COMPLETA else 0
        self.rodada_demo = max(0, min(TOTAL, rodada))
        self._gerar_ano(temporada, self._serie_a_atual, self.rodada_demo)

    def _gerar_ano(self, ano: int, ids: list, rodada: int) -> None:
        """Monta a temporada `ano` vista no momento `rodada` (0 = antes de começar,
        38 = encerrada; no meio, domingo da rodada durante o jogo das 16h)."""
        self.ano_corrente, self.ids, self.rodada_alvo = ano, ids, rodada
        self.inicio = datetime(ano, 1, 30, tzinfo=TZ_BR)
        if rodada <= 0:
            self.agora = self.inicio - timedelta(days=10)
        elif rodada >= TOTAL:
            self.agora = self._data_rodada(TOTAL, 0, 12, 0) + timedelta(days=9)
        else:
            self.agora = self._data_rodada(rodada, 6, 17, 15)
        self.elenco = {cid: self._gerar_elenco(cid) for cid in self.ids}
        self.lesoes, self.vendas = self._gerar_lesoes_e_vendas()
        self._partidas, self._jogadores = self._gerar_temporada()
        self._copas = self._gerar_copas()

    def _virada(self, compactas: list, liga: list) -> list:
        """Fim de temporada: 16 primeiros ficam, 4 sobem; as forças mudam um pouco."""
        rnd = self.rnd
        tabela = classificar(_compactas_para_partidas(compactas), times=[self.clubes[c] for c in liga])
        fora = [c for c in self.clubes if c not in liga]
        sobem = sorted(fora, key=lambda c: -(sum(self.forca[c]) + rnd.gauss(0, 0.15)))[:4]
        for cid in self.forca:
            self.forca[cid] = [0.8 * f + rnd.gauss(0, 0.1) for f in self.forca[cid]]
        return [l["time_id"] for l in tabela[:16]] + sobem

    # ------------------------------------------------------------ histórico
    def _simular_jogo(self, m, v, forca, rnd) -> tuple[int, int, float, float]:
        lm = math.exp(MU + CASA / 2 + forca[m][0] - forca[v][1])
        lv = math.exp(MU - CASA / 2 + forca[v][0] - forca[m][1])
        return _poisson(lm, rnd), _poisson(lv, rnd), lm, lv

    def _gerar_historico(self, ate: int) -> dict:
        """Temporadas compactas de 2006 até ate-1 (só placares)."""
        rnd = self.rnd
        ids = list(self.clubes)
        rnd.shuffle(ids)
        liga, historico = ids[:20], {}
        for ano in range(2006, ate):
            for cid in self.forca:  # forças mudam um pouco de um ano para o outro
                self.forca[cid] = [0.8 * f + rnd.gauss(0, 0.1) for f in self.forca[cid]]
            inicio = datetime(ano, 8 if ano == 2020 else 4, 20, 16, 0, tzinfo=TZ_BR)
            partidas = []
            for r, jogos in enumerate(_tabela_rodadas(liga, rnd), start=1):
                for k, (m, v) in enumerate(jogos):
                    gm, gv, _, _ = self._simular_jogo(m, v, self.forca, rnd)
                    data = inicio + timedelta(days=7 * (r - 1), hours=k % 3)
                    partidas.append([r, to_utc_iso(data), m, v, gm, gv])
            historico[str(ano)] = {"times": {str(c): self.clubes[c]["nome"] for c in liga}, "partidas": partidas}
            tabela = classificar(_compactas_para_partidas(partidas), times=[self.clubes[c] for c in liga])
            fora = [c for c in self.clubes if c not in liga]
            sobem = sorted(fora, key=lambda c: -(sum(self.forca[c]) + rnd.gauss(0, 0.15)))[:4]
            liga = [l["time_id"] for l in tabela[:16]] + sobem
        self._serie_a_atual = liga
        return historico

    # ------------------------------------------------------------ elencos
    def _gerar_elenco(self, cid: int) -> list[dict]:
        rnd = random.Random(self.semente * 1000 + cid)
        elenco, usados = [], set()
        for i, pos in enumerate(POSICOES):
            while True:
                nome = f"{rnd.choice(NOMES)} {rnd.choice(SOBRENOMES)}"
                if nome not in usados:
                    usados.add(nome)
                    break
            elenco.append({"id": cid * 100 + i + 1, "nome": nome, "pos": pos,
                           "qualidade": rnd.random() + (0.6 if i in (0, 2, 3, 10, 11, 17, 18) else 0)})
        return elenco

    def _gerar_lesoes_e_vendas(self):
        rnd = self.rnd
        lesoes, vendas = [], []
        motivos = ["lesão muscular na coxa", "entorse no tornozelo", "lesão no joelho", "fratura no pé", "dores no adutor"]
        for cid in rnd.sample(self.ids, 8):
            jog = max((j for j in self.elenco[cid] if j["pos"] != "G"), key=lambda j: j["qualidade"] + rnd.random())
            inicio = self.agora - timedelta(days=rnd.randint(3, 25))
            lesoes.append({"time_id": cid, "jogador_id": jog["id"], "nome": jog["nome"], "motivo": rnd.choice(motivos),
                           "tipo": "fora", "inicio": inicio, "ate": (self.agora + timedelta(days=rnd.randint(6, 40))).date().isoformat()})
        # um goleiro titular lesionado, para mostrar o tratamento próprio do goleiro
        cid = rnd.choice([c for c in self.ids if c not in [l["time_id"] for l in lesoes]])
        gol = self.elenco[cid][0]
        lesoes.append({"time_id": cid, "jogador_id": gol["id"], "nome": gol["nome"], "motivo": "lesão no ombro",
                       "tipo": "fora", "inicio": self.agora - timedelta(days=4),
                       "ate": (self.agora + timedelta(days=20)).date().isoformat()})
        data_venda = self._data_rodada(15, 2, 12, 0)
        for cid in rnd.sample(self.ids, 5):
            jog = max((j for j in self.elenco[cid] if j["pos"] in ("M", "F")), key=lambda j: j["qualidade"])
            vendas.append({"time_id": cid, "jogador_id": jog["id"], "nome": jog["nome"],
                           "destino": rnd.choice(["FC Nordsee (ALE)", "Olympique Côte (FRA)", "Al Wahat (ARA)", "Porto Atlântico (POR)"]),
                           "data": data_venda.date().isoformat(), "tipo": "transferência", "quando": data_venda})
        return lesoes, vendas

    def _disponiveis(self, cid: int, quando: datetime) -> list[dict]:
        fora = {l["jogador_id"] for l in self.lesoes if l["time_id"] == cid and l["inicio"] <= quando}
        fora |= {v["jogador_id"] for v in self.vendas if v["time_id"] == cid and v["quando"] <= quando}
        return [j for j in self.elenco[cid] if j["id"] not in fora]

    def _escalacao(self, cid: int, quando: datetime, rnd: random.Random):
        disp = self._disponiveis(cid, quando)
        por_pos = lambda p, n: sorted((j for j in disp if j["pos"] == p), key=lambda j: -(j["qualidade"] + rnd.gauss(0, 0.25)))[:n]
        titulares = por_pos("G", 1) + por_pos("D", 4) + por_pos("M", 4) + por_pos("F", 2)
        reservas = [j for j in disp if j not in titulares and j["pos"] != "G"]
        rnd.shuffle(reservas)
        minutos = {j["id"]: 90 for j in titulares}
        entradas = []
        for sub in reservas[:3]:
            sai = rnd.choice([j for j in titulares[1:] if minutos[j["id"]] == 90])
            minuto = rnd.randint(55, 82)
            minutos[sai["id"]] = minuto
            minutos[sub["id"]] = 90 - minuto
            entradas.append(sub)
        return titulares, entradas, minutos

    # ------------------------------------------------------------ temporada atual
    def _data_rodada(self, rodada: int, dia_semana: int, hora: int, minuto: int) -> datetime:
        base = self.inicio + timedelta(days=7 * (rodada - 1))
        # base é sábado-feira de referência; desloca até o dia da semana pedido
        delta = (dia_semana - base.weekday()) % 7
        return (base + timedelta(days=delta)).replace(hour=hora, minute=minuto)

    def _gerar_temporada(self):
        ano = self.ano_corrente
        rnd = random.Random(self.semente + 77 + (ano - ULTIMA_COMPLETA))
        forca = self.forca
        rodadas = _tabela_rodadas(self.ids, rnd)
        partidas, jogadores = [], {}
        pid = (ano % 100) * 10000
        adiado = (12, 3)        # jogo adiado: sem data enquanto a temporada está em andamento
        fora_de_ordem = (8, 6)  # jogo da rodada 8 disputado depois da rodada 10
        em_andamento = 12 < self.rodada_alvo < TOTAL
        for r, jogos in enumerate(rodadas, start=1):
            for k, (m, v) in enumerate(jogos):
                pid += 1
                dia, hh, mm = HORARIOS[k]
                data = self._data_rodada(r, dia, hh, mm)
                if (r, k) == fora_de_ordem:
                    data = self._data_rodada(10, 2, 21, 30) + timedelta(days=3)
                if (r, k) == adiado:
                    # em andamento: remarcado para daqui a 10 dias; encerrada: jogado no meio da rodada 21
                    data = self.agora + timedelta(days=10, hours=3) if em_andamento else self._data_rodada(21, 2, 21, 30)
                status = STATUS_ENCERRADO if data + timedelta(minutes=110) <= self.agora else \
                    STATUS_AO_VIVO if data <= self.agora else STATUS_AGENDADO
                if (r, k) == adiado and em_andamento:
                    status = STATUS_ADIADO
                clube = self.clubes[m]
                p = nova_partida(pid, r, to_utc_iso(data), status, m, v, estadio=clube["estadio"],
                                 arbitro=f"{rnd.choice(NOMES)} {rnd.choice(SOBRENOMES)} (FIC)")
                if status in (STATUS_ENCERRADO, STATUS_AO_VIVO):
                    jogadores[pid] = self._preencher_partida(p, data, forca, rnd)
                partidas.append(p)
        return partidas, jogadores

    def _preencher_partida(self, p: dict, data: datetime, forca, rnd) -> list:
        m, v = p["mandante_id"], p["visitante_id"]
        gm, gv, lm, lv = self._simular_jogo(m, v, forca, rnd)
        ao_vivo = p["status"] == STATUS_AO_VIVO
        limite = 70 if ao_vivo else 95
        if ao_vivo:
            p["minuto"] = 70
        lados = {}
        for tid, gols, lam in ((m, gm, lm), (v, gv, lv)):
            tit, ent, minutos = self._escalacao(tid, data, rnd)
            lados[tid] = {"em_campo": tit + ent, "minutos": minutos, "gols": 0, "lam": lam, "gols_alvo": gols}
        eventos, stats_jog = [], {}
        for tid, lado in lados.items():
            adv = v if tid == m else m
            for _ in range(lado["gols_alvo"]):
                minuto = rnd.randint(1, 93)
                if minuto > limite:
                    continue
                lado["gols"] += 1
                if rnd.random() < 0.03:  # gol contra
                    autor = rnd.choice(lados[adv]["em_campo"][1:])
                    eventos.append({"tipo": "gol", "time_id": tid, "jogador": autor["nome"], "jogador_id": autor["id"],
                                    "minuto": minuto, "detalhe": "contra", "assistencia": None, "assistencia_id": None})
                    continue
                pesos = [PESO_GOL[j["pos"]] * (0.6 + j["qualidade"]) * lado["minutos"].get(j["id"], 0) for j in lado["em_campo"]]
                autor = rnd.choices(lado["em_campo"], weights=pesos)[0]
                assist = None
                if rnd.random() < 0.72:
                    outros = [j for j in lado["em_campo"] if j["id"] != autor["id"] and j["pos"] != "G"]
                    assist = rnd.choices(outros, weights=[1 + 2 * (j["pos"] == "M") + j["qualidade"] for j in outros])[0]
                eventos.append({"tipo": "gol", "time_id": tid, "jogador": autor["nome"], "jogador_id": autor["id"],
                                "minuto": minuto, "detalhe": "pênalti" if rnd.random() < 0.1 else "normal",
                                "assistencia": assist["nome"] if assist else None,
                                "assistencia_id": assist["id"] if assist else None})
                stats_jog.setdefault(autor["id"], [0, 0])[0] += 1
                if assist:
                    stats_jog.setdefault(assist["id"], [0, 0])[1] += 1
            for _ in range(_poisson(2.1 * limite / 95, rnd)):
                pesos = [PESO_CARTAO[j["pos"]] for j in lado["em_campo"]]
                alvo = rnd.choices(lado["em_campo"], weights=pesos)[0]
                eventos.append({"tipo": "amarelo", "time_id": tid, "jogador": alvo["nome"], "jogador_id": alvo["id"],
                                "minuto": rnd.randint(5, limite), "detalhe": "normal", "assistencia": None, "assistencia_id": None})
            if rnd.random() < 0.11 * limite / 95:
                alvo = rnd.choice(lado["em_campo"][1:])
                eventos.append({"tipo": "vermelho", "time_id": tid, "jogador": alvo["nome"], "jogador_id": alvo["id"],
                                "minuto": rnd.randint(20, limite), "detalhe": rnd.choice(["normal", "2º amarelo"]),
                                "assistencia": None, "assistencia_id": None})
        eventos.sort(key=lambda e: e["minuto"])
        p["eventos"] = eventos
        p["gols_mandante"], p["gols_visitante"] = lados[m]["gols"], lados[v]["gols"]
        est = {"mandante": estatistica_vazia(), "visitante": estatistica_vazia()}
        posse = max(32, min(68, round(50 + 40 * (lados[m]["lam"] - lados[v]["lam"]) / (lados[m]["lam"] + lados[v]["lam"]) + rnd.gauss(0, 4))))
        fator = limite / 95
        for lado_nome, tid in (("mandante", m), ("visitante", v)):
            lado = lados[tid]
            chutes = _poisson((5 + 5 * lado["lam"]) * fator, rnd) + lado["gols"]
            no_gol = min(chutes, lado["gols"] + _poisson((1.5 + 1.2 * lado["lam"]) * fator, rnd))
            est[lado_nome].update({
                "posse": posse if lado_nome == "mandante" else 100 - posse, "chutes": chutes, "chutes_no_gol": no_gol,
                "escanteios": _poisson(4.6 * fator, rnd), "faltas": _poisson(13 * fator, rnd),
                "amarelos": sum(1 for e in eventos if e["tipo"] == "amarelo" and e["time_id"] == tid),
                "vermelhos": sum(1 for e in eventos if e["tipo"] == "vermelho" and e["time_id"] == tid),
            })
        p["estatisticas"] = est
        p["detalhado"] = p["status"] == STATUS_ENCERRADO
        linhas = []
        for tid, lado in lados.items():
            titulares = {j["id"] for j in lado["em_campo"][:11]}
            for j in lado["em_campo"]:
                g, a = stats_jog.get(j["id"], [0, 0])
                linhas.append({"jogador_id": j["id"], "nome": j["nome"], "time_id": tid,
                               "minutos": lado["minutos"].get(j["id"], 0), "posicao": j["pos"],
                               "titular": j["id"] in titulares, "gols": g, "assistencias": a})
        return linhas

    # ------------------------------------------------------------ copas e forma externa
    def _jogo_copa(self, fase, data, a, b, nomes, forca_copa, rnd, status=None):
        status = status or (STATUS_ENCERRADO if data < self.agora else STATUS_AGENDADO)
        gm = gv = None
        if status == STATUS_ENCERRADO:
            fa, fb = forca_copa(a), forca_copa(b)
            gm, gv = _poisson(math.exp(MU + CASA / 2 + fa - fb), rnd), _poisson(math.exp(MU - CASA / 2 + fb - fa), rnd)
        return {"fase": fase, "data_utc": to_utc_iso(data), "status": status, "m_id": a, "m_nome": nomes[a],
                "v_id": b, "v_nome": nomes[b], "gm": gm, "gv": gv, "pen_m": None, "pen_v": None}

    def _copas_decididas(self) -> dict:
        """Temporada encerrada: as três copas já têm campeão e vice."""
        fortes = sorted(self.ids, key=lambda c: -sum(self.forca[c]))
        nomes = {cid: c["nome"] for cid, c in self.clubes.items()}

        def copa(chave, nome, campeao, vice, nome_c, nome_v):
            situ = {str(t): ("campeão" if t == campeao else "vice") for t in (campeao, vice) if isinstance(t, int)}
            return {"nome": nome, "status": "definido", "campeao": campeao, "vice": vice, "campeao_nome": nome_c,
                    "vice_nome": nome_v, "fase": "Final", "participantes": [], "chaveamento": None, "ida_e_volta": False,
                    "final_jogo_unico": chave != "copa_do_brasil", "jogos_restantes": 0, "situacao": situ, "fonte": "demo (fictício)"}

        self._jogos_copas = {}
        return {
            "libertadores": copa("libertadores", "Libertadores", fortes[1], "EXT", nomes[fortes[1]], ESTRANGEIROS[0][1]),
            "copa_do_brasil": copa("copa_do_brasil", "Copa do Brasil", fortes[6], "BR:Operário do Vale (Série B)",
                                   nomes[fortes[6]], "Operário do Vale (Série B)"),
            "sulamericana": copa("sulamericana", "Sul-Americana", "EXT", fortes[10], ESTRANGEIROS[5][1], nomes[fortes[10]]),
        }

    def _gerar_copas(self) -> dict:
        if self.rodada_alvo <= 0:  # pré-temporada: as copas do ano ainda não começaram
            self._jogos_copas = {}
            return {}
        if self.rodada_alvo >= TOTAL:
            return self._copas_decididas()
        rnd = random.Random(self.semente + 99)
        nomes = {cid: c["nome"] for cid, c in self.clubes.items()}
        nomes.update({e[0]: e[1] for e in ESTRANGEIROS})
        nomes[950] = "Operário do Vale (Série B)"
        elo_ext = {e[0]: e[2] for e in ESTRANGEIROS} | {950: 1450}
        forca_copa = lambda t: sum(self.forca[t]) / 2 if t in self.forca else (elo_ext.get(t, 1500) - 1500) / 600
        fortes = sorted(self.ids, key=lambda c: -sum(self.forca[c]))
        semana = lambda dias: self.agora - timedelta(days=dias)
        copas = {}

        def mata_mata(fase, pares, d1, d2, status2=None):
            jogos = []
            for a, b in pares:
                jogos.append(self._jogo_copa(fase, d1, a, b, nomes, forca_copa, rnd))
                jogos.append(self._jogo_copa(fase, d2, b, a, nomes, forca_copa, rnd, status2))
            return jogos

        def garantir_vencedor(jogos, quem):
            """Ajusta o placar do jogo de volta para o clube indicado avançar."""
            ida, volta = jogos
            ga = (ida["gm"] if ida["m_id"] == quem else ida["gv"]) + (volta["gm"] if volta["m_id"] == quem else volta["gv"])
            gb = (ida["gv"] if ida["m_id"] == quem else ida["gm"]) + (volta["gv"] if volta["m_id"] == quem else volta["gm"])
            if ga <= gb:
                if volta["m_id"] == quem:
                    volta["gm"] += gb - ga + 1
                else:
                    volta["gv"] += gb - ga + 1

        # Libertadores: quartas encerradas, semifinal marcada (rota indefinida)
        lib_br = fortes[:2] + fortes[5:7]
        quartas = [(lib_br[0], 905), (lib_br[1], 903), (901, lib_br[2]), (902, lib_br[3])]
        jogos_lib = []
        for a, b in quartas:
            par = mata_mata("Quarter-finals", [(a, b)], semana(11), semana(4))
            garantir_vencedor(par, a)
            jogos_lib += par
        semis = [(lib_br[0], 902), (901, lib_br[1])]
        jogos_lib += mata_mata("Semi-finals", semis, self.agora + timedelta(days=24), self.agora + timedelta(days=31))
        # Copa do Brasil: semifinal com um clube da Série B
        cdb = [fortes[3], fortes[9], fortes[12]]
        jogos_cdb = []
        quartas_cdb = [(cdb[0], fortes[14], cdb[0]), (cdb[1], 950, 950), (cdb[2], fortes[16], cdb[2]),
                       (fortes[18], fortes[4], fortes[4])]
        for a, b, vencedor in quartas_cdb:
            par = mata_mata("Quarter-finals", [(a, b)], semana(18), semana(10))
            garantir_vencedor(par, vencedor)
            jogos_cdb += par
        jogos_cdb += mata_mata("Semi-finals", [(cdb[0], cdb[2]), (fortes[4], 950)],
                               self.agora + timedelta(days=3), self.agora + timedelta(days=17))
        # Sul-Americana: quartas em andamento (rota desligada por padrão)
        sula_br = fortes[10]
        jogos_sula = mata_mata("Quarter-finals", [(sula_br, 906), (904, 903), (905, 901), (902, 904)][:2],
                               semana(5), self.agora + timedelta(days=9))
        ids = set(self.ids)
        elos = (self.config or {}).get("elo_externo", {})
        copas["libertadores"] = estado_copa("libertadores", jogos_lib, ids, elos.get("libertadores", 1650))
        copas["copa_do_brasil"] = estado_copa("copa_do_brasil", jogos_cdb, ids, elos.get("copa_do_brasil", 1450))
        copas["sulamericana"] = estado_copa("sulamericana", jogos_sula, ids, elos.get("sulamericana", 1550))
        for chave, comp in copas.items():
            comp["fonte"] = "demo (fictício)"
            for p in comp["participantes"]:
                if p["id"] in elo_ext:
                    p["elo"] = elo_ext[p["id"]]
        self._jogos_copas = {"Libertadores": jogos_lib, "Copa do Brasil": jogos_cdb, "Sul-Americana": jogos_sula}
        return copas

    def _forma(self, cid: int) -> list[dict]:
        rnd = random.Random(self.semente * 7 + cid)
        jogos = []
        for p in self._partidas:
            if p["status"] != STATUS_ENCERRADO or cid not in (p["mandante_id"], p["visitante_id"]):
                continue
            casa = p["mandante_id"] == cid
            gp, gc = (p["gols_mandante"], p["gols_visitante"]) if casa else (p["gols_visitante"], p["gols_mandante"])
            adv = p["visitante_id"] if casa else p["mandante_id"]
            jogos.append(self._linha_forma("Brasileirão Série A", p["data_utc"], self.clubes[adv]["nome"], adv, gp, gc, casa, True))
        for comp, lista in self._jogos_copas.items():
            for j in lista:
                if j["status"] != STATUS_ENCERRADO or cid not in (j["m_id"], j["v_id"]):
                    continue
                casa = j["m_id"] == cid
                gp, gc = (j["gm"], j["gv"]) if casa else (j["gv"], j["gm"])
                jogos.append(self._linha_forma(comp, j["data_utc"], j["v_nome"] if casa else j["m_nome"],
                                               j["v_id"] if casa else j["m_id"], gp, gc, casa, False))
        # rodadas anteriores da Copa do Brasil (fase 5 em diante) para quem não está nas copas acima
        if 0 < self.rodada_alvo < TOTAL and not any(j["competicao"] != "Brasileirão Série A" for j in jogos):
            for semanas in (5, 6):
                data = to_utc_iso(self.agora - timedelta(days=7 * semanas + 3))
                gp, gc = _poisson(1.3, rnd), _poisson(1.1, rnd)
                jogos.append(self._linha_forma("Copa do Brasil", data, "Adversário da Série B", None, gp, gc, rnd.random() < 0.5, False))
        jogos.sort(key=lambda j: j["data_utc"], reverse=True)
        return jogos[:7]

    @staticmethod
    def _linha_forma(comp, data_utc, adversario, adv_id, gp, gc, casa, brasileirao):
        return {"competicao": comp, "competicao_id": None, "data_utc": data_utc, "data": fmt_br(data_utc),
                "adversario": adversario, "adversario_id": adv_id, "gols_pro": gp, "gols_contra": gc,
                "mando": "casa" if casa else "fora", "resultado": resultado_letra(gp, gc), "brasileirao": brasileirao}

    # ------------------------------------------------------------ interface Provider
    def validar_temporada(self) -> dict:
        self.avisar("MODO DEMO: clubes, jogadores e resultados são fictícios.")
        return {"plano": "demo", "requisicoes_hoje": 0, "limite_dia": None}

    def times(self) -> list[dict]:
        return [{**self.clubes[c], "escudo_url": None} for c in self.ids]

    def baixar_escudo(self, time: dict) -> bytes | None:
        return escudo_geometrico(time["cores"], time["sigla"], semente=time["id"])

    def partidas(self, anteriores: list[dict], forcar: bool = False):
        return [dict(p) for p in self._partidas], dict(self._jogadores)

    def lesionados(self):
        if self.rodada_alvo >= TOTAL:  # temporada encerrada: ninguém "fora do próximo jogo"
            return []
        return [{k: v for k, v in l.items() if k != "inicio"} for l in self.lesoes]

    def vendidos(self, times):
        return [{k: v for k, v in s.items() if k != "quando"} for s in self.vendas if s["quando"] <= self.agora]

    def forma_externa(self, times):
        return {str(t["id"]): self._forma(t["id"]) for t in times}

    def competicoes_externas(self, ids_serie_a):
        return self._copas

    def historico(self, inicio: int, fim: int) -> dict:
        return {a: d for a, d in self._historico.items() if inicio <= int(a) <= fim}


def _compactas_para_partidas(linhas: list) -> list[dict]:
    from historico_temporadas import compactas_para_partidas
    return compactas_para_partidas(linhas)
