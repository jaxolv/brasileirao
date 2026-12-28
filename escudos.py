"""Brasões em base64 (data/escudos.json).

Cada brasão é baixado uma única vez, reduzido para ~96 px e convertido para
WebP (PNG se o Pillow não tiver WebP). O site lê tudo de um arquivo só e
nunca baixa imagem — por isso funciona offline depois de carregado.
"""
from __future__ import annotations

import base64
import io
import random

from PIL import Image, ImageDraw, ImageFont, features

from utils import log

TAMANHO = 96


def _para_data_uri(img: Image.Image) -> str:
    img = img.convert("RGBA")
    # Corta a margem transparente e encaixa o maior lado em TAMANHO (ampliando
    # se preciso): assim todos os brasões ocupam o quadro por igual na tela.
    caixa = img.getchannel("A").point(lambda a: 255 if a > 10 else 0).getbbox()
    if caixa:
        img = img.crop(caixa)
    escala = TAMANHO / max(img.width, img.height)
    img = img.resize((max(1, round(img.width * escala)), max(1, round(img.height * escala))), Image.LANCZOS)
    quadro = Image.new("RGBA", (TAMANHO, TAMANHO), (0, 0, 0, 0))
    quadro.paste(img, ((TAMANHO - img.width) // 2, (TAMANHO - img.height) // 2), img)
    buf = io.BytesIO()
    if features.check("webp"):
        quadro.save(buf, "WEBP", quality=82, method=6)
        mime = "image/webp"
    else:
        quadro.save(buf, "PNG", optimize=True)
        mime = "image/png"
    return f"data:{mime};base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def processar_imagem(conteudo: bytes) -> str | None:
    try:
        return _para_data_uri(Image.open(io.BytesIO(conteudo)))
    except Exception as exc:  # imagem corrompida ou formato desconhecido
        log.warning("Brasão inválido: %s", exc)
        return None


def atualizar_escudos(times: list[dict], provedor, atuais: dict | None) -> dict:
    """Baixa só os brasões que ainda não existem em data/escudos.json."""
    escudos = dict(atuais or {})
    novos = 0
    for t in times:
        chave = str(t["id"])
        if chave in escudos:
            continue
        conteudo = provedor.baixar_escudo(t)
        uri = processar_imagem(conteudo) if conteudo else None
        if uri:
            escudos[chave] = uri
            novos += 1
    if novos:
        log.info("Brasões novos: %d", novos)
    return escudos


# ------------------------------------------------------------ modo demo

def _hex_rgb(cor: str) -> tuple:
    cor = cor.lstrip("#")
    return tuple(int(cor[i:i + 2], 16) for i in (0, 2, 4))


def escudo_geometrico(cores: list[str], sigla: str, semente: int) -> bytes:
    """Brasão fictício: escudo com faixas/listras e a sigla. Feito em código
    para o modo demo não depender de nenhuma imagem real."""
    rnd = random.Random(semente)
    escala = 4  # desenha grande e reduz, para bordas suaves
    s = TAMANHO * escala
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    mask = Image.new("L", (s, s), 0)
    forma = rnd.choice(["escudo", "circulo", "losango"])
    m = 6 * escala

    def desenhar(draw: ImageDraw.ImageDraw, **estilo) -> None:
        if forma == "escudo":
            draw.polygon([(m, m), (s - m, m), (s - m, s * 0.55), (s / 2, s - m), (m, s * 0.55)], **estilo)
        elif forma == "circulo":
            draw.ellipse([m, m, s - m, s - m], **estilo)
        else:
            draw.polygon([(s / 2, m), (s - m, s / 2), (s / 2, s - m), (m, s / 2)], **estilo)

    desenhar(ImageDraw.Draw(mask), fill=255)

    c1, c2 = _hex_rgb(cores[0]), _hex_rgb(cores[1] if len(cores) > 1 else "#ffffff")
    fundo = Image.new("RGBA", (s, s), c1 + (255,))
    d = ImageDraw.Draw(fundo)
    padrao = rnd.choice(["listras", "faixa", "metade", "cruz"])
    if padrao == "listras":
        largura = s // 7
        for x in range(0, s, largura * 2):
            d.rectangle([x, 0, x + largura, s], fill=c2 + (255,))
    elif padrao == "faixa":
        d.polygon([(0, s * 0.35), (s, s * 0.05), (s, s * 0.35), (0, s * 0.65)], fill=c2 + (255,))
    elif padrao == "metade":
        d.rectangle([s // 2, 0, s, s], fill=c2 + (255,))
    else:
        d.rectangle([s * 0.42, 0, s * 0.58, s], fill=c2 + (255,))
        d.rectangle([0, s * 0.42, s, s * 0.58], fill=c2 + (255,))
    img.paste(fundo, (0, 0), mask)

    dr = ImageDraw.Draw(img)
    desenhar(dr, outline=(25, 25, 25, 255), width=3 * escala)
    try:
        fonte = ImageFont.truetype("DejaVuSans-Bold.ttf", int(s * 0.24))
    except OSError:
        fonte = ImageFont.load_default()
    caixa = dr.textbbox((0, 0), sigla, font=fonte)
    tx, ty = (s - (caixa[2] - caixa[0])) / 2, s * 0.40 - (caixa[3] - caixa[1]) / 2
    dr.rounded_rectangle([tx - s * 0.05, ty - s * 0.02, tx + caixa[2] - caixa[0] + s * 0.05, ty + caixa[3] + s * 0.03],
                         radius=s * 0.04, fill=(255, 255, 255, 235))
    dr.text((tx - caixa[0], ty - caixa[1] + s * 0.01), sigla, font=fonte, fill=c1 + (255,))
    img = img.resize((TAMANHO, TAMANHO), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()
