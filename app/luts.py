"""LUTs y material en log.

- Conversión de cámara (Sony, Canon, Panasonic, Fujifilm, Nikon, DJI, iPhone) a Rec.709 con las fórmulas públicas de cada marca.
- LUTs de estilo incluidos, hechos para Montara.
- LUTs propios (.cube) del usuario, guardados en config/luts para que las actualizaciones no los toquen.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

import engine as E

DIR = E.HOME / "config" / "luts"
CACHE = E.HOME / "config" / "luts" / ".cache"
REC2020 = ((0.708, 0.292), (0.170, 0.797), (0.131, 0.046))
SG3 = ((0.730, 0.280), (0.140, 0.855), (0.100, -0.050))
CANON = ((0.740, 0.270), (0.170, 1.140), (0.080, -0.100))
P709 = ((0.640, 0.330), (0.300, 0.600), (0.150, 0.060))
D65 = (0.3127, 0.3290)
N = 33
VER = 2


def _np():
    import numpy as np
    return np


# Cada curva recibe el código de 10 bits (0-1023) y devuelve luz de la escena (0.18 = gris medio). Fórmulas publicadas por cada marca.
def _slog3(cv):
    np = _np()
    return np.where(cv >= 171.2102946929, 10 ** ((cv - 420) / 261.5) * 0.19 - 0.01, (cv - 95) * 0.01125 / (171.2102946929 - 95))


def _slog2(cv):
    np = _np(); y = (cv - 64) / 876
    return 0.9 * np.where(y >= 0.030001222851889303, (10 ** ((y - 0.646596) / 0.432699) - 0.037584) * 219 / 155,
                          (y - 0.030001222851889303) / 3.53881278538813)


def _clog3(cv):
    np = _np(); y = (cv - 64) / 876; k, g = 0.36726845, 14.98325
    return 0.9 * np.where(y < 0.097465473, -(10 ** ((0.12783901 - y) / k) - 1) / g,
                          np.where(y <= 0.15277891, (y - 0.12512219) / 1.9754798, (10 ** ((y - 0.12240537) / k) - 1) / g))


def _clog2(cv):
    np = _np(); y = (cv - 64) / 876; k, g, o = 0.24136077, 87.099375, 0.092864125
    return 0.9 * np.where(y < o, -(10 ** ((o - y) / k) - 1) / g, (10 ** ((y - o) / k) - 1) / g)


def _vlog(cv):
    np = _np(); v = cv / 1023
    return np.where(v < 0.181, (v - 0.125) / 5.6, 10 ** ((v - 0.598206) / 0.241514) - 0.00873)


def _flog(cv):
    np = _np(); v = cv / 1023
    return np.where(v < 0.100537775223865, (v - 0.092864) / 8.735631, (10 ** ((v - 0.790453) / 0.344676) - 0.009468) / 0.555556)


def _flog2(cv):
    np = _np(); v = cv / 1023
    return np.where(v < 0.100686685370811, (v - 0.092864) / 8.799461, (10 ** ((v - 0.384316) / 0.245281) - 0.064829) / 5.555556)


def _nlog(cv):
    np = _np()
    return np.where(cv < 452, (np.maximum(cv, 0) / 650) ** 3 - 0.0075, np.exp((cv - 619) / 150))


def _dlog(cv):
    np = _np(); v = cv / 1023
    return np.where(v <= 0.14, (v - 0.0929) / 6.025, (10 ** (3.89616 * v - 2.27752) - 0.0108) / 0.9892)


def _applelog(cv):
    np = _np(); p = (cv - 64) / 876
    return np.where(p >= 0.2085, 2 ** ((p - 0.69336945) / 0.08550479) - 0.00964052, np.sqrt(np.maximum(p, 0) / 47.28711236) - 0.05641088)


CAM = {
    "slog3-cine": ("Sony S-Log3 · S-Gamut3.Cine", _slog3, ((0.766, 0.275), (0.225, 0.800), (0.089, -0.087))),
    "slog3": ("Sony S-Log3 · S-Gamut3", _slog3, SG3),
    "slog2": ("Sony S-Log2", _slog2, SG3),
    "clog3": ("Canon Log 3 · Cinema Gamut", _clog3, CANON),
    "clog2": ("Canon Log 2 · Cinema Gamut", _clog2, CANON),
    "vlog": ("Panasonic V-Log", _vlog, ((0.730, 0.280), (0.165, 0.840), (0.100, -0.030))),
    "flog2": ("Fujifilm F-Log2", _flog2, REC2020),
    "flog": ("Fujifilm F-Log", _flog, REC2020),
    "nlog": ("Nikon N-Log", _nlog, REC2020),
    "dlog": ("DJI D-Log", _dlog, ((0.710, 0.310), (0.210, 0.880), (0.090, -0.080))),
    "applelog": ("iPhone Apple Log", _applelog, REC2020),
}


# ---------------------------------------------------------------- LUTs de estilo incluidos (hechos para Montara)
def _curve(x, pts):
    """Curva suave que pasa por los puntos (interpolación monótona)."""
    np = _np()
    px, py = np.array(pts, float).T
    h = np.diff(px); d = np.diff(py) / h
    m = np.concatenate([[d[0]], np.where(d[:-1] * d[1:] > 0, 2 * d[:-1] * d[1:] / (d[:-1] + d[1:] + 1e-9), 0), [d[-1]]])
    i = np.clip(np.searchsorted(px, x) - 1, 0, len(h) - 1); t = (x - px[i]) / h[i]
    return (2*t**3-3*t**2+1)*py[i] + (t**3-2*t**2+t)*h[i]*m[i] + (3*t**2-2*t**3)*py[i+1] + (t**3-t**2)*h[i]*m[i+1]


def _look(c, curve, sat=1.0, shadow=(0, 0, 0), mid=(0, 0, 0), high=(0, 0, 0), greens=0.0, blues=0.0, skin=0.0, mono=None):
    np = _np()
    lum = c @ np.array([0.2126, 0.7152, 0.0722])
    if mono:
        c = np.repeat((c @ np.array(mono))[:, None], 3, 1)
    else:
        hi, lo = c.max(-1), c.min(-1); ch = hi - lo
        gw = np.clip((c[:, 1] - np.maximum(c[:, 0], c[:, 2]) + 0.25 * ch) / (ch + 1e-6), 0, 1) * np.clip(ch * 4, 0, 1)
        bw = np.clip((c[:, 2] - c[:, 0]) / (ch + 1e-6), 0, 1) * np.clip(ch * 4, 0, 1)
        sk = np.clip((c[:, 0] - c[:, 2]) / (ch + 1e-6), 0, 1) * (1 - np.abs(2 * (c[:, 1] - lo) / (ch + 1e-6) - 0.95)).clip(0, 1) * np.clip(ch * 4, 0, 1)
        k = sat * (1 + greens * gw) * (1 + blues * bw) * (1 + skin * sk)
        c = lum[:, None] + (c - lum[:, None]) * k[:, None]
    c = _curve(np.clip(c, 0, 1), curve)
    l2 = np.clip(lum, 0, 1)[:, None]
    ws, wh = (1 - l2) ** 2.2, l2 ** 1.8; wm = np.clip(1 - ws - wh, 0, 1)
    return np.clip(c + ws * np.array(shadow) + wm * np.array(mid) + wh * np.array(high), 0, 1)


STYLE = {
    "boda-luz": ("Boda luminosa", dict(curve=[(0, .035), (.25, .29), (.5, .575), (.8, .87), (1, .985)], sat=.90, mid=(.012, .004, -.008), high=(.010, .004, -.012), greens=-.35, skin=.06)),
    "boda-dorada": ("Boda dorada", dict(curve=[(0, .02), (.25, .245), (.5, .53), (.8, .845), (1, .98)], sat=.96, shadow=(.012, .004, -.006), mid=(.030, .010, -.030), high=(.022, .008, -.040), greens=-.40, blues=-.25)),
    "pelicula": ("Película", dict(curve=[(0, .035), (.2, .165), (.5, .505), (.8, .835), (1, .955)], sat=.92, shadow=(-.012, .004, .014), high=(.016, .006, -.018), greens=-.22, blues=-.10)),
    "cine-teal": ("Azul y naranja", dict(curve=[(0, .012), (.2, .145), (.5, .50), (.8, .845), (1, .98)], sat=.98, shadow=(-.030, .006, .034), mid=(.010, .000, -.006), high=(.026, .008, -.026), greens=-.35, skin=.10)),
    "noche": ("Noche urbana", dict(curve=[(0, .010), (.2, .135), (.5, .475), (.8, .83), (1, .97)], sat=.88, shadow=(-.014, .000, .030), mid=(-.012, .002, .016), high=(.010, .004, .000), greens=-.45)),
    "pastel": ("Pastel", dict(curve=[(0, .085), (.25, .315), (.5, .565), (.8, .835), (1, .955)], sat=.78, shadow=(.004, .000, .012), high=(.010, .000, .004))),
    "vivo-redes": ("Vivo para redes", dict(curve=[(0, .0), (.2, .17), (.5, .535), (.8, .875), (1, 1)], sat=1.14, high=(.006, .003, -.004), skin=-.10)),
    "verde-calmo": ("Naturaleza", dict(curve=[(0, .03), (.25, .235), (.5, .51), (.8, .835), (1, .97)], sat=.94, shadow=(-.006, .006, .002), mid=(.008, .006, -.012), greens=-.15, blues=-.20)),
    "retro": ("Retro", dict(curve=[(0, .075), (.25, .27), (.5, .52), (.8, .79), (1, .915)], sat=.80, shadow=(.012, -.004, .014), mid=(.014, .004, -.014), high=(.010, .006, -.045))),
    "bn-suave": ("Blanco y negro suave", dict(curve=[(0, .045), (.25, .25), (.5, .53), (.8, .84), (1, .965)], mono=(.42, .46, .12))),
    "bn-fuerte": ("Blanco y negro intenso", dict(curve=[(0, .0), (.2, .115), (.5, .51), (.8, .885), (1, 1)], mono=(.50, .42, .08))),
}
BUILTIN = {**{k: {"name": v[0], "kind": "camara"} for k, v in CAM.items()}, **{k: {"name": v[0], "kind": "estilo"} for k, v in STYLE.items()}}


def _npm(prim):
    np = _np()
    m = np.array([[x / y, 1.0, (1 - x - y) / y] for x, y in prim]).T
    w = np.array([D65[0] / D65[1], 1.0, (1 - D65[0] - D65[1]) / D65[1]])
    return m * np.linalg.solve(m, w)


def _tone(x):
    """Curva suave: gris medio en su sitio y luces que se comprimen sin quemarse."""
    np = _np()
    x = np.maximum(x, 0) ** 1.3
    s = 0.18 ** 1.3 * (1 / 0.42 ** 2.4 - 1)
    return (x / (x + s)) ** (1 / 2.4)


def _grid(n):
    np = _np()
    g = np.linspace(0, 1, n)
    b, gr, r = np.meshgrid(g, g, g, indexing="ij")
    return np.stack([r, gr, b], -1).reshape(-1, 3)


def _builtin_table(lid, full=False):
    np = _np()
    q = _grid(N)
    if lid in STYLE:
        return N, _look(q, **STYLE[lid][1])
    _, fn, prim = CAM[lid]
    lin = fn(q * 1023 if full else q * 876 + 64)   # 'full': archivos grabados en rango completo
    rgb = lin @ (np.linalg.inv(_npm(P709)) @ _npm(prim)).T
    y = rgb @ np.array([0.2126, 0.7152, 0.0722])
    # colores fuera de Rec.709: se acercan al gris lo justo para no cortarse
    lo = rgb.min(-1)
    k = np.where(lo < 0, np.clip(y / np.maximum(y - lo, 1e-6), 0, 1), 1)
    rgb = y[:, None] + (rgb - y[:, None]) * (0.25 + 0.75 * k)[:, None]
    return N, np.clip(_tone(rgb), 0, 1)


def parse_cube(text: str):
    """Lee un .cube (3D o 1D) y lo deja en dominio 0-1. Devuelve (tamaño, tabla) con el rojo variando primero."""
    import numpy as np
    size3 = size1 = 0
    lo, hi, rows = [0.0] * 3, [1.0] * 3, []
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln or ln[0] == "#":
            continue
        w = ln.split()
        key = w[0].upper()
        if key == "LUT_3D_SIZE":
            size3 = int(w[1])
        elif key == "LUT_1D_SIZE":
            size1 = int(w[1])
        elif key == "DOMAIN_MIN":
            lo = [float(x) for x in w[1:4]]
        elif key == "DOMAIN_MAX":
            hi = [float(x) for x in w[1:4]]
        elif key in ("LUT_3D_INPUT_RANGE", "LUT_1D_INPUT_RANGE"):
            lo, hi = [float(w[1])] * 3, [float(w[2])] * 3
        elif re.match(r"[-+.\d]", w[0]) and len(w) >= 3:
            rows.append([float(x) for x in w[:3]])
    t = np.array(rows, dtype=float)
    if not (size3 or size1) or max(size3, size1) > 65536 or size3 > 129:
        raise ValueError("Este archivo .cube no se puede leer (no indica su tamaño).")
    if len(t) != (size3 ** 3 if size3 else size1) or not np.isfinite(t).all() or max(size3, size1) < 2:
        raise ValueError("Este archivo .cube está incompleto.")
    plain = lo == [0.0] * 3 and hi == [1.0] * 3
    if size3 and plain and size3 <= 65:
        return size3, t
    n = min(size3, 65) if size3 else N
    g = np.linspace(0, 1, n)
    b, gr, r = np.meshgrid(g, g, g, indexing="ij")
    q = np.stack([r, gr, b], -1).reshape(-1, 3)
    q = np.clip((q - lo) / (np.array(hi) - lo), 0, 1)
    if size1:
        x = np.linspace(0, 1, size1)
        return n, np.stack([np.interp(q[:, i], x, t[:, i]) for i in range(3)], -1)
    return n, _sample(size3, t, q)


def _sample(n, t, q):
    import numpy as np
    p = q * (n - 1)
    i = np.minimum(p.astype(int), n - 2)
    f = p - i
    out = 0
    for c in range(8):
        d = np.array([c & 1, c >> 1 & 1, c >> 2 & 1])
        j = i + d
        w = np.prod(np.where(d == 1, f, 1 - f), -1)
        out = out + t[j[:, 0] + n * (j[:, 1] + n * j[:, 2])] * w[:, None]
    return out


def _text(n, t, title=""):
    head = f'TITLE "{title}"\nLUT_3D_SIZE {n}\n'
    return head + "\n".join("%.6f %.6f %.6f" % tuple(r) for r in t) + "\n"


def _index() -> dict:
    try:
        return json.loads((DIR / "lista.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_index(ix):
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = DIR / "lista.tmp"
    tmp.write_text(json.dumps(ix, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(DIR / "lista.json")


def listing() -> list:
    own = [{"id": k, "name": v["name"], "kind": "propio"} for k, v in _index().items() if (DIR / f"{k}.cube").exists()]
    return [{"id": k, **v} for k, v in BUILTIN.items()] + sorted(own, key=lambda x: x["name"].lower())


def add(name: str, data: bytes) -> dict:
    n, t = parse_cube(data.decode("utf-8-sig", errors="replace"))
    lid = "u" + hashlib.sha1(data).hexdigest()[:11]
    DIR.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[\x00-\x1f\"]", "", name).strip()[:80] or "LUT"
    (DIR / f"{lid}.cube").write_text(_text(n, t, re.sub(r"[^\x20-\x7e]", "", name)), encoding="ascii")
    ix = _index()
    ix[lid] = {"name": name, "t": int(time.time())}
    _save_index(ix)
    return {"id": lid, "name": name, "kind": "propio"}


def remove(lid: str):
    if re.fullmatch(r"u[0-9a-f]{11}", lid or ""):
        ix = _index()
        ix.pop(lid, None)
        _save_index(ix)
        (DIR / f"{lid}.cube").unlink(missing_ok=True)


def path(lid: str) -> Path | None:
    full = (lid or "").endswith("-full")
    base = lid[:-5] if full else lid
    if base in BUILTIN:
        CACHE.mkdir(parents=True, exist_ok=True)
        f = CACHE / f"{lid}-v{VER}.cube"
        if not f.exists():
            tmp = f.with_suffix(".tmp")
            tmp.write_text(_text(*_builtin_table(base, full), lid), encoding="ascii")
            tmp.replace(f)
        return f
    if re.fullmatch(r"u[0-9a-f]{11}", lid or ""):
        f = DIR / f"{lid}.cube"
        return f if f.exists() else None
    return None


def mixed(lid: str, mix: float) -> Path | None:
    """El LUT con su intensidad ya aplicada (1 = completo)."""
    src = path(lid)
    mix = round(max(0.0, min(1.0, mix)), 2)
    if not src or mix <= 0:
        return None
    if mix >= 1:
        return src
    import numpy as np
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"{lid}-v{VER}-{round(mix * 100)}.cube"
    if not f.exists():
        n, t = parse_cube(src.read_text(encoding="ascii"))
        ident = _grid(n)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(_text(n, ident + (t - ident) * mix, lid), encoding="ascii")
        tmp.replace(f)
    return f


def active(p: dict, c: dict | None) -> list:
    """LUTs que tocan a un clip, en orden: conversión de cámara y después el LUT de estilo."""
    g = p["settings"].get("grade", {})
    log = (c or {}).get("log") or ""
    if log in CAM and ((c or {}).get("color") or {}).get("range") == "pc":
        log += "-full"
    out = [(log, 1.0), (g.get("lut") or "", float(g.get("lutMix", 1) or 0))]
    return [(i, m) for i, m in out if i and m > 0.004 and path(i)]


def ffmpeg(p: dict, c: dict | None) -> str:
    fs = [f for f in (mixed(i, m) for i, m in active(p, c)) if f]
    if not fs:
        return ""
    esc = lambda f: str(f).replace("\\", "/").replace(":", "\\:").replace("'", "\\'").replace(",", "\\,").replace("[", "\\[").replace("]", "\\]")  # noqa: E731
    space = ((c or {}).get("color") or {}).get("space", "")
    m = "bt2020" if "2020" in space and not (c or {}).get("hdr") else "bt709"
    return (f"scale=in_color_matrix={m},format=gbrp10le,"
            + ",".join(f"lut3d=file='{esc(f)}':interp=tetrahedral" for f in fs)
            + ",scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709")


def detect_log(f: Path) -> str:
    """Curva con la que se grabó, según los datos que la cámara deja escritos dentro del archivo ('' si no lo dice)."""
    try:
        size = f.stat().st_size
        with open(f, "rb") as h:
            raw = h.read(4 << 20)
            if size > 4 << 20:
                h.seek(max(4 << 20, size - (12 << 20)))
                raw += h.read()
    except OSError:
        return ""
    for x in (f.with_name(f.stem + "M01.XML"), f.with_suffix(".XML")):
        if x.is_file() and x.stat().st_size < 1 << 20:
            raw += x.read_bytes()
    g = re.search(rb'CaptureGammaEquation"\s+value="([^"]+)"', raw)   # Sony
    if g:
        v = g.group(1).lower()
        pr = re.search(rb'CaptureColorPrimaries"\s+value="([^"]+)"', raw)
        if re.search(rb"s-?log3", v):
            return "slog3-cine" if not pr or b"cine" in (v + pr.group(1).lower()) else "slog3"
        return "slog2" if re.search(rb"s-?log2", v) else ""
    if re.search(rb"<CaptureGamma>\s*V-?Log", raw, re.I):   # Panasonic
        return "vlog"
    return ""


def looks_log(stats: dict) -> bool:
    """Imagen muy plana y con poco color: casi siempre es log que la cámara no dejó anotado."""
    return bool(stats) and stats.get("contrast", 255) < 105 and stats.get("sat", 99) < 13 and 75 < stats.get("y", 0) < 150
