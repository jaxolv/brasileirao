"""Gera o painel a partir do banco do FlashScore (brasileirao.db) e, se pedido, publica.

Uso (na pasta do painel, com o ambiente ativado):
  python atualizar_painel.py                    # gera o painel com o que está no banco
  python atualizar_painel.py --publicar         # ... e no fim faz commit + push da pasta data/ (GitHub Pages)
  python atualizar_painel.py --temporada 2027   # outra temporada (padrão: config/temporadas.json)
  python atualizar_painel.py --coletar          # antes, roda o coletor para baixar os jogos novos
  python atualizar_painel.py --coletar --oculto # coleta sem mostrar a janela do navegador

Etapas:
  1. coletor (só com --coletar; FLASHSCORE_COLETOR no .env): descobrir + extrair da
     temporada. Cada jogo baixado já vai para o banco (FLASHSCORE_DB).
  2. painel: python rodar_api.py --temporada <ano>  (lê só o banco, nada da internet).
  3. publicar (só com --publicar): git add data/ → commit → push.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent


def passo(titulo: str) -> None:
    print(f"\n{'=' * 70}\n{titulo}\n{'=' * 70}", flush=True)


def python_do_coletor(pasta: Path) -> str:
    for candidato in (pasta / ".venv" / "Scripts" / "python.exe", pasta / ".venv" / "bin" / "python"):
        if candidato.is_file():
            return str(candidato)
    return sys.executable


def coletar(ano: int, oculto: bool) -> bool:
    pasta = Path(os.environ.get("FLASHSCORE_COLETOR", "").strip() or ".")
    script = pasta / "flashscore_brasileirao.py"
    if not script.is_file():
        print(f"Coletor não encontrado em {pasta}. Defina FLASHSCORE_COLETOR no .env (pasta do flashscore_brasileirao.py).")
        return False
    py = python_do_coletor(pasta)
    extra = ["--oculto"] if oculto else []
    ok = True
    for cmd in ("descobrir", "extrair"):
        passo(f"Coletor: {cmd} --ano {ano}")
        r = subprocess.run([py, str(script), cmd, "--ano", str(ano), *extra], cwd=pasta)
        if r.returncode != 0:
            print(f"\nO '{cmd}' terminou com código {r.returncode}. O painel será gerado com o que já está no banco.")
            ok = False
            break
    return ok


def gerar_painel(anos: list[int]) -> int:
    passo(f"Painel: rodar_api.py --temporada {' '.join(map(str, anos))}")
    return subprocess.run([sys.executable, str(RAIZ / "rodar_api.py"), "--temporada", *map(str, anos)], cwd=RAIZ).returncode


def git(*args: str, capturar: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=RAIZ, text=True, capture_output=capturar)


def publicar() -> int:
    passo("Publicar: commit + push de data/")
    git("add", "data/")
    if git("diff", "--cached", "--quiet").returncode == 0:
        print("Nada mudou em data/: nada a publicar.")
        return 0
    ramo = git("branch", "--show-current", capturar=True).stdout.strip()
    mensagem = f"chore(data): atualiza dados {datetime.now():%Y-%m-%d %H:%M}"
    if git("commit", "-m", mensagem).returncode != 0:
        return 1
    r = git("push", "-u", "origin", ramo)
    if r.returncode == 0:
        if ramo == "teste":
            print("\nPublicado no AMBIENTE DE TESTE: .../brasileirao/teste/ (1 a 2 minutos).")
            print("Para levar à produção: git checkout main && git merge teste && git push")
        elif ramo not in ("main", "master"):
            print(f"\nAtenção: publicado no ramo '{ramo}'. O site só publica 'main' (produção) e 'teste' (/teste/).")
    return r.returncode


def main(argv=None) -> int:
    load_dotenv(RAIZ / ".env")
    sys.path.insert(0, str(RAIZ))
    from rodar_api import temporada_padrao

    ap = argparse.ArgumentParser(description="Gera o painel a partir do banco e (opcional) coleta antes e publica depois.")
    ap.add_argument("--temporada", type=int, nargs="+", help="anos (padrão: 'padrao' de config/temporadas.json)")
    ap.add_argument("--coletar", action="store_true", help="antes de gerar, roda o coletor FlashScore (abre o navegador)")
    ap.add_argument("--sem-coleta", action="store_true", help=argparse.SUPPRESS)  # antigo; hoje já é o padrão
    ap.add_argument("--oculto", action="store_true", help="com --coletar: coleta sem mostrar o navegador")
    ap.add_argument("--publicar", action="store_true", help="no fim, commit + push da pasta data/")
    args = ap.parse_args(argv)
    anos = sorted(set(args.temporada or [temporada_padrao()]))

    if args.coletar:
        for ano in anos:
            coletar(ano, args.oculto)
    codigo = gerar_painel(anos)
    if codigo != 0:
        print(f"\nA geração do painel falhou (código {codigo}); nada foi publicado.")
        return codigo
    if args.publicar:
        return publicar()
    print("\nPainel gerado em data/. Para publicar: python atualizar_painel.py --publicar")
    return 0


if __name__ == "__main__":
    sys.exit(main())
