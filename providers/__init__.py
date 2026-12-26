"""Provedores de dados. Use `criar_provedor` para obter o provedor pelo nome.

- flashscore: banco SQLite local gerado pelo coletor do FlashScore (fonte oficial)
- demo: temporada fictícia completa (testes e demonstração)
"""
from __future__ import annotations

from providers.base import Cache, ErroProvedor, LimiteDiarioAtingido, Provider

NOMES = ("flashscore", "demo")


def criar_provedor(nome: str, temporada: int, config: dict, forcar: bool = False, semente: int = 2027,
                   rodada_demo: int | None = None) -> Provider:
    cache = Cache(nome, desligado=forcar)
    if nome == "flashscore":
        from providers.flashscore import FlashscoreProvider
        return FlashscoreProvider(temporada, cache, config)
    if nome == "demo":
        from providers.demo import DemoProvider
        return DemoProvider(temporada, cache, config, semente=semente, rodada=rodada_demo)
    raise ErroProvedor(f"Provedor desconhecido: {nome}. Use um destes: {', '.join(NOMES)}")


__all__ = ["criar_provedor", "Cache", "ErroProvedor", "LimiteDiarioAtingido", "Provider", "NOMES"]
