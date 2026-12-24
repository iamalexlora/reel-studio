"""Escenas animadas a pantalla completa (estilo «papel, negro y un rojo»).

Cada escena acompaña una frase de la voz: una palabra grande, una línea chica y, si hay, una imagen
(cuadro del propio video, foto libre o imagen generada). Se dibuja con la misma maquinaria que las
demás animaciones (HTML + GSAP grabado por HyperFrames), así se ve igual en la vista previa y al exportar.
"""
from __future__ import annotations

import html
import random
from pathlib import Path

import engine as E

STYLES = {
    # fondo, tinta, acento, imagen en blanco y negro
    "papel": ("#ECE8E1", "#121212", "#D7193A", True),
    "negro": ("#0C0C0D", "#FFFFFF", "#E0203F", True),
    "rojo": ("#C8102E", "#FFFFFF", "#111111", True),
    "video": ("transparent", "#FFFFFF", None, False),   # sobre el video, sin fondo
}
STYLE_LABEL = {"papel": "Papel, negro y un rojo", "negro": "Negro con rojo", "rojo": "Rojo intenso",
               "video": "Sobre el video"}
LAYOUTS = ("palabra", "imagen", "circulo", "lluvia")
LAYOUT_LABEL = {"palabra": "Palabra grande", "imagen": "Imagen con bloque", "circulo": "Imagen en círculo",
                "lluvia": "Lluvia de imágenes"}


def _fit(text: str, width: float, k: float, base=230, ratio=0.56) -> float:
    longest = max([len(w) for w in text.split()] + [1])
    return max(60 * k, min(base * k, width / (ratio * max(longest, 3))))


def build(p: dict, a: dict, geo: dict, kit: dict, acc_default: str, fonts) -> tuple[str, str, str, list]:
    """→ (body, css, js, archivos extra)."""
    W, H, k = geo["W"], geo["H"], geo["k"]
    s = lambda v: f"{v * k:.1f}px"  # noqa: E731
    dur = max(0.8, float(a.get("dur") or 2.5))
    est = a.get("estilo") if a.get("estilo") in STYLES else "papel"
    bg, ink, acc, mono = STYLES[est]
    acc = acc or acc_default
    lay = a.get("layout") if a.get("layout") in LAYOUTS else "palabra"
    text = html.escape(str(a.get("text") or ""))
    sub = html.escape(str(a.get("sub") or ""))
    post = html.escape(str(a.get("post") or ""))
    head = html.escape(str(a.get("head") or ""))
    tall = H > W * 1.05
    files = []
    img = ""
    if a.get("img"):
        src = E.project_dir(p["id"]) / str(a["img"])
        if src.exists():
            img = "img" + src.suffix.lower()
            files.append((src, img))
    if not img and lay != "palabra":
        lay = "palabra"
    filt = "grayscale(1) contrast(1.12) brightness(1.02)" if mono else "none"
    words = "".join(f'<span class="w"><span>{w}</span></span> ' for w in text.split())
    side = not tall and lay in ("imagen", "circulo")
    fitw = W * (0.84 if tall else 0.38 if side else 0.6)
    big = _fit(text, fitw, k, base=210)
    lines = 1
    room, cur = W * (0.84 if tall else 0.42 if side else 0.8), 0.0
    for w in text.split():   # cuántas líneas ocupa la palabra grande, para ubicar lo demás sin que se encime
        ww = (len(w) + 0.35) * big * 0.56
        if cur and cur + ww > room:
            lines, cur = lines + 1, 0.0
        cur += ww
    bh = lines * big * 0.98
    grain = ("background-image:radial-gradient(rgba(0,0,0,.06) 1px,transparent 1.2px),"
             "radial-gradient(rgba(0,0,0,.04) 1px,transparent 1.2px);background-size:7px 7px,11px 11px;"
             "background-position:0 0,3px 5px;") if est == "papel" else ""
    shade = ("background:linear-gradient(rgba(0,0,0,.45),rgba(0,0,0,.15) 35%,rgba(0,0,0,.15) 65%,rgba(0,0,0,.55));"
             if est == "video" else "")
    css = f'''#bg{{position:absolute;inset:0;background:{bg};{grain}{shade}}}
    .w{{display:inline-block;overflow:hidden;vertical-align:top;padding:0 .02em .2em;margin-bottom:-.2em}} .w>span{{display:inline-block}}
    .big{{font-family:var(--fd);font-weight:var(--wd);font-size:{big:.0f}px;line-height:.98;letter-spacing:-.045em}}
    .sub{{font-family:var(--fb);font-weight:var(--wb);font-size:{s(56)};line-height:1.2;letter-spacing:-.015em;padding:{s(6)} 0}}
    .head{{position:absolute;left:{s(70)};right:{s(70)};top:{geo["top"] + 70 * k:.0f}px;display:flex;justify-content:space-between;
          font-family:var(--fb);font-weight:var(--wb);font-size:{s(26)};color:{ink};opacity:.75;border-bottom:{s(2)} solid {ink};padding-bottom:{s(10)}}}
    .im{{position:absolute;background-size:cover;background-position:center;filter:{filt}}}
    .blk{{position:absolute;background:{acc}}}'''
    head_html = f'<div class="head"><span>{head}</span><span>{html.escape(str(a.get("n") or ""))}</span></div>' if head else ""
    out = dur - 0.2
    cx, cy = W / 2, H * (0.46 if tall else 0.5)
    m = 84 * k                                     # margen
    al = "left" if tall else "center"
    block = lambda top, color=ink, sh="": (        # noqa: E731  línea de antes · palabra · línea de después
        f'<div id="tx" style="position:absolute;left:{m:.0f}px;right:{m:.0f}px;top:{top:.0f}px;text-align:{al};color:{color};{sh}">'
        + (f'<div class="sub" id="sb">{sub}</div>' if sub else "")
        + f'<div class="big" id="bw">{words}</div>'
        + (f'<div class="sub" id="sp">{post}</div>' if post else "") + "</div>")
    subh = lambda t: (70 * k * (1 + (len(t) > 32))) if t else 0  # noqa: E731
    th = subh(sub) + bh + subh(post)
    glow = f"text-shadow:0 {3 * k:.0f}px {22 * k:.0f}px rgba(0,0,0,.6)"
    late = min(0.9, dur * 0.35)
    text_js = f'''
          .from("#bw .w>span",{{yPercent:130,duration:.5,ease:"power4.out",stagger:.06}},.18)''' + (
        f'''
          .from("#sb",{{opacity:0,y:{14 * k:.0f},duration:.35,ease:"power2.out"}},.05)''' if sub else "") + (
        f'''
          .from("#sp",{{opacity:0,y:{14 * k:.0f},duration:.35,ease:"power2.out"}},{late:.2f})''' if post else "")

    if lay == "imagen":
        iw = W - 2 * m if tall else W * 0.42
        ih = iw * (0.84 if tall else 0.8)
        ix = m if tall else W * 0.08
        iy = geo["top"] + 190 * k if tall else H * 0.18
        ty = iy + ih + 56 * k if tall else cy - th / 2
        body = f'''<div id="bg"></div>{head_html}
          <div class="blk" id="blk" style="left:{ix + 34 * k:.0f}px;top:{iy - 34 * k:.0f}px;width:{iw:.0f}px;height:{ih:.0f}px"></div>
          <div id="fr" style="position:absolute;overflow:hidden;left:{ix:.0f}px;top:{iy:.0f}px;width:{iw:.0f}px;height:{ih:.0f}px"><div class="im" id="im" style="inset:0;background-image:url('{img}')"></div></div>
          {block(ty) if tall else f'<div style="position:absolute;left:{ix + iw + 10 * k:.0f}px;right:0;top:0;bottom:0">{block(cy - th / 2)}</div>'}'''
        js = f'''tl.from("#blk",{{x:{-34 * k:.0f},y:{34 * k:.0f},duration:.6,ease:"power3.out"}},.12)
          .fromTo("#fr",{{clipPath:"inset(0 0 100% 0)"}},{{clipPath:"inset(0 0 0% 0)",duration:.6,ease:"power3.inOut"}},0)
          .fromTo("#im",{{scale:1.16}},{{scale:1.02,duration:{dur:.2f},ease:"power1.out"}},0)''' + text_js
    elif lay == "circulo":
        r = W * 0.35 if tall else H * 0.3
        ccx, ccy = (cx, geo["top"] + 170 * k + r) if tall else (W * 0.28, H * 0.54)
        ty = ccy + r + 60 * k if tall else cy - th / 2
        body = f'''<div id="bg"></div>{head_html}
          <div class="blk" id="blk" style="left:{ccx - r:.0f}px;top:{ccy - r:.0f}px;width:{2 * r:.0f}px;height:{2 * r:.0f}px;border-radius:50%"></div>
          <div id="fr" style="position:absolute;overflow:hidden;border-radius:50%;left:{ccx - r * 0.93:.0f}px;top:{ccy - r * 0.93:.0f}px;width:{1.86 * r:.0f}px;height:{1.86 * r:.0f}px"><div class="im" id="im" style="inset:0;background-image:url('{img}')"></div></div>
          {block(ty) if tall else f'<div style="position:absolute;left:{W * 0.5:.0f}px;right:0;top:0;bottom:0">{block(cy - th / 2)}</div>'}'''
        js = f'''tl.from("#blk",{{scale:0,duration:.5,ease:"power3.out"}},0)
          .from("#fr",{{scale:0,duration:.55,ease:"power3.out"}},.1)
          .fromTo("#im",{{scale:1.14}},{{scale:1.02,duration:{dur:.2f},ease:"power1.out"}},0)''' + text_js
    elif lay == "lluvia":
        rnd = random.Random(str(a.get("id")) + text)
        tiles = []
        cols, rows = (3, 6) if tall else (6, 3)
        cw, ch = W / cols, H / rows
        for i in range(cols * rows):
            c_, r_ = i % cols, i // cols
            z = rnd.uniform(1.0, 1.35)
            tiles.append(f'<div class="im bl" style="left:{c_ * cw + rnd.uniform(-.12, .12) * cw:.0f}px;top:{r_ * ch + rnd.uniform(-.1, .1) * ch:.0f}px;'
                         f'width:{cw * z:.0f}px;height:{ch * z:.0f}px;background-image:url(\'{img}\');'
                         f'background-position:{rnd.randint(0, 100)}% {rnd.randint(0, 100)}%;transform:rotate({rnd.uniform(-7, 7):.1f}deg);'
                         f'box-shadow:0 {s(8)} {s(26)} rgba(0,0,0,.4)"></div>')
        body = f'''<div id="bg" style="background:{acc}"></div>{"".join(tiles)}
          <div id="sh" style="position:absolute;inset:0;background:rgba(10,10,10,.5)"></div>{block(cy - th / 2, "#fff", glow)}'''
        js = f'''tl.from(".bl",{{y:-{H * 1.1:.0f},duration:.55,ease:"power2.in",stagger:{{amount:.7,from:"end"}}}},0)
          .from("#sh",{{opacity:0,duration:.4}},.5)''' + text_js
    else:  # palabra
        body = f'''<div id="bg"></div>{head_html}{block(cy - th / 2, ink, glow if est == "video" else "")}
          <div class="blk" id="blk" style="{f"left:{m:.0f}px" if tall else f"left:{cx - 70 * k:.0f}px"};top:{cy + th / 2 + 40 * k:.0f}px;width:{s(140)};height:{s(12)}"></div>'''
        js = f'''tl.from("#blk",{{scaleX:0,transformOrigin:"0 50%",duration:.45,ease:"power3.out"}},.35)''' + text_js
    js += f'''
          .to("#layer",{{opacity:{0 if est == "video" else 1},duration:.2,ease:"power1.in"}},{out:.2f});'''
    return body, css, js, files
