"""Tabela de jogos em turno e returno (método do círculo).

Usada pelo modo demo e pela tabela provisória da pré-temporada: enquanto a
CBF não divulga os jogos, o painel simula o campeonato com um calendário
genérico (para chances de título e rebaixamento a ordem dos jogos importa
pouco). Quando a API trouxer a tabela oficial, ela substitui esta sozinha.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta

from providers.base import nova_partida
from utils import STATUS_AGENDADO, TZ_BR, to_utc_iso


def tabela_rodadas(ids: list, rnd: random.Random) -> list[list[tuple]]:
    """Turno e returno pelo método do círculo, mandos alternados."""
    ids = ids[:]
    rnd.shuffle(ids)
    n, rodadas = len(ids), []
    for r in range(n - 1):
        jogos = []
        for i in range(n // 2):
            a, b = ids[i], ids[n - 1 - i]
            # cada clube muda de índice a cada rodada; alternar pela paridade do
            # índice evita sequências longas de jogos em casa
            casa_a = (r % 2 == 0) if i == 0 else (i % 2 == 1)
            jogos.append((a, b) if casa_a else (b, a))
        rodadas.append(jogos)
        ids = [ids[0]] + [ids[-1]] + ids[1:-1]
    return rodadas + [[(b, a) for a, b in jogos] for jogos in rodadas]


def calendario_provisorio(times: list[dict], ano: int, inicio: str | None) -> list[dict]:
    """380 jogos 'agendados', um domingo por rodada a partir de `inicio` (aaaa-mm-dd).
    Os ids começam com 9 para nunca colidir com ids reais da API."""
    data0 = datetime.fromisoformat(inicio) if inicio else datetime(ano, 1, 28)
    data0 = data0.replace(hour=16, tzinfo=TZ_BR)
    estadio = {t["id"]: t.get("estadio") for t in times}
    partidas = []
    rodadas = tabela_rodadas(sorted(t["id"] for t in times), random.Random(ano))
    for r, jogos in enumerate(rodadas, start=1):
        for k, (m, v) in enumerate(jogos):
            data = data0 + timedelta(days=7 * (r - 1))
            p = nova_partida(int(f"9{ano % 100:02d}{r:02d}{k:02d}"), r, to_utc_iso(data), STATUS_AGENDADO, m, v,
                             estadio=estadio.get(m))
            p["provisoria"] = True
            partidas.append(p)
    return partidas
