"""Genera todos los archivos de marca de Montara: logo, íconos de Mac y Windows y sonido de entrada."""
import subprocess, sys, wave
from pathlib import Path
import numpy as np

R = Path(__file__).resolve().parent.parent
Y, W, K = "#F2CB3D", "#F4F3EF", "#161615"
LEFT, RIGHT = "350,262 556,382 496,672 350,758", "630,425 780,512 588,624"


def poly(p, c, extra=""):
    return f'<polygon {extra}points="{p}" fill="{c}" stroke="{c}" stroke-width="30" stroke-linejoin="round"/>'


ICON = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024">
  <defs><linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#242422"/><stop offset="1" stop-color="#111110"/></linearGradient></defs>
  <rect x="100" y="100" width="824" height="824" rx="186" fill="url(#bg)"/>
  <rect x="102" y="102" width="820" height="820" rx="184" fill="none" stroke="#fff" stroke-opacity=".08" stroke-width="3"/>
  <g transform="translate(-48 2)">{poly(LEFT, W)}{poly(RIGHT, Y)}</g>
</svg>
'''


def images():
    from playwright.sync_api import sync_playwright
    from PIL import Image
    for d in ("assets", "app/static"):
        (R / d / "logo.svg").write_text(ICON)
    with sync_playwright() as p:
        b = p.chromium.launch()
        def shot(size, out, crop):
            pg = b.new_page(viewport={"width": size, "height": size})
            vb = "0 0 1024 1024" if not crop else "92 92 840 840"
            pg.set_content(f"<style>*{{margin:0}}svg{{display:block;width:{size}px;height:{size}px}}</style>" + ICON.replace("0 0 1024 1024", vb, 1))
            pg.screenshot(path=str(out), omit_background=True); pg.close()
        shot(1024, R / "assets/logo-1024.png", False)
        for d in ("assets", "app/static"):
            shot(256, R / d / "logo-256.png", True); shot(64, R / d / "logo-64.png", True)
        tmp = []
        for s in (256, 128, 64, 48, 32, 24, 16):
            f = Path(f"/tmp/ico{s}.png"); shot(s, f, True); tmp.append(Image.open(f).convert("RGBA"))
        b.close()
    tmp[0].save(R / "assets/ReelStudio.ico", sizes=[i.size for i in tmp], append_images=tmp[1:])
    Image.open(R / "assets/logo-1024.png").save(R / "assets/ReelStudio.icns")


def sound():
    """Sincronizado con la animación: aire (0,1 s), corte (0,66 s), apertura con acorde (0,82 s)."""
    sr, T = 48000, 3.6
    n = int(sr * T); t = np.arange(n) / sr; rng = np.random.default_rng(7)
    out = np.zeros((n, 2))
    def band(x, lo, hi):
        X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x), 1 / sr)
        return np.fft.irfft(X / (1 + (lo / np.maximum(f, 1)) ** 4) / (1 + (f / hi) ** 4), len(x))
    env = lambda at, a, d: np.where(t < at, 0, np.minimum(1, (t - at) / a) * np.exp(-np.maximum(0, t - at - a) / d))  # noqa: E731
    # aire que crece y se frena en el corte
    air = np.stack([band(rng.standard_normal(n), 250, 2200) for _ in range(2)], 1)
    rise = np.clip((t - .08) / .56, 0, 1) ** 2.2 * np.clip((.70 - t) / .05, 0, 1)
    out += air * rise[:, None] * .10
    # corte: seco, corto y sin brillo molesto
    cut = band(rng.standard_normal(n), 1500, 5200) * env(.655, .002, .016) * .30
    cut += np.sin(2 * np.pi * (420 * t + 0)) * env(.655, .002, .022) * .05
    out += cut[:, None]
    # golpe grave
    ph = 2 * np.pi * np.cumsum(46 + 48 * np.exp(-np.maximum(0, t - .79) / .035)) / sr
    out += (np.sin(ph) * env(.79, .006, .22) * .34)[:, None]
    # acorde cálido abierto (re mayor con novena)
    dry = np.zeros((n, 2))
    for i, (f0, g, pan) in enumerate([(73.42, .20, .5), (146.83, .17, .42), (220.0, .15, .60), (293.66, .12, .36), (369.99, .10, .64), (659.26, .035, .5)]):
        at = .80 + .022 * i; v = 0
        for h, a, d in ((1, 1, 1.15), (2, .30, .62), (3, .11, .34), (4, .04, .2)):
            for det in (-.0011, .0011):
                v = v + np.sin(2 * np.pi * f0 * h * (1 + det) * (t - at)) * env(at, .014 + .01 * i, d) * a * .5
        dry += np.stack([v * np.cos(pan * np.pi / 2), v * np.sin(pan * np.pi / 2)], 1) * g
    out += dry
    # sala: reverberación corta y oscura
    m = int(sr * 1.5); tt = np.arange(m) / sr
    wet = np.zeros((n, 2)); src = dry + out * .25
    for c in range(2):
        ir = band(rng.standard_normal(m), 180, 3200) * np.exp(-tt / .38) * np.clip(tt / .012, 0, 1)
        ir /= np.sqrt((ir ** 2).sum())
        L = n + m; wet[:, c] = np.fft.irfft(np.fft.rfft(src[:, c], L) * np.fft.rfft(ir, L), L)[:n]
    out += wet * .30
    out *= np.clip((T - t) / .9, 0, 1)[:, None] ** 1.5
    out = np.tanh(out * 1.1); out *= .5 / np.abs(out).max()
    w = Path("/tmp/entrada.wav")
    with wave.open(str(w), "wb") as h:
        h.setnchannels(2); h.setsampwidth(2); h.setframerate(sr); h.writeframes((out * 32767).astype("<i2").tobytes())
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(w), "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(R / "app/static/inicio.m4a")], check=True)


if __name__ == "__main__":
    what = sys.argv[1:] or ["images", "sound"]
    if "images" in what: images()
    if "sound" in what: sound()
