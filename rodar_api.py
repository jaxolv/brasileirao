"""Atualiza todos os dados do painel com um único comando.

A fonte é o banco SQLite do coletor FlashScore (FLASHSCORE_DB no .env): nada
é buscado na internet.

Uso:
  python rodar_api.py                          # temporada padrão (config/temporadas.json)
  python rodar_api.py --temporada 2026 2027    # várias temporadas: cada uma vai para data/<ano>/
  python rodar_api.py --temporada 2026 --reconstruir   # previsões rodada a rodada de um ano já jogado
  python rodar_api.py --demo                   # mundo fictício (2026 encerrada + 2027 em pré-temporada)
  python rodar_api.py --demo --demo-rodada 25  # mundo fictício com a temporada pela metade

Cada temporada fica em data/<ano>/; o seletor de ano do site lê data/temporadas.json.
As temporadas anteriores (base da régua histórica e do prior) ficam em
data/historico/<ano>.json, um arquivo leve por ano, baixado uma única vez.
Uma temporada que a API ainda não publicou (pré-temporada) é montada a partir
de config/temporadas.json, com tabela de jogos provisória.

Etapas (cada uma usa a anterior): ingestão → classificação → motor de vagas
→ força dos clubes → previsão das partidas → simulação → régua histórica →
combinação → prestação de contas (previsões congeladas).
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import time
from datetime import timedelta

from dotenv import load_dotenv

import utils
from classificacao import classificar
from competicoes import aplicar_overrides, copas_conhecidas
from desfalques import montar_desfalques
from escudos import atualizar_escudos, processar_imagem
from estatisticas import montar_estatisticas
from calendario import calendario_provisorio
from historico_temporadas import (construir as construir_historico, gravar_ano, gravar_controle, historico_anos,
                                  ler_controle, ler_historico, temporada_para_compacta)
from modelo import Insumos, Modelo
from previsoes import (acrescentar_snapshot, atualizar_previsoes, chave_dados, frequencias_mando,
                       novo_snapshot)
from modelo_rodadas import ARQUIVO as MODELO_RODADAS, guardar_rodada, ler_rodadas
from prob_historica import ALVOS, combinar, p_hist_atual, treinar_com_cache
from providers import ErroProvedor, LimiteDiarioAtingido, criar_provedor
from providers.flashscore import id_num
from simulacao import erro_monte_carlo, jogos_restantes, montar_base_simulacao, simular
from utils import (STATUS_AGENDADO, STATUS_ENCERRADO, TOTAL_RODADAS, data_path, fmt_br, load_config, local_day,
                   log, normalizar_nome, parse_iso, read_json, root_path, to_utc_iso, write_json)
from vagas import calcular_vagas, donos_das_competicoes, regras_da_temporada

def temporada_padrao() -> int:
    cfg = read_json(utils.config_path("temporadas.json"), {}) or {}
    return int(os.environ.get("TEMPORADA") or cfg.get("padrao") or 2027)


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Atualiza os dados do Painel do Brasileirão.")
    ap.add_argument("--temporada", type=int, nargs="+", default=None,
                    help="um ou mais anos (padrão: 'padrao' de config/temporadas.json)")
    ap.add_argument("--provedor", default="flashscore", choices=["flashscore"],
                    help="fonte de dados (banco local do coletor FlashScore)")
    ap.add_argument("--demo", action="store_true", help="gera uma temporada fictícia (sem chave)")
    ap.add_argument("--forcar", action="store_true", help="refaz tudo sem aproveitar os arquivos anteriores")
    ap.add_argument("--reconstruir", action="store_true",
                    help="recalcula previsões e probabilidades das rodadas passadas (rotulado retrospectivo)")
    ap.add_argument("--simulacoes", type=int, default=None, help="número de simulações (padrão: modelo.json)")
    ap.add_argument("--demo-rodada", type=int, default=None,
                    help="modo demo: rodada em que o 'agora' fictício está (0 = pré-temporada, 38 = encerrada)")
    ap.add_argument("--saida", default=None, help="pasta raiz dos dados (padrão: data/)")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args(argv)
    # em ordem crescente: o ano anterior, se rodado junto, vira histórico do seguinte
    args.temporadas = sorted(set(args.temporada or [temporada_padrao()]))
    return args


# ------------------------------------------------------------ utilitários de partidas

def aplicar_overrides_partidas(partidas: list[dict], overrides: dict) -> None:
    ajustes = {k: v for k, v in (overrides.get("partidas") or {}).items() if not k.startswith("_")}
    for p in partidas:
        ov = ajustes.get(str(p["id"]))
        if not ov:
            continue
        if ov.get("nova_data"):
            p["data_utc"] = to_utc_iso(parse_iso(ov["nova_data"]))
            p["data"], p["dia"] = fmt_br(p["data_utc"]), local_day(p["data_utc"])
        if ov.get("status"):
            p["status"] = ov["status"]
        if ov.get("mando"):
            p["mando_especial"] = ov["mando"]


def _correcoes_clubes(overrides: dict) -> list[tuple[str, dict]]:
    """Entradas de overrides.json → "clubes" (a chave é o id do clube ou o nome que a fonte usa)."""
    return [(str(k), v) for k, v in (overrides.get("clubes") or {}).items()
            if not str(k).startswith("_") and isinstance(v, dict)]


def _codigo_e_id(chave: str, id_clube) -> bool:
    """A chave é o código do FlashScore (ex.: 'UoAxb1Tq') deste clube? (vale também no histórico,
    que só guarda o id numérico)."""
    try:
        return re.fullmatch(r"[A-Za-z0-9]{8}", chave) is not None and id_num(chave) == int(id_clube)
    except (TypeError, ValueError):
        return False


def _correcao_do_clube(id_clube, nome_fonte: str, correcoes: list[tuple[str, dict]],
                       codigo_fonte: str | None = None) -> dict | None:
    """Casa pelo id (numérico ou o código do FlashScore); se não houver, pelo nome da fonte (sem acento/maiúsculas)."""
    for chave, dados in correcoes:
        if chave == str(id_clube) or (codigo_fonte and chave == codigo_fonte) or _codigo_e_id(chave, id_clube):
            return dados
    alvo = normalizar_nome(nome_fonte)
    for chave, dados in correcoes:
        if not chave.isdigit() and not _codigo_e_id(chave, id_clube) and normalizar_nome(chave) == alvo:
            return dados
    return None


def aplicar_correcoes_clubes(times: list[dict], overrides: dict) -> list[dict]:
    """Troca nome/sigla e anota o brasão próprio (arquivo local) dos clubes corrigidos à mão.
    Roda a cada atualização: a correção nunca é desfeita pela fonte de dados."""
    correcoes = _correcoes_clubes(overrides)
    if not correcoes:
        return times
    out = []
    for t in times:
        c = _correcao_do_clube(t["id"], t.get("nome", ""), correcoes, t.get("flashscore_id"))
        t = dict(t)
        if c:
            if c.get("nome"):
                t["nome"] = c["nome"]
            if c.get("sigla"):
                t["sigla"] = c["sigla"]
            if c.get("escudo"):
                t["escudo_arquivo"] = c["escudo"]
        out.append(t)
    return out


def renomear_historico(hist: dict, overrides: dict) -> dict:
    """Mesma correção de nomes nas temporadas anteriores (cópia: data/historico/ fica como veio da fonte)."""
    correcoes = _correcoes_clubes(overrides)
    if not correcoes:
        return hist
    out = {}
    for ano, dados in hist.items():
        nomes = {}
        for id_clube, nome in (dados.get("times") or {}).items():
            c = _correcao_do_clube(id_clube, nome, correcoes)
            nomes[id_clube] = (c or {}).get("nome") or nome
        out[ano] = {**dados, "times": nomes}
    return out


def calcular_rodada_atual(partidas: list[dict]) -> int:
    """Maior rodada com pelo menos metade dos jogos encerrados."""
    por_rodada: dict = {}
    for p in partidas:
        if p.get("rodada"):
            tot = por_rodada.setdefault(p["rodada"], [0, 0])
            tot[0] += 1
            tot[1] += p["status"] == STATUS_ENCERRADO
    feitas = [r for r, (n, enc) in por_rodada.items() if enc >= n / 2]
    return max(feitas) if feitas else 0


def proxima_rodada(partidas: list[dict]) -> int | None:
    pend = [p["rodada"] for p in partidas if p["status"] in (STATUS_AGENDADO, "ao_vivo") and p.get("rodada")]
    return min(pend) if pend else None


def partidas_ate_rodada(partidas: list[dict], r: int) -> list[dict]:
    """Visão do campeonato como estava ao fim da rodada r (para reconstruções)."""
    out = []
    for p in partidas:
        q = dict(p)
        if not (p["status"] == STATUS_ENCERRADO and (p.get("rodada") or 99) <= r):
            q.update(status=STATUS_AGENDADO, gols_mandante=None, gols_visitante=None, estatisticas=None, eventos=[])
        out.append(q)
    return out


def partidas_ate_data(partidas: list[dict], agora) -> list[dict]:
    """Só o que já tinha terminado em `agora` (o resto volta a ser 'agendado')."""
    out = []
    for p in partidas:
        q = p
        data = parse_iso(p.get("data_utc"))
        if p["status"] == STATUS_ENCERRADO and (data is None or data > agora):
            q = dict(p, status=STATUS_AGENDADO, gols_mandante=None, gols_visitante=None, estatisticas=None, eventos=[])
        out.append(q)
    return out


# ------------------------------------------------------------ pipeline

class Pipeline:
    def __init__(self, args, ano: int, provedor=None):
        self.args = args
        self.ano = ano
        utils.usar_temporada(ano)
        self.cfg_provedor = load_config("provedor.json")
        self.cfg_vagas = regras_da_temporada(load_config("vagas.json"), ano)
        self.cfg_modelo = load_config("modelo.json")
        self.cfg_temporadas = read_json(utils.config_path("temporadas.json"), {}) or {}
        self.overrides = read_json(utils.config_path("overrides.json"), {}) or {}
        nome = "demo" if args.demo else args.provedor
        self.provedor = provedor or criar_provedor(nome, ano, self.cfg_provedor, forcar=args.forcar, rodada_demo=args.demo_rodada)
        self.agora = self.provedor.agora
        self.modo = "demo" if args.demo else "real"
        self.avisos: list[str] = []
        self.inicio = time.time()
        self.provisoria = False

    # ---- helpers
    def ler(self, nome, padrao=None):
        return read_json(data_path(nome), padrao)

    def gravar(self, nome, dados, compacto=False):
        write_json(data_path(nome), dados, compact=compacto)

    def opcional(self, rotulo: str, funcao, padrao=None):
        """Etapas não essenciais: se falharem, o resto do painel continua."""
        try:
            resultado = funcao()
            return padrao if resultado is None else resultado
        except LimiteDiarioAtingido as exc:
            self.avisos.append(f"{rotulo}: cota da API esgotada ({exc}).")
        except ErroProvedor as exc:
            self.avisos.append(f"{rotulo}: {exc}")
        log.warning("%s: usando dados anteriores", rotulo)
        return padrao

    def ler_hist_prob(self) -> dict:
        """Snapshots de probabilidades já gravados, só se forem desta temporada, modo e fonte
        (outra fonte tem outros ids de clubes: os snapshots antigos não servem)."""
        hist_prob = self.ler("historico_probabilidades.json", {}) or {}
        if (hist_prob.get("temporada"), hist_prob.get("modo"), hist_prob.get("provedor")) != (self.ano, self.modo, self.provedor.nome):
            return {}
        return hist_prob

    # ---- etapas
    def executar(self) -> dict:
        a = self.args
        log.info("== Temporada %s | provedor %s | modo %s ==", self.ano, self.provedor.nome, self.modo)
        info, publicada = self.validar()

        meta_ant = self.ler("meta.json", {}) or {}
        mesma_base = meta_ant.get("temporada") == self.ano and meta_ant.get("provedor") == self.provedor.nome
        times = self.provedor.times() if publicada else []
        if len(times) < 20:
            times = self.times_pre_temporada()
        times = aplicar_correcoes_clubes(times, self.overrides)  # nomes/siglas/brasões corrigidos à mão
        times = sorted(times, key=lambda t: t["nome"])
        self.times = times
        self.atualizar_escudos(times)
        self.gravar("times.json", [{k: v for k, v in t.items() if k not in ("escudo_url", "escudo_arquivo")} for t in times])

        anteriores = (self.ler("partidas.json", []) or []) if mesma_base and not a.forcar else []
        anteriores = [p for p in anteriores if not p.get("provisoria")]
        partidas, jogadores_novos = self.provedor.partidas(anteriores, a.forcar) if publicada else ([], {})
        if not partidas:
            cfg_ano = (self.cfg_temporadas.get("anos") or {}).get(str(self.ano)) or {}
            partidas = calendario_provisorio(times, self.ano, cfg_ano.get("inicio_previsto"))
            self.provisoria = True
            self.avisos.append("Tabela de jogos PROVISÓRIA: a base de dados ainda não tem jogos de "
                               f"{self.ano}. As chances usam um turno e returno genérico e mudam um pouco quando a "
                               "tabela oficial sair.")
        aplicar_overrides_partidas(partidas, self.overrides)
        partidas.sort(key=lambda p: ((p.get("rodada") or 99), p.get("data_utc") or ""))
        self.partidas = partidas
        jogadores = (self.ler("jogadores_partidas.json", {}) or {}) if mesma_base and not a.forcar else {}
        jogadores.update({str(k): v for k, v in jogadores_novos.items()})
        self.gravar("partidas.json", partidas, compacto=True)
        self.gravar("jogadores_partidas.json", jogadores, compacto=True)
        ha_jogos = any(p["status"] == STATUS_ENCERRADO for p in partidas)

        est = self.opcional("Estatísticas", lambda: montar_estatisticas(partidas, self.provedor, times), {}) if ha_jogos else {}
        self.gravar("artilheiros.json", {"jogadores": est.get("artilheiros", []), "fonte": est.get("fonte")})
        self.gravar("assistencias.json", {"jogadores": est.get("assistencias", []), "fonte": est.get("fonte")})
        self.gravar("cartoes.json", est.get("cartoes", {"jogadores": {}, "times": []}))

        forma = self.opcional("Forma em outras competições", lambda: self.provedor.forma_externa(times),
                              self.ler("forma_externa.json", {}) if mesma_base else {})
        self.gravar("forma_externa.json", forma)
        lesionados = self.opcional("Lesionados", self.provedor.lesionados, []) if publicada else []
        vendidos = self.opcional("Transferências", lambda: self.provedor.vendidos(times), [])
        desfalques = montar_desfalques(times, partidas, lesionados, vendidos, self.overrides)
        self.gravar("desfalques.json", desfalques)
        ids = {t["id"] for t in times}
        comps = {}
        if publicada:
            comps = self.opcional("Competições externas", lambda: self.provedor.competicoes_externas(ids),
                                  self.ler("competicoes_externas.json", {}) if mesma_base else {})
        comps = aplicar_overrides(comps or {}, self.overrides, self.ano)
        self.gravar("competicoes_externas.json", comps)

        historico = self.atualizar_historico()
        validacao = self.validar_classificacao(partidas, times) if ha_jogos else {"status": "sem jogos ainda"}

        self.rodada_atual = calcular_rodada_atual(partidas)
        insumos = Insumos(partidas=partidas, historico=historico, temporada=self.ano, agora=self.agora, times=times,
                          forma_externa=forma, desfalques=desfalques, jogadores_partidas=jogadores,
                          overrides=self.overrides, capacidades=self.provedor.capacidades,
                          h2h_api=self.confrontos_api(partidas) if publicada else {})
        modelo = Modelo(self.cfg_modelo).ajustar(insumos)
        self.base_mandante = frequencias_mando(historico)

        registro = self.ler("historico_previsoes.json", {"registros": [], "versoes": {}}) if mesma_base else None
        if a.demo or a.reconstruir:
            registro = self.reconstruir(partidas, historico, times, comps, registro)
        prox = proxima_rodada(partidas)
        registro = atualizar_previsoes(registro, partidas, modelo, self.agora, self.base_mandante,
                                       rodada_limite=(prox or 0) + 1)
        self.gravar("historico_previsoes.json", registro, compacto=True)

        saida = self.simular_e_registrar(modelo, partidas, times, comps, self.rodada_atual, self.agora,
                                         reconstruido=False, n=a.simulacoes or self.cfg_modelo["simulacao"]["n"])
        self.gravar("modelo_saida.json", saida, compacto=True)
        self.guardar_modelo_da_rodada(saida, partidas, self.rodada_atual, reconstruido=False)
        self.guardar_como_historico(partidas, times)
        return self.gravar_meta(info, validacao, modelo)

    # ---- validação da temporada (e pré-temporada)
    def validar(self) -> tuple[dict, bool]:
        """(informações do plano, temporada publicada na fonte?)."""
        try:
            return self.provedor.validar_temporada(), True
        except LimiteDiarioAtingido:
            raise
        except ErroProvedor as exc:
            if str(self.ano) not in (self.cfg_temporadas.get("anos") or {}):
                raise
            log.warning("%s", exc)
            log.info("Temporada %s ainda não publicada: montando a pré-temporada a partir de config/temporadas.json", self.ano)
            return {"plano": None, "requisicoes_hoje": None, "limite_dia": None}, False

    def times_pre_temporada(self) -> list[dict]:
        """Os 20 clubes de uma temporada que a fonte ainda não publicou:
        clubes da temporada-base − os que saem + os que entram (config/temporadas.json)."""
        cfg = (self.cfg_temporadas.get("anos") or {}).get(str(self.ano))
        if not cfg:
            raise ErroProvedor(f"A fonte de dados ainda não tem os clubes de {self.ano} e não há descrição dessa temporada "
                               "em config/temporadas.json (veja o exemplo de 2027).")
        base = int(cfg.get("base", self.ano - 1))
        times_base = self.times_de_temporada(base)
        saem = [resolver_clube(x, times_base, f"Série A {base}") for x in cfg.get("saem", [])]
        serie_b = []
        if cfg.get("entram"):
            serie_b = self.provedor.times_liga("serie_b", int(cfg.get("serie_b_de", base)))
        entram = [resolver_clube(x, serie_b, f"Série B {cfg.get('serie_b_de', base)}") for x in cfg.get("entram", [])]
        ids_saem = {t["id"] for t in saem}
        times = [t for t in times_base if t["id"] not in ids_saem] + entram
        if len(times) != 20:
            raise ErroProvedor(f"A pré-temporada {self.ano} ficou com {len(times)} clubes (esperado: 20). Confira 'saem' e "
                               "'entram' em config/temporadas.json.")
        log.info("Pré-temporada %s: saem %s; entram %s", self.ano, ", ".join(t["nome"] for t in saem),
                 ", ".join(t["nome"] for t in entram))
        return times

    def times_de_temporada(self, ano: int) -> list[dict]:
        """Clubes de uma temporada: da pasta data/<ano>/ (se gerada com a mesma fonte) ou da API."""
        meta = read_json(root_path(f"{ano}/meta.json"), {}) or {}
        locais = read_json(root_path(f"{ano}/times.json"), []) or []
        if meta.get("provedor") == self.provedor.nome and len(locais) == 20:
            return [dict(t) for t in locais]
        return self.provedor.times_liga("serie_a", ano)

    def atualizar_escudos(self, times: list[dict]) -> None:
        """data/escudos.json é um só para todos os anos (o clube que volta à Série A
        reaproveita o brasão). Fontes diferentes têm ids diferentes: não misturar."""
        atuais = read_json(root_path("escudos.json"), {}) or {}
        if atuais.get("_provedor") != self.provedor.nome:
            atuais = {}
        atuais.pop("_provedor", None)
        escudos = atualizar_escudos(times, self.provedor, atuais)
        for t in times:  # brasão próprio (config/overrides.json) sempre vence o da fonte
            if t.get("escudo_arquivo"):
                caminho = utils.ROOT / t["escudo_arquivo"]
                uri = processar_imagem(caminho.read_bytes()) if caminho.is_file() else None
                if uri:
                    escudos[str(t["id"])] = uri
                else:
                    self.avisos.append(f"Brasão de {t['nome']} não aplicado: '{t['escudo_arquivo']}' não existe "
                                       "ou não é uma imagem PNG/JPG/WebP.")
        write_json(root_path("escudos.json"), {"_provedor": self.provedor.nome, **escudos}, compact=True)

    # ---- histórico de temporadas
    def atualizar_historico(self) -> dict:
        """Temporadas anteriores ao ano escolhido, uma por arquivo em data/historico/.
        Ordem de busca: arquivo já salvo → temporada gerada pelo próprio painel (data/<ano>/)
        → API (uma chamada por ano, só na primeira vez)."""
        cfg = self.cfg_provedor["historico"]
        nome = self.provedor.nome
        hist = ler_historico(nome)
        controle = ler_controle().get(nome, {})
        faltando = [ano for ano in range(cfg["inicio"], self.ano) if str(ano) not in hist]
        for ano in list(faltando):
            meta = read_json(root_path(f"{ano}/meta.json"), {}) or {}
            if meta.get("provedor") != nome:
                continue
            compacta = temporada_para_compacta(read_json(root_path(f"{ano}/partidas.json"), []) or [],
                                               read_json(root_path(f"{ano}/times.json"), []) or [])
            if compacta:
                gravar_ano(ano, compacta, nome, "painel")
                hist[str(ano)] = compacta
                faltando.remove(ano)
        faltando = [ano for ano in faltando if time.time() - controle.get(str(ano), 0) > 7 * 86400]
        if faltando:
            novos = self.opcional("Histórico de temporadas",
                                  lambda: self.provedor.historico(min(faltando), max(faltando)), {})
            for ano, dados in novos.items():
                gravar_ano(ano, dados, nome, nome)
                hist[str(ano)] = dados
            for ano in faltando:
                if str(ano) not in novos:
                    controle[str(ano)] = time.time()  # tenta de novo só daqui a uma semana
            todos = ler_controle()
            todos[nome] = controle
            gravar_controle(todos)
        hist = renomear_historico({k: v for k, v in hist.items() if int(k) < self.ano}, self.overrides)
        temporadas, avisos = construir_historico(hist, cfg.get("temporada_atipica"))
        self.avisos += avisos
        self.historico_temporadas = temporadas
        self.gravar("historico_temporadas.json", temporadas, compacto=True)
        anos = [a for a in range(self.ano - 3, self.ano)]
        self.gravar("historico_anos.json", historico_anos(hist, anos))
        return hist

    def guardar_como_historico(self, partidas, times) -> None:
        """Temporada encerrada vira histórico das seguintes (sem gastar chamada à API)."""
        compacta = temporada_para_compacta(partidas, times)
        if compacta:
            gravar_ano(self.ano, compacta, self.provedor.nome, "painel")

    def validar_classificacao(self, partidas, times) -> dict:
        oficial = self.opcional("Classificação oficial", self.provedor.classificacao_oficial, None)
        if not oficial:
            return {"status": "sem tabela oficial para comparar"}
        minha = {l["time_id"]: l for l in classificar(partidas, None, times)}
        divergencias = []
        for o in oficial:
            l = minha.get(o["time_id"])
            if l and (l["pos"] != o["pos"] or l["P"] != o["P"]):
                divergencias.append({"time_id": o["time_id"], "minha_pos": l["pos"], "oficial_pos": o["pos"],
                                     "meus_pontos": l["P"], "pontos_oficiais": o["P"], "criterio": l["criterio"]})
        if divergencias:
            self.avisos.append(f"{len(divergencias)} posição(ões) diferente(s) da tabela do provedor: veja meta.json "
                               "(normalmente explicadas pelo critério de desempate ou atraso de atualização).")
        return {"status": "ok" if not divergencias else "divergente", "divergencias": divergencias}

    def confrontos_api(self, partidas) -> dict:
        """Retrospecto via API só para a próxima rodada (economiza cota); o resto é calculado do histórico."""
        if not self.provedor.capacidades.get("confronto_direto") or self.provedor.nome == "demo":
            return {}
        prox = proxima_rodada(partidas)
        out = {}
        for p in partidas:
            if p.get("rodada") != prox:
                continue
            chave = "-".join(str(x) for x in sorted((p["mandante_id"], p["visitante_id"])))
            res = self.opcional("Confronto direto", lambda: self.provedor.confronto_direto(p["mandante_id"], p["visitante_id"]), None)
            if res:
                out[chave] = res
        return out

    # ---- simulação, régua histórica e combinação
    def simular_e_registrar(self, modelo, partidas, times, comps, rodada, agora, reconstruido, n, gravar_snapshot=True):
        base = montar_base_simulacao(partidas, times, modelo, self.cfg_vagas, comps)
        restantes = jogos_restantes(partidas)
        encerradas = [p for p in partidas if p["status"] == STATUS_ENCERRADO]
        saida = modelo.saida(restantes, encerradas)
        jogos = []
        for p in restantes:
            lm, lv = modelo.lambdas(saida["partidas"][str(p["id"])]["c"])
            jogos.append({"id": p["id"], "m": p["mandante_id"], "v": p["visitante_id"], "lm": lm, "lv": lv})
        t0 = time.time()
        sim = simular(base, jogos, self.cfg_vagas, n=n, semente=self.cfg_modelo["simulacao"].get("semente"))
        log.info("Rodada %s: %d simulações em %.1fs", rodada, n, time.time() - t0)
        tabela = classificar(partidas, None, times)
        anterior = self.ler("modelo_historico.json")
        modelo_hist = treinar_com_cache(self.historico_temporadas, self.cfg_modelo["historico_prob"], anterior, self.provedor.nome)
        if modelo_hist and modelo_hist is not anterior:
            self.gravar("modelo_historico.json", modelo_hist, compacto=True)
        p_hist = p_hist_atual(modelo_hist, tabela) if rodada >= 1 else {}
        comb_cfg = self.cfg_modelo["combinacao"]
        combinados = {}
        for tid, c in sim["clubes"].items():
            h = p_hist.get(tid)
            combinados[tid] = {alvo: round(combinar(c[alvo], h[alvo][0] if h else None, comb_cfg[alvo]), 4) for alvo in ALVOS}
        if gravar_snapshot:
            hist_prob = self.ler_hist_prob()
            hist_prob.update(temporada=self.ano, modo=self.modo, provedor=self.provedor.nome)
            snap = novo_snapshot(rodada, agora, modelo.versao, sim, p_hist, combinados, tabela,
                                 chave_dados(partidas, modelo.versao), reconstruido, self.modo)
            if acrescentar_snapshot(hist_prob, snap):
                log.info("Snapshot de probabilidades acrescentado (rodada %s)", rodada)
            self.gravar("historico_probabilidades.json", hist_prob, compacto=True)
        donos = donos_das_competicoes(self.cfg_vagas, comps)
        saida["simulacao_base"] = base
        saida["simulacao_atual"] = {
            "n": sim["n"], "clubes": sim["clubes"], "p_hist": p_hist, "p_final": combinados,
            "erro_mc_50": round(erro_monte_carlo(0.5, sim["n"]), 2), "combinacao": comb_cfg,
            "n_temporadas_hist": (modelo_hist or {}).get("n_temporadas", 0),
            "n_eventos_hist": (modelo_hist or {}).get("n_eventos", {}),
        }
        saida["vagas_atuais"] = calcular_vagas([l["time_id"] for l in tabela], self.cfg_vagas, donos)
        saida["gerado_em"] = to_utc_iso(agora)
        saida["rodada"] = rodada
        return saida

    def ler_modelo_rodadas(self) -> dict:
        return ler_rodadas(self.ler(MODELO_RODADAS), self.ano, self.modo, self.provedor.nome)

    def guardar_modelo_da_rodada(self, saida, partidas, rodada, reconstruido) -> None:
        """Guarda o modelo como estava após a rodada (o site usa quando a pessoa escolhe uma rodada passada)."""
        rodadas = self.ler_modelo_rodadas()
        if guardar_rodada(rodadas, saida, partidas, rodada, reconstruido):
            self.gravar(MODELO_RODADAS, rodadas, compacto=True)

    def reconstruir(self, partidas, historico, times, comps, registro, completar=False):
        """Recalcula as rodadas passadas usando só o que se sabia em cada uma.

        `completar`: não cria outra versão das previsões de jogos que já têm previsão registrada.

        No modo demo isso simula a temporada sendo acompanhada desde o início
        (os resultados fictícios só são 'revelados' depois de cada previsão).
        Com dados reais, tudo fica rotulado como reconstruído (retrospectivo)."""
        rotulo = self.modo != "demo"
        hist_prob = self.ler_hist_prob()
        ja_tem = {s["rodada"] for s in hist_prob.get("snapshots", [])}
        versao = Modelo(self.cfg_modelo).versao
        tem_modelo = {int(r) for r, d in self.ler_modelo_rodadas()["rodadas"].items() if d["versao"] == versao}
        n = self.cfg_modelo["simulacao"]["n_reconstrucao"]
        if self.args.simulacoes:
            n = min(n, self.args.simulacoes)
        registro = registro or {"registros": [], "versoes": {}}
        ja_previstos = {x["partida_id"] for x in registro["registros"]} if completar else set()
        reais = {p["id"]: p for p in partidas}
        for r in range(0, self.rodada_atual):
            vista = partidas_ate_rodada(partidas, r)
            datas = [parse_iso(p["data_utc"]) for p in vista if p["status"] == STATUS_ENCERRADO and p.get("data_utc")]
            agora_r = (max(datas) + timedelta(hours=3)) if datas else \
                min(parse_iso(p["data_utc"]) for p in partidas if p.get("data_utc")) - timedelta(days=2)
            # jogo atrasado (ex.: da rodada 8 disputado depois da 10) não pode empurrar o "agora"
            # para depois do início da rodada seguinte: a previsão é sempre de antes do apito
            inicio_prox = [parse_iso(p["data_utc"]) for p in partidas
                           if p.get("rodada") == r + 1 and p["status"] == STATUS_ENCERRADO and p.get("data_utc")]
            if inicio_prox:
                agora_r = min(agora_r, min(inicio_prox) - timedelta(hours=1))
            conhecidas = partidas_ate_data(vista, agora_r)
            # só jogos que já aconteceram de verdade: os futuros recebem a previsão "ao vivo" normal
            proximas = [p for p in conhecidas if p.get("rodada") == r + 1 and reais[p["id"]]["status"] == STATUS_ENCERRADO
                        and p["id"] not in ja_previstos]
            simular_rodada = r >= 1 and (r not in ja_tem or r not in tem_modelo)
            if not proximas and not simular_rodada:
                continue  # nada falta nesta rodada
            ins = Insumos(partidas=conhecidas, historico=historico, temporada=self.ano, agora=agora_r, times=times,
                          forma_externa={}, desfalques={}, jogadores_partidas=self._jogadores_ate(conhecidas),
                          overrides=self.overrides, capacidades=self.provedor.capacidades, retrospectivo=True)
            modelo = Modelo(self.cfg_modelo).ajustar(ins)
            registro = atualizar_previsoes(registro, proximas, modelo, agora_r, self.base_mandante,
                                           reconstruido=rotulo, gerado_em=agora_r)
            if simular_rodada:
                saida = self.simular_e_registrar(modelo, vista, times, copas_conhecidas(comps, local_day(agora_r)), r, agora_r,
                                                 reconstruido=rotulo, n=n, gravar_snapshot=r not in ja_tem)
                self.guardar_modelo_da_rodada(saida, vista, r, reconstruido=rotulo)
        return registro

    def _jogadores_ate(self, vista) -> dict:
        encerradas = {str(p["id"]) for p in vista if p["status"] == STATUS_ENCERRADO}
        todos = self.ler("jogadores_partidas.json", {}) or {}
        return {k: v for k, v in todos.items() if k in encerradas}

    def status_temporada(self) -> str:
        enc = sum(1 for p in self.partidas if p["status"] == STATUS_ENCERRADO)
        if enc == 0:
            return "pre_temporada"
        return "encerrada" if enc >= len(self.partidas) and enc >= 380 else "em_andamento"

    def gravar_meta(self, info, validacao, modelo) -> dict:
        p = self.provedor
        avisos = list(dict.fromkeys(p.avisos + self.avisos))
        cfg_ano = (self.cfg_temporadas.get("anos") or {}).get(str(self.ano)) or {}
        meta = {
            "temporada": self.ano, "provedor": p.nome, "modo": self.modo,
            "status_temporada": self.status_temporada(), "tabela_provisoria": self.provisoria,
            "inicio_previsto": cfg_ano.get("inicio_previsto") if self.provisoria else None,
            "atualizado_em": fmt_br(utils.now_utc()), "atualizado_em_iso": to_utc_iso(utils.now_utc()),
            "agora_referencia": to_utc_iso(self.agora), "agora_referencia_br": fmt_br(self.agora),
            "rodada_atual": self.rodada_atual, "proxima_rodada": proxima_rodada(self.partidas),
            "total_rodadas": TOTAL_RODADAS, "requisicoes_usadas": p.requisicoes,
            "requisicoes_por_endpoint": p.requisicoes_por_endpoint, "plano": info.get("plano"),
            "uso_api_hoje": info.get("requisicoes_hoje"), "limite_api_dia": info.get("limite_dia"),
            "capacidades": p.capacidades, "avisos": avisos, "validacao_classificacao": validacao,
            "versao_modelo": modelo.versao, "duracao_seg": round(time.time() - self.inicio, 1),
        }
        self.gravar("meta.json", meta)
        log.info("Requisições nesta execução: %d %s", p.requisicoes, p.requisicoes_por_endpoint or "")
        for aviso in avisos:
            log.warning("Aviso: %s", aviso)
        log.info("Concluído em %.1fs. Rodada atual: %s", meta["duracao_seg"], self.rodada_atual)
        return meta


def resolver_clube(item, candidatos: list[dict], onde: str) -> dict:
    """Acha um clube pelo id ou pelo nome (sem acento/maiúsculas; aceita nome parcial)."""
    if isinstance(item, int) or (isinstance(item, str) and item.isdigit()):
        achados = [t for t in candidatos if t["id"] == int(item)]
    else:
        alvo = normalizar_nome(item)
        achados = [t for t in candidatos if normalizar_nome(t["nome"]) == alvo]
        if not achados:
            achados = [t for t in candidatos if alvo in normalizar_nome(t["nome"]) or normalizar_nome(t["nome"]) in alvo]
    if len(achados) != 1:
        nomes = ", ".join(sorted(t["nome"] for t in candidatos)) or "(lista vazia)"
        motivo = "não encontrado" if not achados else "ambíguo (" + ", ".join(t["nome"] for t in achados) + ")"
        raise ErroProvedor(f"Clube '{item}' {motivo} na {onde}. Use o nome exato ou o id. Clubes disponíveis: {nomes}")
    return dict(achados[0])


# ------------------------------------------------------------ índice dos anos (seletor do site)

def atualizar_indice(metas: list[dict]) -> dict:
    """data/temporadas.json: anos disponíveis no site. Anos gerados com outra fonte
    (ex.: demo × dados reais) saem do seletor, porque os clubes não batem."""
    if not metas:
        return {}
    caminho = root_path("temporadas.json")
    indice = read_json(caminho, {}) or {}
    fonte = (metas[-1]["modo"], metas[-1]["provedor"])
    anos = {}
    if (indice.get("modo"), indice.get("provedor")) == fonte:
        anos = {str(a["ano"]): a for a in indice.get("anos", [])}
    elif indice.get("anos"):
        log.warning("Os anos %s eram de outra fonte (%s) e saíram do seletor; rode-os de novo se quiser vê-los.",
                    ", ".join(str(a["ano"]) for a in indice["anos"]), indice.get("provedor"))
    for meta in metas:
        partidas = read_json(root_path(f"{meta['temporada']}/partidas.json"), []) or []
        times = read_json(root_path(f"{meta['temporada']}/times.json"), []) or []
        campeao = None
        if meta["status_temporada"] == "encerrada":
            tabela = classificar(partidas, None, times)
            campeao = tabela[0]["nome"] if tabela else None
        anos[str(meta["temporada"])] = {
            "ano": meta["temporada"], "status": meta["status_temporada"], "rodada_atual": meta["rodada_atual"],
            "tabela_provisoria": meta.get("tabela_provisoria", False), "campeao": campeao,
            "atualizado_em": meta["atualizado_em"],
        }
    lista = sorted(anos.values(), key=lambda a: a["ano"])
    cfg = read_json(utils.config_path("temporadas.json"), {}) or {}
    padrao = cfg.get("padrao")
    if str(padrao) not in anos:
        padrao = lista[-1]["ano"]
    indice = {"padrao": int(padrao), "modo": fonte[0], "provedor": fonte[1], "anos": lista}
    write_json(caminho, indice)
    return indice


def main(argv=None) -> int:
    load_dotenv()
    args = parse_args(argv)
    utils.setup_logging(args.verbose)
    if args.saida:
        utils.set_data_root(args.saida)
    metas = []
    codigo = 0
    for ano in args.temporadas:
        try:
            metas.append(Pipeline(args, ano).executar())
        except LimiteDiarioAtingido as exc:
            log.error("Temporada %s: limite da fonte atingido: %s. Os dados anteriores foram mantidos.", ano, exc)
            codigo = 2
        except ErroProvedor as exc:
            log.error("Temporada %s: %s", ano, exc)
            codigo = codigo or 1
    atualizar_indice(metas)
    return codigo


if __name__ == "__main__":
    sys.exit(main())
