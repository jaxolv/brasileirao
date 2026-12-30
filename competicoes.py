"""Estado das copas que mexem nas vagas (Libertadores, Sul-Americana e Copa
do Brasil), a partir de uma lista de jogos de mata-mata em formato comum.

Formato de entrada (um item por jogo):
{"fase", "data_utc", "status", "m_id", "m_nome", "v_id", "v_nome", "gm", "gv", "pen_m", "pen_v"}

A saída alimenta `data/competicoes_externas.json`, o motor de vagas e a
simulação das rotas ainda indefinidas.
"""
from __future__ import annotations

import re

NOMES = {"libertadores": "Libertadores", "sulamericana": "Sul-Americana", "copa_do_brasil": "Copa do Brasil"}
FINAL_UNICA = {"libertadores": True, "sulamericana": True, "copa_do_brasil": False}
RE_GRUPOS = re.compile(r"group|regular season|league stage|fase de grupos", re.I)
RE_FINAL = re.compile(r"^\s*(final|finals|final\s*-\s*\d+)\s*$", re.I)


def _vencedor_confronto(jogos: list[dict]):
    """Vencedor de um confronto (1 ou 2 jogos); None se ainda não decidido."""
    if not jogos or any(j["status"] != "encerrado" for j in jogos):
        return None
    a = jogos[0]["m_id"]
    gols = {a: 0, jogos[0]["v_id"]: 0}
    for j in jogos:
        gols[j["m_id"]] = gols.get(j["m_id"], 0) + (j["gm"] or 0)
        gols[j["v_id"]] = gols.get(j["v_id"], 0) + (j["gv"] or 0)
    (t1, g1), (t2, g2) = list(gols.items())[:2]
    if g1 != g2:
        return t1 if g1 > g2 else t2
    ult = max(jogos, key=lambda j: j["data_utc"] or "")
    if ult.get("pen_m") is not None and ult.get("pen_v") is not None and ult["pen_m"] != ult["pen_v"]:
        return ult["m_id"] if ult["pen_m"] > ult["pen_v"] else ult["v_id"]
    return None


def _participante(tid, nome, ids_serie_a: set, tipo_fora: str, elo_padrao: float) -> dict:
    tipo = "serie_a" if tid in ids_serie_a else tipo_fora
    return {"id": tid, "nome": nome, "tipo": tipo, "elo": None if tipo == "serie_a" else elo_padrao}


def estado_copa(chave: str, jogos: list[dict], ids_serie_a: set, elo_padrao: float,
                tipo_fora: str | None = None) -> dict:
    """Resume a copa: status, campeão/vice, quem segue vivo e o chaveamento."""
    tipo_fora = tipo_fora or ("br" if chave == "copa_do_brasil" else "ext")
    nomes = {}
    for j in jogos:
        nomes[j["m_id"]] = j["m_nome"]
        nomes[j["v_id"]] = j["v_nome"]
    part = lambda t: _participante(t, nomes.get(t, str(t)), ids_serie_a, tipo_fora, elo_padrao)
    base = {
        "nome": NOMES.get(chave, chave), "status": "indefinido", "campeao": None, "vice": None,
        "campeao_nome": None, "vice_nome": None, "fase": None, "participantes": [],
        "chaveamento": None, "ida_e_volta": True, "final_jogo_unico": FINAL_UNICA.get(chave, True),
        "jogos_restantes": sum(1 for j in jogos if j["status"] != "encerrado"), "situacao": {},
    }
    if not jogos:
        base["fase"] = "sem jogos"
        return base

    fases: dict[str, list] = {}
    for j in jogos:
        fases.setdefault(j["fase"] or "?", []).append(j)
    mata = {f: js for f, js in fases.items() if not RE_GRUPOS.search(f)}
    ordem_fases = sorted(mata, key=lambda f: min(j["data_utc"] or "9999" for j in mata[f]))

    eliminados, vencedores_ultima = set(), []
    for fase in ordem_fases:
        confrontos: dict[frozenset, list] = {}
        for j in mata[fase]:
            confrontos.setdefault(frozenset((j["m_id"], j["v_id"])), []).append(j)
        for par, js in confrontos.items():
            venc = _vencedor_confronto(js)
            if venc is not None:
                eliminados |= set(par) - {venc}

    if ordem_fases:
        ultima = ordem_fases[-1]
        confrontos: dict[frozenset, list] = {}
        for j in sorted(mata[ultima], key=lambda x: x["data_utc"] or ""):
            confrontos.setdefault(frozenset((j["m_id"], j["v_id"])), []).append(j)
        base["fase"] = ultima
        base["ida_e_volta"] = any(len(js) > 1 for js in confrontos.values()) or not RE_FINAL.match(ultima)
        pares, vivos = [], []
        for par, js in confrontos.items():
            a, b = js[0]["m_id"], js[0]["v_id"]
            venc = _vencedor_confronto(js)
            if venc is None:
                pares.append([a, b])
                vivos += [a, b]
            else:
                pares.append([venc, None])
                vivos.append(venc)
                vencedores_ultima.append((venc, (set(par) - {venc}).pop()))
        if RE_FINAL.match(ultima) and len(confrontos) == 1 and vencedores_ultima:
            campeao, vice = vencedores_ultima[0]
            base.update(status="definido",
                        campeao=_codigo_dono(part(campeao)), vice=_codigo_dono(part(vice)),
                        campeao_nome=nomes.get(campeao), vice_nome=nomes.get(vice))
        else:
            base["participantes"] = [part(t) for t in vivos]
            base["chaveamento"] = pares if any(p[1] is not None for p in pares) else None
    else:
        base["fase"] = "fase de grupos"
        base["participantes"] = [part(t) for t in nomes if t not in eliminados]

    for tid in nomes:
        if tid not in ids_serie_a:
            continue
        if base["status"] == "definido":
            situ = "campeão" if tid == base["campeao"] else "vice" if tid == base["vice"] else "eliminado"
        else:
            situ = "eliminado" if tid in eliminados else f"vivo — {base['fase']}"
        base["situacao"][str(tid)] = situ
    return base


def _codigo_dono(p: dict):
    """Mesmo código usado pelo motor de vagas (ver vagas.py)."""
    if p["tipo"] == "serie_a":
        return p["id"]
    if p["tipo"] == "br":
        return f"BR:{p['nome']}"
    return "EXT"


def aplicar_overrides(competicoes: dict, overrides: dict, ano: int | None = None) -> dict:
    """Cenários manuais de config/overrides.json têm prioridade sobre a API.

    Dois formatos:
    - por ano (preferido): {"2024": {"libertadores": {...}, "copa_do_brasil": {...}}}.
      O cenário do ano substitui por inteiro o que a fonte (ou um arquivo antigo) trouxe.
    - avulso: {"copa_do_brasil": {..., "temporada": 2026}}; sem "temporada" vale
      para todos os anos e é mesclado ao que veio da fonte."""
    blocos = overrides.get("competicoes_externas") or {}
    for chave, manual in blocos.items():
        if chave.startswith("_") or chave.isdigit() or not isinstance(manual, dict):
            continue
        if ano is not None and manual.get("temporada") not in (None, ano):
            continue
        atual = competicoes.setdefault(chave, {"nome": NOMES.get(chave, chave)})
        atual.update({k: v for k, v in manual.items() if not k.startswith("_")})
        atual["fonte"] = "manual (overrides.json)"
    do_ano = blocos.get(str(ano)) if ano is not None else None
    for chave, manual in (do_ano or {}).items() if isinstance(do_ano, dict) else []:
        if chave.startswith("_") or not isinstance(manual, dict):
            continue
        competicoes[chave] = {"nome": NOMES.get(chave, chave), "final_jogo_unico": FINAL_UNICA.get(chave, True),
                              "participantes": [], "chaveamento": None, "situacao": {},
                              **{k: v for k, v in manual.items() if not k.startswith("_")},
                              "temporada": ano, "fonte": "manual (overrides.json)"}
    return competicoes


def copas_conhecidas(competicoes: dict | None, dia: str | None) -> dict:
    """Copas como se sabia em `dia` (aaaa-mm-dd), para reconstruir rodadas passadas.

    Uma copa com resultado (ou finalistas) só entra a partir do seu "vale_desde";
    sem essa data, ou antes dela, fica indefinida. É a mesma regra que o site usa
    na tabela de cada rodada (`copaValeEm` no index.html): sem isso, a previsão
    da rodada 5 já saberia quem ganhou a Libertadores em novembro."""
    out = {}
    for chave, c in (competicoes or {}).items():
        if c.get("status") not in ("definido", "final") or (c.get("vale_desde") and dia and str(c["vale_desde"])[:10] <= dia):
            out[chave] = c
    return out
