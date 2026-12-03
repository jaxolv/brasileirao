"""Provedores de dados. Use `criar_provedor` para obter o provedor pelo nome."""
from __future__ import annotations

import os

from providers.base import Cache, ErroProvedor, LimiteDiarioAtingido, Provider

NOMES = ("api_football", "football_data", "demo")


def criar_provedor(nome: str, temporada: int, config: dict, forcar: bool = False, semente: int = 2027,
                   rodada_demo: int | None = None) -> Provider:
    cache = Cache(nome, desligado=forcar)
    if nome == "api_football":
        from providers.api_football import ApiFootballProvider
        return ApiFootballProvider(temporada, cache, config, os.environ.get("API_FOOTBALL_KEY", "").strip())
    if nome == "football_data":
        from providers.football_data import FootballDataProvider
        return FootballDataProvider(temporada, cache, config, os.environ.get("FOOTBALL_DATA_KEY", "").strip())
    if nome == "demo":
        from providers.demo import DemoProvider
        return DemoProvider(temporada, cache, config, semente=semente, rodada=rodada_demo)
    raise ErroProvedor(f"Provedor desconhecido: {nome}. Use um destes: {', '.join(NOMES)}")


__all__ = ["criar_provedor", "Cache", "ErroProvedor", "LimiteDiarioAtingido", "Provider", "NOMES"]
