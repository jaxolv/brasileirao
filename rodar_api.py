"""Atualiza todos os dados do painel com um único comando.

Uso:
  python rodar_api.py                     # temporada configurada (2027), provedor API-Football
  python rodar_api.py --temporada 2026    # temporada anterior, para testar o site
  python rodar_api.py --demo              # temporada fictícia, sem chave nem internet
  python rodar_api.py --provedor football_data
  python rodar_api.py --forcar            # ignora o cache
  python rodar_api.py --reconstruir       # recalcula rodadas passadas (rotulado como retrospectivo)

Etapas (cada uma usa a anterior): ingestão → classificação → motor de vagas
→ força dos clubes → previsão das partidas → simulação → régua histórica →
combinação → prestação de contas (previsões congeladas).
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import timedelta

from dotenv import load_dotenv

import utils
from classificacao import classificar
from competicoes import aplicar_overrides
from desfalques import montar_desfalques
from escudos import atualizar_escudos
from estatisticas import montar_estatisticas
from historico_temporadas import construir as construir_historico, historico_anos
from modelo import Insumos, Modelo
from previsoes import (acrescentar_snapshot, atualizar_previsoes, chave_dados, frequencias_mando,
                       novo_snapshot)
from prob_historica import ALVOS, combinar, p_hist_atual, treinar_com_cache
from providers import ErroProvedor, LimiteDiarioAtingido, criar_provedor
from simulacao import erro_monte_carlo, jogos_restantes, montar_base_simulacao, simular
from utils import (STATUS_AGENDADO, STATUS_ENCERRADO, TOTAL_RODADAS, data_path, fmt_br, load_config, local_day,
                   log, parse_iso, read_json, to_utc_iso, write_json)
from vagas import calcular_vagas, donos_das_competicoes

TEMPORADA_PADRAO = 2027


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Atualiza os dados do Painel do Brasileirão.")
    ap.add_argument("--temporada", type=int, default=int(os.environ.get("TEMPORADA", TEMPORADA_PADRAO)))
    ap.add_argument("--provedor", default=os.environ.get("PROVEDOR", "api_football"),
                    choices=["api_football", "football_data"])
    ap.add_argument("--demo", action="store_true", help="gera uma temporada fictícia (sem chave)")
    ap.add_argument("--forcar", action="store_true", help="ignora o cache e busca tudo de novo")
    ap.add_argument("--reconstruir", action="store_true",
                    help="recalcula previsões e probabilidades das rodadas passadas (rotulado retrospectivo)")
    ap.add_argument("--simulacoes", type=int, default=None, help="número de simulações (padrão: modelo.json)")
    ap.add_argument("--saida", default=None, help="pasta de saída (padrão: data/)")
    ap.add_argument("--verbose", action="store_true")
    return ap.parse_args(argv)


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


# ------------------------------------------------------------ pipeline

class Pipeline:
    def __init__(self, args):
        self.args = args
        self.cfg_provedor = load_config("provedor.json")
        self.cfg_vagas = load_config("vagas.json")
        self.cfg_modelo = load_config("modelo.json")
        self.overrides = read_json(utils.config_path("overrides.json"), {}) or {}
        nome = "demo" if args.demo else args.provedor
        self.provedor = criar_provedor(nome, args.temporada, self.cfg_provedor, forcar=args.forcar)
        self.agora = self.provedor.agora
        self.modo = "demo" if args.demo else "real"
        self.avisos: list[str] = []
        self.inicio = time.time()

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

    # ---- etapas
    def executar(self) -> None:
        a = self.args
        log.info("== Temporada %s | provedor %s | modo %s ==", a.temporada, self.provedor.nome, self.modo)
        info = self.provedor.validar_temporada()

        meta_ant = self.ler("meta.json", {}) or {}
        mesma_base = meta_ant.get("temporada") == a.temporada and meta_ant.get("provedor") == self.provedor.nome
        times = sorted(self.provedor.times(), key=lambda t: t["nome"])
        self.times = times
        escudos = atualizar_escudos(times, self.provedor, self.ler("escudos.json", {}) if mesma_base else {})
        self.gravar("escudos.json", escudos, compacto=True)
        self.gravar("times.json", [{k: v for k, v in t.items() if k != "escudo_url"} for t in times])

        anteriores = (self.ler("partidas.json", []) or []) if mesma_base and not a.forcar else []
        partidas, jogadores_novos = self.provedor.partidas(anteriores, a.forcar)
        aplicar_overrides_partidas(partidas, self.overrides)
        partidas.sort(key=lambda p: ((p.get("rodada") or 99), p.get("data_utc") or ""))
        self.partidas = partidas
        jogadores = (self.ler("jogadores_partidas.json", {}) or {}) if mesma_base and not a.forcar else {}
        jogadores.update({str(k): v for k, v in jogadores_novos.items()})
        self.gravar("partidas.json", partidas, compacto=True)
        self.gravar("jogadores_partidas.json", jogadores, compacto=True)

        est = self.opcional("Estatísticas", lambda: montar_estatisticas(partidas, self.provedor, times), {})
        self.gravar("artilheiros.json", {"jogadores": est.get("artilheiros", []), "fonte": est.get("fonte")})
        self.gravar("assistencias.json", {"jogadores": est.get("assistencias", []), "fonte": est.get("fonte")})
        self.gravar("cartoes.json", est.get("cartoes", {"jogadores": {}, "times": []}))

        forma = self.opcional("Forma em outras competições", lambda: self.provedor.forma_externa(times),
                              self.ler("forma_externa.json", {}) if mesma_base else {})
        self.gravar("forma_externa.json", forma)
        lesionados = self.opcional("Lesionados", self.provedor.lesionados, [])
        vendidos = self.opcional("Transferências", lambda: self.provedor.vendidos(times), [])
        desfalques = montar_desfalques(times, partidas, lesionados, vendidos, self.overrides)
        self.gravar("desfalques.json", desfalques)
        ids = {t["id"] for t in times}
        comps = self.opcional("Competições externas", lambda: self.provedor.competicoes_externas(ids),
                              self.ler("competicoes_externas.json", {}) if mesma_base else {})
        comps = aplicar_overrides(comps or {}, self.overrides)
        self.gravar("competicoes_externas.json", comps)

        historico = self.atualizar_historico(meta_ant.get("provedor"))
        validacao = self.validar_classificacao(partidas, times)

        self.rodada_atual = calcular_rodada_atual(partidas)
        insumos = Insumos(partidas=partidas, historico=historico, temporada=a.temporada, agora=self.agora, times=times,
                          forma_externa=forma, desfalques=desfalques, jogadores_partidas=jogadores,
                          overrides=self.overrides, capacidades=self.provedor.capacidades,
                          h2h_api=self.confrontos_api(partidas))
        modelo = Modelo(self.cfg_modelo).ajustar(insumos)
        self.base_mandante = frequencias_mando(historico)

        registro = self.ler("historico_previsoes.json", {"registros": [], "versoes": {}}) if mesma_base else None
        if a.demo or a.reconstruir:
            registro = self.reconstruir(partidas, historico, times, comps, registro)
        registro = atualizar_previsoes(registro, partidas, modelo, self.agora, self.base_mandante)
        self.gravar("historico_previsoes.json", registro, compacto=True)

        saida = self.simular_e_registrar(modelo, partidas, times, comps, self.rodada_atual, self.agora,
                                         reconstruido=False, n=a.simulacoes or self.cfg_modelo["simulacao"]["n"])
        self.gravar("modelo_saida.json", saida, compacto=True)
        self.gravar_meta(info, validacao, modelo)

    # ---- histórico de temporadas
    def atualizar_historico(self, provedor_anterior: str | None) -> dict:
        cfg = self.cfg_provedor["historico"]
        hist = self.ler("historico_partidas.json", {}) or {}
        origem = hist.pop("_provedor", None) or provedor_anterior
        if origem not in (None, self.provedor.nome):
            # ids de clubes mudam de provedor para provedor (e o demo é fictício): não misturar
            hist = {}
        controle = hist.pop("_indisponiveis", {})
        faltando = [ano for ano in range(cfg["inicio"], self.args.temporada)
                    if str(ano) not in hist and time.time() - controle.get(str(ano), 0) > 7 * 86400]
        if faltando:
            novos = self.opcional("Histórico de temporadas",
                                  lambda: self.provedor.historico(min(faltando), max(faltando)), {})
            hist.update(novos)
            for ano in faltando:
                if str(ano) not in novos:
                    controle[str(ano)] = time.time()  # tenta de novo só daqui a uma semana
        hist_salvar = dict(hist)
        hist_salvar["_provedor"] = self.provedor.nome
        if controle:
            hist_salvar["_indisponiveis"] = controle
        self.gravar("historico_partidas.json", hist_salvar, compacto=True)
        temporadas, avisos = construir_historico(hist, cfg.get("temporada_atipica"))
        self.avisos += avisos
        self.historico_temporadas = temporadas
        self.gravar("historico_temporadas.json", temporadas, compacto=True)
        anos = [a for a in range(self.args.temporada - 3, self.args.temporada)]
        self.gravar("historico_anos.json", historico_anos(hist, anos))
        return hist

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
            hist_prob = self.ler("historico_probabilidades.json", {}) or {}
            if hist_prob.get("temporada") not in (None, self.args.temporada) or hist_prob.get("modo") not in (None, self.modo):
                hist_prob = {}
            hist_prob.update(temporada=self.args.temporada, modo=self.modo)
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

    def reconstruir(self, partidas, historico, times, comps, registro):
        """Recalcula as rodadas passadas usando só o que se sabia em cada uma.

        No modo demo isso simula a temporada sendo acompanhada desde o início
        (os resultados fictícios só são 'revelados' depois de cada previsão).
        Com dados reais, tudo fica rotulado como reconstruído (retrospectivo)."""
        rotulo = self.modo != "demo"
        hist_prob = self.ler("historico_probabilidades.json", {}) or {}
        ja_tem = {s["rodada"] for s in hist_prob.get("snapshots", []) if hist_prob.get("modo") == self.modo}
        n = self.cfg_modelo["simulacao"]["n_reconstrucao"]
        if self.args.simulacoes:
            n = min(n, self.args.simulacoes)
        registro = registro or {"registros": [], "versoes": {}}
        for r in range(0, self.rodada_atual):
            vista = partidas_ate_rodada(partidas, r)
            datas = [parse_iso(p["data_utc"]) for p in vista if p["status"] == STATUS_ENCERRADO and p.get("data_utc")]
            agora_r = (max(datas) + timedelta(hours=3)) if datas else \
                min(parse_iso(p["data_utc"]) for p in partidas if p.get("data_utc")) - timedelta(days=2)
            ins = Insumos(partidas=vista, historico=historico, temporada=self.args.temporada, agora=agora_r, times=times,
                          forma_externa={}, desfalques={}, jogadores_partidas=self._jogadores_ate(vista),
                          overrides=self.overrides, capacidades=self.provedor.capacidades, retrospectivo=True)
            modelo = Modelo(self.cfg_modelo).ajustar(ins)
            # só jogos que já aconteceram de verdade: os futuros recebem a previsão "ao vivo" normal
            reais = {p["id"]: p for p in partidas}
            proximas = [p for p in vista if p.get("rodada") == r + 1 and reais[p["id"]]["status"] == STATUS_ENCERRADO]
            registro = atualizar_previsoes(registro, proximas, modelo, agora_r, self.base_mandante,
                                           reconstruido=rotulo, gerado_em=agora_r)
            if r >= 1 and r not in ja_tem:
                self.simular_e_registrar(modelo, vista, times, comps, r, agora_r, reconstruido=rotulo, n=n)
        return registro

    def _jogadores_ate(self, vista) -> dict:
        encerradas = {str(p["id"]) for p in vista if p["status"] == STATUS_ENCERRADO}
        todos = self.ler("jogadores_partidas.json", {}) or {}
        return {k: v for k, v in todos.items() if k in encerradas}

    def gravar_meta(self, info, validacao, modelo) -> None:
        p = self.provedor
        avisos = list(dict.fromkeys(p.avisos + self.avisos))
        meta = {
            "temporada": self.args.temporada, "provedor": p.nome, "modo": self.modo,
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


def main(argv=None) -> int:
    load_dotenv()
    args = parse_args(argv)
    utils.setup_logging(args.verbose)
    if args.saida:
        utils.set_data_dir(args.saida)
    try:
        Pipeline(args).executar()
    except LimiteDiarioAtingido as exc:
        log.error("Cota da API esgotada: %s. Os dados anteriores foram mantidos.", exc)
        return 2
    except ErroProvedor as exc:
        log.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
