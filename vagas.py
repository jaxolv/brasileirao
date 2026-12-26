"""Motor de vagas: transforma a ordem da tabela em zonas (Libertadores fase de
grupos, Libertadores preliminar, Sul-Americana e rebaixamento).

As regras ficam em `config/vagas.json`; quem é dono de cada rota externa
(campeão da Copa do Brasil etc.) vem de `data/competicoes_externas.json`.
O site tem uma versão equivalente em JavaScript (bloco `core-lib`), testada
contra esta por `tests/test_paridade_js.py`.

Representação do dono de uma rota (`donos[rota_id]`):
- id do clube (int)       → clube da Série A
- None                    → rota ainda indefinida (final não disputada)
- "BR:<nome>"             → clube brasileiro fora da Série A (ocupa a vaga)
- "EXT"                   → clube estrangeiro (a rota não gera vaga ao Brasil)
"""
from __future__ import annotations

ZONA_LIB_GRUPOS = "lib_grupos"
ZONA_LIB_PRELIMINAR = "lib_preliminar"
ZONA_SULA = "sula"
ZONA_REBAIXAMENTO = "rebaixamento"


def regras_da_temporada(cfg: dict, ano) -> dict:
    """Regras de `config/vagas.json` com os ajustes de `por_temporada[ano]`.

    Ex.: {"2024": {"rotas": {"cdb_vice": {"ativa": false}}}} desliga a vaga do
    vice da Copa do Brasil em 2024. Outras seções (ex.: "libertadores") são
    mescladas campo a campo. Não altera `cfg`. Mesma lógica em `Core.regrasDaTemporada`."""
    ajustes = (cfg.get("por_temporada") or {}).get(str(ano)) if ano is not None else None
    if not isinstance(ajustes, dict):
        return cfg
    out = dict(cfg)
    rotas = ajustes.get("rotas") or {}
    out["rotas"] = [{**r, **{k: v for k, v in (rotas.get(r["id"]) or {}).items() if not k.startswith("_")}}
                    for r in cfg.get("rotas", [])]
    for chave, valor in ajustes.items():
        if chave == "rotas" or chave.startswith("_"):
            continue
        if isinstance(valor, dict) and isinstance(cfg.get(chave), dict):
            out[chave] = {**cfg[chave], **{k: v for k, v in valor.items() if not k.startswith("_")}}
        else:
            out[chave] = valor
    return out


def _clube_serie_a(dono) -> bool:
    return isinstance(dono, int) and not isinstance(dono, bool)


def _tem_outra_rota_de_grupos(cfg: dict, donos: dict, clube, excluir_competicao: str | None = None,
                              excluir_rotas: tuple = ()) -> bool:
    """O clube já tem vaga na fase de grupos por outra rota (ex.: título da Libertadores)?"""
    if not _clube_serie_a(clube):
        return False
    return any(r.get("ativa") and r["fase"] == "grupos" and r["id"] not in excluir_rotas
               and r["competicao"] != excluir_competicao and donos.get(r["id"]) == clube
               for r in cfg["rotas"])


def finalistas_classificados(cfg: dict, competicao: str, comp: dict | None,
                             donos: dict | None = None) -> list | None:
    """Finalistas de uma copa ainda não decidida cuja situação já não depende
    do resultado da final. Devolve [campeão, vice] provisórios, ou None.

    - Campeão e vice dão a mesma fase: tanto faz quem vence.
    - O vice herda a fase de grupos quando o campeão já tem vaga nela: se um
      dos finalistas já tem vaga de grupos por outra rota (ex.: é o campeão da
      Libertadores), os dois terminam na fase de grupos com qualquer resultado.
    """
    comp = comp or {}
    finalistas = comp.get("finalistas") or []
    if comp.get("status") == "definido" or len(finalistas) != 2:
        return None
    rotas = [r for r in cfg["rotas"] if r.get("ativa") and r["competicao"] == competicao]
    camp = [r for r in rotas if r["posicao"] == "campeao"]
    vice = [r for r in rotas if r["posicao"] == "vice"]
    if len(camp) != 1 or len(vice) != 1:
        return None
    c, v = camp[0], vice[0]
    if c["fase"] == v["fase"]:
        return list(finalistas)
    if not (v.get("herda_grupos_de") == c["id"] and v.get("herda_ativo") and c["fase"] == "grupos"):
        return None
    com_grupos = [f for f in finalistas if _tem_outra_rota_de_grupos(cfg, donos or {}, f, competicao)]
    if not com_grupos:
        return None
    a = com_grupos[0]
    return [a, finalistas[1] if finalistas[0] == a else finalistas[0]]


def donos_das_competicoes(cfg: dict, competicoes: dict | None) -> dict:
    """Lê o dono de cada rota ativa a partir do estado das copas. Copas com a
    final marcada e resultado indiferente para as vagas (ver
    `finalistas_classificados`) já têm os finalistas como donos."""
    donos = {}
    competicoes = competicoes or {}
    ativas = [r for r in cfg["rotas"] if r.get("ativa")]
    for rota in ativas:
        comp = competicoes.get(rota["competicao"]) or {}
        donos[rota["id"]] = (comp.get("vice" if rota["posicao"] == "vice" else "campeao")
                             if comp.get("status") == "definido" else None)
    definidos = dict(donos)
    for rota in ativas:
        if donos[rota["id"]] is not None:
            continue
        comp = competicoes.get(rota["competicao"]) or {}
        fin = finalistas_classificados(cfg, rota["competicao"], comp, definidos)
        if fin:
            donos[rota["id"]] = fin[1] if rota["posicao"] == "vice" else fin[0]
    return donos


def _dono_valido(dono, posicao: dict, rebaixados: set, cfg: dict) -> bool:
    if isinstance(dono, str):
        return dono.startswith("BR:")
    if dono not in posicao:
        return False
    return not (cfg.get("rebaixado_perde_vaga", True) and dono in rebaixados)


def _fase_da_rota(rota: dict, donos: dict, posicao: dict, cfg: dict) -> str:
    """O vice herda a fase de grupos quando o campeão já tem vaga nela: pelo G4
    da tabela ou por outra rota de grupos (ex.: título da Libertadores)."""
    herda = rota.get("herda_grupos_de")
    if herda and rota.get("herda_ativo"):
        dono_campeao = donos.get(herda)
        pos = posicao.get(dono_campeao) if _clube_serie_a(dono_campeao) else None
        if pos is not None and pos <= cfg["libertadores"]["grupos_tabela"]:
            return "grupos"
        if _tem_outra_rota_de_grupos(cfg, donos, dono_campeao, excluir_rotas=(herda, rota["id"])):
            return "grupos"
    return rota["fase"]


def _calcular(ordem: list, cfg: dict, donos: dict, indefinidas_na_tabela: bool) -> dict:
    lib = cfg["libertadores"]
    reb_ini, reb_fim = cfg["rebaixamento"]["inicio"], cfg["rebaixamento"]["fim"]
    posicao = {tid: i + 1 for i, tid in enumerate(ordem)}
    rebaixados = {tid for tid, p in posicao.items() if reb_ini <= p <= reb_fim}
    base_lib = lib["grupos_tabela"] + lib["preliminar_tabela"]

    rotas_ativas = [r for r in cfg["rotas"] if r.get("ativa")]
    # rotas cujo dono é estrangeiro não geram vaga para o Brasil
    rotas_br = [r for r in rotas_ativas if donos.get(r["id"]) != "EXT"]

    # As classificações não se acumulam: cada CLUBE dono de rota abre uma vaga
    # (com duas rotas, ainda é uma só). Rota indefinida reserva uma vaga.
    donos_rotas: dict = {}         # dono -> lista de (rota, fase), válidos ou não
    donos_validos: dict = {}       # dono -> lista de (rota, fase)
    indef_grupos = indef_total = n_indef = n_indef_grupos = 0
    for rota in rotas_br:
        fase = _fase_da_rota(rota, donos, posicao, cfg)
        dono = donos.get(rota["id"])
        if dono is None:
            n_indef += 1
            n_indef_grupos += fase == "grupos"
            if not indefinidas_na_tabela:
                indef_total += 1
                indef_grupos += fase == "grupos"
            continue
        donos_rotas.setdefault(dono, []).append((rota, fase))
        if _dono_valido(dono, posicao, rebaixados, cfg):
            donos_validos.setdefault(dono, []).append((rota, fase))

    if lib.get("acumula_rotas"):
        # regra antiga (até 2025): cada rota abre a sua vaga, mesmo com o mesmo dono
        total = base_lib + sum(len(rs) for rs in donos_rotas.values()) + n_indef
        grupos_extra = sum(1 for rs in donos_rotas.values() for _, f in rs if f == "grupos")
    else:
        total = base_lib + len(donos_rotas) + n_indef
        grupos_extra = sum(1 for rs in donos_rotas.values() if any(f == "grupos" for _, f in rs))
    if lib.get("max_clubes"):
        total = min(total, lib["max_clubes"])
    grupos_total = lib["grupos_tabela"] + n_indef_grupos + grupos_extra

    vagas_tabela = total - len(donos_validos) - indef_total
    pela_tabela = [t for t in ordem if t not in donos_validos and t not in rebaixados][:max(vagas_tabela, 0)]
    classificados = set(pela_tabela) | set(donos_validos)

    # Fase de grupos: primeiro donos de rota de grupos, depois ordem da tabela
    com_grupos = [d for d, rs in donos_validos.items() if any(f == "grupos" for _, f in rs)]
    restantes = sorted(
        (t for t in classificados if t not in com_grupos),
        key=lambda t: posicao.get(t, 999),
    )
    prioridade = com_grupos + restantes
    vagas_grupos = grupos_total - indef_grupos
    zonas: dict = {}
    fora_da_tabela = []
    for i, tid in enumerate(prioridade):
        zona = ZONA_LIB_GRUPOS if i < vagas_grupos else ZONA_LIB_PRELIMINAR
        if isinstance(tid, str):
            # clube brasileiro de fora da Série A: ocupa a vaga, mas não aparece na tabela
            fora_da_tabela.append({"clube": tid[3:], "zona": zona})
            continue
        rotas = donos_validos.get(tid, [])
        pos = posicao.get(tid)
        if not rotas:
            origem = "tabela" if pos is not None and pos <= base_lib else "herdada"
        else:
            # a rota externa vale mais que a posição: a vaga da tabela passa adiante
            rotas_ord = sorted(rotas, key=lambda rf: rf[1] != "grupos")
            origem = rotas_ord[0][0]["id"]
        zonas[tid] = {"zona": zona, "origem": origem, "rotas": [r["id"] for r, _ in rotas]}

    n_sula = cfg["sulamericana"]["vagas_tabela"]
    sula = [t for t in ordem if t not in classificados and t not in rebaixados][:n_sula]
    for tid in sula:
        zonas[tid] = {"zona": ZONA_SULA, "origem": "tabela", "rotas": []}
    for tid in rebaixados:
        rotas = [r["id"] for r in rotas_br if donos.get(r["id"]) == tid]
        zonas[tid] = {"zona": ZONA_REBAIXAMENTO, "origem": "tabela", "rotas": rotas}

    ultima = lambda lst: max((posicao[t] for t in lst if t in posicao), default=None)
    return {
        "zonas": zonas,
        "lib_total": total,
        "g_tabela": sum(1 for z in zonas.values()
                        if z["zona"] in (ZONA_LIB_GRUPOS, ZONA_LIB_PRELIMINAR)
                        and z["origem"] in ("tabela", "herdada")),
        "via_copas": sum(1 for z in zonas.values()
                         if z["zona"] in (ZONA_LIB_GRUPOS, ZONA_LIB_PRELIMINAR)
                         and z["origem"] not in ("tabela", "herdada")),
        "fora_da_tabela": fora_da_tabela,
        "rotas_ativas": [r["id"] for r in rotas_br],
        "rotas_indefinidas": [r["id"] for r in rotas_br if donos.get(r["id"]) is None],
        "cortes": {
            "lib": ultima(classificados),
            "lib_tabela": ultima(pela_tabela),
            "sula": ultima(sula),
            "rebaixamento": reb_ini,
        },
    }


def calcular_vagas(ordem: list, cfg: dict, donos: dict) -> dict:
    """Calcula as zonas. Rotas indefinidas são tratadas como vaga reservada
    para um clube de fora da tabela (cenário conservador); clubes cuja zona
    mudaria se o dono já fosse classificado ganham `pode_mudar`."""
    resultado = _calcular(ordem, cfg, donos, indefinidas_na_tabela=False)
    if resultado["rotas_indefinidas"]:
        alternativo = _calcular(ordem, cfg, donos, indefinidas_na_tabela=True)
        todos = set(resultado["zonas"]) | set(alternativo["zonas"])
        for tid in todos:
            a = resultado["zonas"].get(tid, {}).get("zona")
            b = alternativo["zonas"].get(tid, {}).get("zona")
            if a != b:
                resultado["zonas"].setdefault(tid, {"zona": None, "origem": None, "rotas": []})
                resultado["zonas"][tid]["pode_mudar"] = True
    for z in resultado["zonas"].values():
        z.setdefault("pode_mudar", False)
    return resultado
