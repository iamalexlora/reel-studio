"""Asistente de Reel Studio: le escribes qué quieres y arma escenas animadas frase por frase.

Funciona con la IA gratuita (por defecto) o con Claude si pusiste tu clave. Si no hay internet,
usa un plan automático sencillo para que nunca te quedes sin escenas.
"""
from __future__ import annotations

import re
import time
import unicodedata
import uuid
from pathlib import Path

import ai
import engine as E
import escenas as S

STOP = set("""a al algo ante con contra de del desde el ella ellas ellos en entre era es esa ese eso esta este esto
estos estas fue ha han hay la las le les lo los me mi mis muy no nos o para pero por que qué se si sin sobre son su sus
te tu tus un una uno unos unas y ya yo the and of to in is it you that this for was with on are as at be he his i we""".split())

SYSTEM = """Eres el editor de video de Reel Studio. Conviertes la voz de un video corto (reel) en escenas animadas
de tipografía en movimiento, una por frase o idea, como los editores profesionales de redes sociales.

Recibes la transcripción numerada [n] con tiempos y el pedido del usuario. Respondes SOLO un JSON válido, sin texto extra:
{
 "respuesta": "1 o 2 frases en español, en tono cercano, contando lo que hiciste",
 "estilo": "papel" | "negro" | "rojo" | "video",
 "escenas": [
   {"desde": n, "hasta": n,
    "texto": "1 a 3 palabras CLAVE dichas en ese tramo (las más fuertes)",
    "sub": "frase corta de apoyo dicha en ese tramo (opcional, máx 6 palabras)",
    "layout": "palabra" | "imagen" | "circulo" | "lluvia",
    "imagen": {"fuente": "video" | "foto" | "ia" | "ninguna", "busqueda": "en inglés, 2-5 palabras para buscar/generar"},
    "nota": "en español, 4-9 palabras: qué pasa en pantalla (ej.: «Lluvia de balones al decir miles»)"}
 ]
}
Reglas:
- Cubre todo el video en orden, sin huecos ni solapes: cada escena empieza donde termina la anterior (desde = hasta anterior + 1).
- Escenas de 1 a 4 segundos. Usa las palabras tal cual se dicen (no cambies ni inventes palabras).
- Estilo: "video" deja ver el video debajo con el texto encima (úsalo por defecto si el video muestra un lugar, producto o
  persona que hay que ver, como inmuebles). "papel" = fondo papel, negro y un rojo; "negro" y "rojo" son fondos lisos.
  Si el usuario pide un estilo o describe colores, respétalo.
- Layouts: "palabra" para ideas abstractas; "imagen" para algo concreto; "circulo" para la persona que habla o un lugar;
  "lluvia" para cantidades o algo que se repite (miles, muchos). Varía, no repitas el mismo layout más de 2 veces seguidas.
- Si el usuario solo pregunta o conversa y no pide armar ni cambiar escenas, contesta en "respuesta" y deja "escenas": [].
- Si ya hay escenas y pide un cambio, devuelve la lista completa con ese cambio y lo demás igual.
- "texto" debe ser copiado de las palabras dichas en ese tramo, sin inventar.
- Usa pocas imágenes "foto" o "ia" (máximo 3 en total); prefiere "video".
- Imagen: "video" usa un cuadro del propio video de ese momento (lo mejor para mostrar el lugar o a la persona);
  "foto" busca una foto libre; "ia" genera una imagen; "ninguna" solo texto.
"""


def _say(pid: str, text: str, scenes: list | None = None, who="ia"):
    def fn(q):
        q.setdefault("chat", []).append({"id": uuid.uuid4().hex[:6], "who": who, "text": text, "t": time.time(),
                                         **({"scenes": scenes} if scenes else {})})
        q["chat"] = q["chat"][-120:]
    E.update(pid, fn)


def transcript(p: dict) -> tuple[list[dict], dict]:
    """Palabras que salen en el video final, con su tiempo final y su origen."""
    pl = E.plan(p)
    m = E.word_mapper(pl)
    out = []
    for w in p.get("words", []):
        if w.get("cut"):
            continue
        r = m(w.get("clip"), w["start"], w["end"])
        if r:
            out.append({"text": w["text"], "t0": r[0], "t1": r[1], "clip": w.get("clip"), "src": w["start"]})
    out.sort(key=lambda x: x["t0"])
    return out, pl


def _prompt_lines(words: list[dict]) -> str:
    lines, cur = [], []
    for i, w in enumerate(words):
        cur.append(f"[{i}]{w['text']}")
        if re.search(r"[.?!…]$", w["text"]) or len(cur) >= 14:
            lines.append(f"{words[i - len(cur) + 1]['t0']:.1f}s " + " ".join(cur))
            cur = []
    if cur:
        lines.append(f"{words[len(words) - len(cur)]['t0']:.1f}s " + " ".join(cur))
    return "\n".join(lines)


def _key_words(ws: list[dict], n=2) -> str:
    cand = [re.sub(r"[^\wáéíóúñü+$%]", "", w["text"], flags=re.I) for w in ws]
    cand = [c for c in cand if c and c.lower() not in STOP]
    if not cand:
        return ws[0]["text"].strip(".,;:¿?¡!") if ws else ""
    best = sorted(cand, key=len, reverse=True)[:n]
    return " ".join(c for c in cand if c in best)[:40]


def offline_plan(words: list[dict], style="video") -> dict:
    """Plan sin IA: una escena por frase, con la palabra más larga resaltada."""
    groups, cur = [], []
    for i, w in enumerate(words):
        cur.append(i)
        dur = words[cur[-1]]["t1"] - words[cur[0]]["t0"]
        if re.search(r"[.?!…,;]$", w["text"]) and dur > 1.2 or dur > 3.2:
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    lays = ["palabra", "circulo", "palabra", "imagen"]
    sc = []
    for gi, g in enumerate(groups):
        ws = [words[i] for i in g]
        lay = lays[gi % len(lays)]
        sc.append({"desde": g[0], "hasta": g[-1], "texto": _key_words(ws), "sub": "",
                   "layout": lay, "imagen": {"fuente": "video" if lay != "palabra" else "ninguna", "busqueda": ""},
                   "nota": "Escena automática"})
    return {"respuesta": "Armé una escena por frase con las palabras más fuertes.", "estilo": style, "escenas": sc}


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFD", t.lower())
    return re.sub(r"[^a-z0-9ñ$%+]", "", "".join(c for c in t if unicodedata.category(c) != "Mn"))


def _spoken(x: dict, words: list[dict]) -> tuple[str, str, str]:
    """(lo de antes, palabra grande, lo de después) usando solo lo que se dice en ese tramo (la IA a veces inventa)."""
    span = [words[i]["text"].strip("¿?¡!.,;:…\"«»") for i in range(x["desde"], x["hasta"] + 1)]
    keys = [_norm(w) for w in span]
    want = [_norm(w) for w in str(x.get("texto") or "").split()]
    # la seguidilla más larga de palabras pedidas que de verdad aparece junta en la voz
    best = (0, 0)
    for i in range(len(keys)):
        j = i
        while j < len(keys) and j - i < 3 and keys[j] in want:
            j += 1
        real = [k for k in keys[i:j] if k not in STOP]
        if real and j - i > best[1] - best[0]:
            best = (i, j)
    if best[1] == 0:
        cand = [i for i, k in enumerate(keys) if k and k not in STOP] or [len(keys) - 1]
        i = max(cand, key=lambda n: len(keys[n]))
        best = (i, i + 1)
    i, j = best
    while j - i > 1 and keys[i] in STOP:
        i += 1
    while j - i > 1 and keys[j - 1] in STOP:
        j -= 1
    return " ".join(span[max(0, i - 7):i]), " ".join(span[i:j]), " ".join(span[j:j + 7])


def _tidy(raw: list[dict], words: list[dict]) -> list[dict]:
    """Escenas en orden, sin huecos ni solapes, de 4,5 s como máximo."""
    raw.sort(key=lambda x: (x["desde"], x["hasta"]))
    out, at = [], 0

    def fill(a, b):
        for g in offline_plan(words[a:b + 1])["escenas"]:
            out.append({**g, "desde": g["desde"] + a, "hasta": g["hasta"] + a, "nota": ""})
    for x in raw:
        if x["hasta"] < at:
            continue
        x["desde"] = max(x["desde"], at)
        if x["desde"] > at:
            if x["desde"] - at <= 3 and (out or x["desde"] <= 3):   # hueco chico: lo absorbe esta escena
                x["desde"] = at
            else:
                fill(at, x["desde"] - 1)
        if words[x["hasta"]]["t1"] - words[x["desde"]]["t0"] > 4.5:
            n0 = len(out)
            fill(x["desde"], x["hasta"])
            if len(out) > n0:   # la primera parte conserva la idea de la IA
                out[n0].update({k: x[k] for k in ("layout", "imagen", "nota", "texto") if x.get(k)})
        else:
            out.append(x)
        at = x["hasta"] + 1
    if at < len(words):
        fill(at, len(words) - 1)
    return out


def _image_for(p: dict, sc: dict, words: list[dict], fuente: str, query: str, geo: dict, out_dir: Path) -> str:
    out_dir.mkdir(parents=True, exist_ok=True)
    base = out_dir / uuid.uuid4().hex[:8]
    order = {"video": ["video"], "foto": ["foto", "video"], "ia": ["ia", "foto", "video"]}.get(fuente, [])
    for f in order:
        try:
            if f == "video":
                w = words[min(len(words) - 1, (sc["desde"] + sc["hasta"]) // 2)]
                c = E.clip_by_id(p, w["clip"])
                if not c:
                    continue
                path = ai.video_frame(E.clip_path(p, c), w["src"], base.with_suffix(".jpg"))
            elif f == "foto" and query:
                path = ai.normalize_image(ai.photo_free(query, base.with_suffix(".img")))
            elif f == "ia" and query:
                tall = geo["H"] > geo["W"]
                path = ai.image_ai(query + ", photorealistic, cinematic light, high detail",
                                   768 if tall else 1024, 1024 if tall else 768, base.with_suffix(".img"), tries=1)
                path = ai.normalize_image(path)
            else:
                continue
            return str(path.relative_to(E.project_dir(p["id"]))).replace("\\", "/")
        except Exception:
            continue
    return ""


WANTS = re.compile(r"escena|anima|frase por frase|tipograf|\bpapel\b|arma|edita|ejemplo", re.I)


def source_at(p: dict, t: float) -> tuple[dict | None, float]:
    """Qué clip y qué momento del original se ve en el segundo t del video final."""
    for it in reversed(E.plan(p)["items"]):
        if it["kind"] == "clip" and t >= it["start"]:
            left = t - it["start"]
            for a, b in it["segs"]:
                if left <= b - a:
                    return E.clip_by_id(p, it["clip"]), a + left
                left -= b - a
            return E.clip_by_id(p, it["clip"]), max(0.0, it["segs"][-1][1] - 0.1)
    return None, 0.0


def change_image(pid: str, aid: str, source: str, query: str, t: float) -> dict:
    """Cambia la imagen de una escena: cuadro del video, foto libre o imagen generada."""
    p = E.load(pid)
    d = E.project_dir(pid) / "media" / "escenas"
    d.mkdir(parents=True, exist_ok=True)
    base = d / uuid.uuid4().hex[:8]
    if source == "video":
        c, src = source_at(p, t)
        if not c:
            raise RuntimeError("no hay video en ese momento")
        path = ai.video_frame(E.clip_path(p, c), src, base.with_suffix(".jpg"))
    elif not query:
        raise RuntimeError("escribe qué quieres ver en la imagen")
    elif source == "foto":
        path = ai.normalize_image(ai.photo_free(query, base.with_suffix(".img")))
    else:
        path = ai.normalize_image(ai.image_ai(query + ", photorealistic, cinematic light", 768, 1024, base.with_suffix(".img")))
    rel = path.relative_to(E.project_dir(pid)).as_posix()

    def fn(q):
        a = next((x for x in q.get("anims", []) if x.get("id") == aid), None)
        if a:
            a["img"] = rel
            if a.get("layout", "palabra") == "palabra":
                a["layout"] = "imagen"
    E.update(pid, fn)
    return {"img": rel}


def run(pid: str, text: str, prog=lambda f, m="": None) -> dict:
    p = E.load(pid)
    if not WANTS.search(text):   # ajustes directos («subtítulos amarillos», «que dure 1 minuto»): sin IA y al instante
        import pedido as PD
        box = {}

        def adj(q):
            box["got"] = PD.apply_now(q, text)
            if box["got"]:
                E.add_log(q, "auto", "Pedido aplicado: " + ", ".join(box["got"]) + ".")
        E.update(pid, adj)
        if box["got"]:
            _say(pid, "Hecho: " + ", ".join(box["got"]) + ".")
            return {"escenas": 0, "ajustes": box["got"]}
        p = E.load(pid)
    words, pl = transcript(p)
    if not words:
        _say(pid, "Para armar escenas necesito la voz transcrita. Transcribe el video en la sección Texto y vuelve a pedírmelo.")
        return {"escenas": 0}
    prog(0.05, "Leyendo la voz…")
    hist = [m for m in (p.get("chat") or []) if m.get("who") in ("tu", "ia")][-6:]
    msgs = []
    for m in hist:
        msgs.append({"role": "user" if m["who"] == "tu" else "assistant", "content": m["text"]})
    if msgs and msgs[-1]["role"] == "user":
        msgs.pop()
    cur = [a for a in (p.get("anims") or []) if a.get("auto") == "asistente"]
    now = ("Escenas actuales: " + "; ".join(f"{a['start']:.1f}s «{a['text']}» ({a.get('layout')}, {a.get('estilo')})" for a in cur) + "\n"
           if cur else "")
    msgs.append({"role": "user", "content": now + f"Duración del video: {pl['total']:.1f} s.\nTranscripción:\n{_prompt_lines(words)}\n\n"
                                            f"Pedido: {text}"})
    engine_used = "automático"
    try:
        prog(0.12, "Pensando las escenas…")
        raw, engine_used = ai.chat(SYSTEM, msgs)
        plan = ai.parse_json(raw)
        if not plan.get("escenas"):
            _say(pid, str(plan.get("respuesta") or "¿Quieres que arme escenas animadas con lo que se dice en el video?")[:900])
            return {"escenas": 0, "motor": engine_used}
    except Exception as ex:
        if not WANTS.search(text):
            _say(pid, f"No pude responder: {str(ex)[:200]}. Inténtalo de nuevo en un momento.")
            return {"escenas": 0}
        style = next((k for k in ("papel", "negro", "rojo") if re.search(rf"\b{k}\b", text, re.I)), "video")
        plan = offline_plan(words, style)
        engine_used = "automático"
        plan["respuesta"] = f"No pude usar la IA: {str(ex)[:200]}. Armé una versión automática, una escena por frase."
    est = plan.get("estilo") if plan.get("estilo") in S.STYLES else "video"
    raw_sc = [x for x in plan.get("escenas", []) if isinstance(x, dict)]
    clean = []
    for x in raw_sc:
        try:
            a_, b_ = int(x.get("desde", 0)), int(x.get("hasta", 0))
        except Exception:
            continue
        a_, b_ = max(0, min(a_, len(words) - 1)), max(0, min(b_, len(words) - 1))
        if b_ < a_:
            a_, b_ = b_, a_
        x["desde"], x["hasta"] = a_, b_
        clean.append(x)
    clean = _tidy(clean, words)
    slow_until = time.time() + 100   # tiempo total para fotos e imágenes de internet; pasado eso, cuadros del video
    geo = E.geometry(p["settings"].get("format", "vertical"), 1080)
    img_dir = E.project_dir(pid) / "media" / "escenas"
    pref = ai.load_conf().get("images", "auto")
    head = (p.get("name") or "")[:40]
    new = []
    _say(pid, plan.get("respuesta") or "Armando escenas…")
    for i, x in enumerate(clean):
        t0 = words[x["desde"]]["t0"]
        nxt = clean[i + 1]["desde"] if i + 1 < len(clean) else None
        t1 = words[nxt]["t0"] if nxt is not None else min(pl["total"], words[x["hasta"]]["t1"] + 0.35)
        if t1 - t0 < 0.5:
            continue
        lay = x.get("layout") if x.get("layout") in S.LAYOUTS else "palabra"
        im = x.get("imagen") or {}
        fuente = im.get("fuente") if im.get("fuente") in ("video", "foto", "ia") else "ninguna"
        if pref != "auto" and fuente != "ninguna":
            fuente = {"fotos": "foto"}.get(pref, pref)
        prog(0.2 + 0.75 * i / max(1, len(clean)), f"Escena {i + 1} de {len(clean)}: «{x.get('texto', '')}»")
        img = ""
        if lay != "palabra" and fuente != "ninguna":
            if fuente != "video" and time.time() > slow_until:
                fuente = "video"
            img = _image_for(p, x, words, fuente, str(im.get("busqueda") or x.get("texto") or ""), geo, img_dir)
        if not img and lay != "palabra":
            lay = "palabra"
        sub, txt, post = _spoken(x, words)
        if i == 0 and t0 < 1.5:
            t0 = 0.0
        new.append({"id": uuid.uuid4().hex[:6], "kind": "escena", "text": txt, "sub": sub, "post": post,
                    "layout": lay, "estilo": est, "img": img, "head": head if est == "papel" else "",
                    "n": str(i + 1), "nota": str(x.get("nota") or "")[:80], "pos": "centro", "auto": "asistente",
                    "start": round(t0, 2), "dur": round(t1 - t0, 2), "on": True})
        if len(new) % 3 == 0 or i == len(clean) - 1:
            batch = new[-(len(new) % 3 or 3):]
            note = next((b["nota"] for b in batch if b.get("nota")), "") or "«" + "», «".join(b["text"] for b in batch) + "»"
            _say(pid, note, scenes=[{"id": b["id"], "img": Path(b["img"]).name if b["img"] else "", "text": b["text"],
                                     "estilo": b["estilo"]} for b in batch])

    def apply(q):
        q["settings"]["subtitles"] = False   # las escenas ya llevan las palabras; con subtítulos se repetirían
        q["anims"] = [a for a in (q.get("anims") or []) if a.get("auto") != "asistente"] + new
        E.add_log(q, "claude" if engine_used == "claude" else "auto",
                  f"Asistente: {len(new)} escenas animadas ({S.STYLE_LABEL[est].lower()}).")
    E.update(pid, apply)
    _say(pid, f"Coloqué {len(new)} escenas y apagué los subtítulos para que el texto no se repita. "
              "Toca una escena para cambiarla.")
    return {"escenas": len(new), "motor": engine_used}
