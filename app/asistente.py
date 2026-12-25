"""Asistente de Zenda: le escribes qué quieres y arma escenas animadas frase por frase.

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

WEAK = set("""tenemos presentamos presentar también tambien estás estas estamos cuenta cuentas permite permitir hacer
hace hacen dar vida ofrece ofrecen siempre quieres querido puede pueden puedes aquí aqui ahora entonces bueno así asi
cada todo todos toda todas algo nada solo sólo tener tienes tiene hay ser estar vamos vas voy""".split())

# para qué es el video: guía al asistente y a los ajustes con los que arranca el proyecto
PURPOSES = {
    "redes": {"label": "Redes sociales", "desc": "Reels, TikTok, historias", "vibe": "dinamico", "cta": "Sígueme para más", "subs": True,
              "guide": "engancha en el primer segundo, ritmo rápido, palabras cortas y directas"},
    "marketing": {"label": "Marketing", "desc": "Anuncio o promoción", "vibe": "viral", "cta": "Escríbenos hoy", "subs": True,
                  "guide": "resalta el beneficio, la oferta y la llamada a la acción; el cierre debe invitar a contactar o comprar"},
    "inmobiliaria": {"label": "Inmobiliaria", "desc": "Casa, local o terreno", "vibe": "elegante", "cta": "Agenda tu visita", "subs": True,
                     "guide": "deja ver el lugar; resalta ubicación, espacios, medidas y usos posibles; evita tapar el inmueble"},
    "producto": {"label": "Producto", "desc": "Demostración o catálogo", "vibe": "dinamico", "cta": "Pídelo aquí", "subs": True,
                 "guide": "muestra el producto cuando se nombra y resalta para qué sirve y qué lo hace distinto"},
    "boda": {"label": "Boda", "desc": "Resumen, votos, película", "vibe": "calido", "cta": "", "subs": False,
             "guide": "tono emotivo y sobrio, pocas palabras en pantalla, nombres, fecha y frases de los votos; nada de estilo publicitario"},
    "evento": {"label": "Evento", "desc": "Concierto, fiesta, conferencia", "vibe": "energetico", "cta": "", "subs": False,
               "guide": "energía y ambiente; resalta nombre, lugar, fecha e invitados"},
    "cine": {"label": "Cine", "desc": "Cortometraje, tráiler", "vibe": "cinematico", "cta": "", "subs": False,
             "guide": "pausado y sobrio, casi sin texto; solo frases con peso dramático; prefiere dejar ver la imagen"},
    "documental": {"label": "Documental", "desc": "Historia real, reportaje", "vibe": "cinematico", "cta": "", "subs": True,
                   "guide": "claridad y contexto: nombres, lugares, fechas y datos; tono serio"},
    "entrevista": {"label": "Entrevista o pódcast", "desc": "Una o más personas hablando", "vibe": "corporativo", "cta": "", "subs": True,
                   "guide": "respeta a quien habla y resalta la idea fuerte de cada respuesta, sin tapar la cara"},
    "educativo": {"label": "Educativo", "desc": "Tutorial, clase, explicación", "vibe": "natural", "cta": "", "subs": True,
                  "guide": "ordena la explicación en pasos, resalta conceptos y cifras, ritmo cómodo para leer"},
    "corporativo": {"label": "Corporativo", "desc": "Empresa, institución", "vibe": "corporativo", "cta": "", "subs": True,
                    "guide": "tono profesional y limpio; resalta servicios, cifras y confianza"},
    "viaje": {"label": "Viaje o vlog", "desc": "Diario, aventura", "vibe": "calido", "cta": "", "subs": True,
              "guide": "cercano y visual; resalta lugares y momentos, deja ver el paisaje"},
}

SYSTEM = """Eres el editor de video de Zenda. Conviertes la voz de un video en escenas animadas de tipografía en movimiento,
como los editores profesionales. El video YA está separado en frases numeradas: cada frase es una escena y no puedes juntarlas,
partirlas ni cambiar su texto. Tú decides, para cada una, qué palabras se ven grandes y qué se ve detrás.

Respondes SOLO un JSON válido, sin texto extra:
{
 "respuesta": "1 o 2 frases en español, en tono cercano, contando lo que hiciste",
 "estilo": "papel" | "negro" | "rojo" | "video",
 "escenas": [
   {"frase": n,
    "clave": "1 a 3 palabras SEGUIDAS copiadas de esa frase: las que llevan la idea",
    "layout": "palabra" | "imagen" | "circulo" | "lluvia",
    "imagen": {"fuente": "video" | "foto" | "ia" | "ninguna", "busqueda": "en inglés, 2-5 palabras para buscar/generar"},
    "nota": "en español, 4-9 palabras: qué pasa en pantalla"}
 ]
}
Reglas:
- Devuelve todas las frases, en orden, una escena por frase.
- "clave": lo que alguien recordaría de la frase: el sustantivo, el dato, el lugar, el beneficio o la acción final.
  Nunca verbos de relleno («tenemos», «presentamos», «estás», «cuenta con», «permite») ni palabras sueltas sin sentido («también»).
  Que se entienda sola. Ej.: «Te presentamos este versátil local comercial» → «local comercial»; «No dejes pasar esta oportunidad» → «esta oportunidad».
- Estilo: "video" deja ver el video debajo (por defecto si hay que ver un lugar, producto o persona). "papel" = fondo papel, negro
  y un rojo; "negro" y "rojo" son fondos lisos. Si el usuario pide un estilo o describe colores, respétalo.
- Layouts: "palabra" para ideas abstractas; "imagen" para algo concreto; "circulo" para la persona que habla o un lugar;
  "lluvia" para cantidades o algo que se repite. No repitas el mismo layout más de 2 veces seguidas.
- Imagen: "video" usa un cuadro del propio video de ese momento (prefiérelo); "foto" busca una foto libre; "ia" genera una imagen;
  "ninguna" solo texto. Máximo 3 entre "foto" e "ia" en total.
- Ten en cuenta para qué es el video.
- Si el usuario solo pregunta o conversa y no pide armar ni cambiar escenas, contesta en "respuesta" y deja "escenas": [].
- Si ya hay escenas y pide un cambio, devuelve la lista completa con ese cambio y lo demás igual.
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


END = re.compile(r"[.?!…;:][\"»”')\]]*$")
COMMA = re.compile(r",[\"»”')\]]*$")
# antes de estas palabras se puede cortar una frase larga sin que suene partida
GOOD = set("y e o u ni que para pero porque pues si cuando donde mientras según segun como aunque sino hasta desde and or but because so when where which that".split())
FAIR = set("de del en con a al por sin sobre entre in on with for of to".split())
# una frase nunca termina en una de estas
OPEN = GOOD | FAIR | set("""el la los las lo un una unos unas mi mis tu tus su sus nuestro nuestra nuestros nuestras este esta estos estas ese
esa esos esas aquel cada muy más mas tan no se me te nos le les ha han he the a an my your his her our this these is are was""".split())
MAXW, MAXS = 9, 3.8


def _bare(t: str) -> str:
    return re.sub(r"[^\wáéíóúñü]", "", t.lower())


def phrases(words: list[dict]) -> list[tuple[int, int]]:
    """Separa la voz en frases con sentido: puntuación primero, después comas y pausas, y las largas por donde respiran."""
    n = len(words)
    dur = lambda a, b: words[b]["t1"] - words[a]["t0"]  # noqa: E731
    gap = lambda i: words[i + 1]["t0"] - words[i]["t1"] if i + 1 < n else 9  # noqa: E731
    sents, a = [], 0
    for i, w in enumerate(words):
        t = w["text"].strip()
        if i == n - 1 or END.search(t) or gap(i) > 1.1 and _bare(t) not in OPEN:
            sents.append((a, i))
            a = i + 1
    out = []
    for a, b in sents:
        parts, st = [], a
        for i in range(a, b + 1):
            if i == b or COMMA.search(words[i]["text"].strip()):
                parts.append((st, i))
                st = i + 1
        # pedazos muy cortos entre comas: se unen al vecino de la misma oración
        k = 0
        while k < len(parts):
            x, y = parts[k]
            if len(parts) > 1 and dur(x, y) < 0.75:
                near = [q for q in (k - 1, k + 1) if 0 <= q < len(parts)]
                q = min(near, key=lambda q: dur(*parts[q]))
                lo, hi = min(k, q), max(k, q)
                if parts[hi][1] - parts[lo][0] < MAXW:
                    parts[lo:hi + 1] = [(parts[lo][0], parts[hi][1])]
                    k = max(0, lo - 1)
                    continue
            k += 1

        def split(x, y):
            m = y - x + 1
            if m < 5 or m <= MAXW and dur(x, y) <= MAXS:
                return [(x, y)]
            best, cost = None, 1e9
            for i in range(x + 1, y - 1):   # corte después de i; al menos 2 palabras a cada lado
                nx, pv = _bare(words[i + 1]["text"]), _bare(words[i]["text"])
                c = 0 if nx in GOOD else 2.2 if nx in FAIR else 4.5
                c += 9 if pv in OPEN else 0
                c += 3 if COMMA.search(words[i]["text"].strip()) and nx not in GOOD else 0   # no soltar un ítem de una lista
                c -= min(2.5, gap(i) * 6)
                c += abs((i - x + 1) - m / 2) / m * 9
                if c < cost:
                    best, cost = i, c
            return split(x, best) + split(best + 1, y) if best is not None else [(x, y)]
        for x, y in parts:
            out += split(x, y)
    return out


def _show(ws: list[dict]) -> str:
    return " ".join(w["text"].strip() for w in ws)


def _prompt_lines(words: list[dict], ph: list[tuple[int, int]]) -> str:
    return "\n".join(f"{i + 1}. [{words[a]['t0']:.1f}s] {_show(words[a:b + 1])}" for i, (a, b) in enumerate(ph))


def _key_words(ws: list[dict]) -> str:
    """Sin IA: el tramo seguido de palabras con contenido que mejor resume la frase."""
    ks = [_bare(w["text"]) for w in ws]
    ok = [bool(k) and k not in STOP and k not in OPEN and k not in WEAK for k in ks]
    best, score = None, -1.0
    for i in range(len(ks)):
        for j in range(i + 1, min(len(ks), i + 2) + 1):
            if not all(ok[i:j]) or any(COMMA.search(w["text"].strip()) for w in ws[i:j - 1]):
                continue
            sc = sum(min(len(k), 11) for k in ks[i:j]) / (1.25 if j - i > 1 else 1) + i * 0.35
            if sc > score:
                best, score = (i, j), sc
    if best is None:
        i = max(range(len(ks)), key=lambda n: (ks[n] not in STOP, len(ks[n]))) if ks else 0
        best = (i, i + 1)
    return _show(ws[best[0]:best[1]])


def offline_plan(words: list[dict], ph: list[tuple[int, int]], style="video") -> dict:
    lays = ["palabra", "circulo", "palabra", "imagen"]
    return {"respuesta": "Armé una escena por frase con las palabras más fuertes.", "estilo": style,
            "escenas": [_auto(words, i, a, b, lays[i % 4]) for i, (a, b) in enumerate(ph)]}


def _auto(words, i, a, b, lay="palabra") -> dict:
    return {"desde": a, "hasta": b, "texto": _key_words(words[a:b + 1]), "layout": lay,
            "imagen": {"fuente": "video" if lay != "palabra" else "ninguna", "busqueda": ""}, "nota": ""}


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFD", t.lower())
    return re.sub(r"[^a-z0-9ñ$%+]", "", "".join(c for c in t if unicodedata.category(c) != "Mn"))


def _spoken(x: dict, words: list[dict]) -> tuple[str, str, str]:
    """(lo de antes, palabra grande, lo de después): la frase completa, tal como se dice."""
    ws = words[x["desde"]:x["hasta"] + 1]
    keys = [_norm(w["text"]) for w in ws]

    def find(t):
        want = [k for k in (_norm(w) for w in str(t or "").split()) if k]
        for m in range(min(3, len(want)), 0, -1):       # la clave pedida, o el pedazo más largo que sí se dice
            for o in range(len(want) - m + 1):
                for i in range(len(keys) - m + 1):
                    if keys[i:i + m] == want[o:o + m] and any(_bare(w["text"]) not in OPEN | STOP | WEAK for w in ws[i:i + m]):
                        return i, i + m
        return None
    i, j = find(x.get("texto")) or find(_key_words(ws)) or (0, 1)
    while j - i > 1 and _bare(ws[j - 1]["text"]) in OPEN:
        j -= 1
    clean = lambda t: t.strip().strip(".,;:…\"«»").strip()  # noqa: E731
    return clean(_show(ws[:i])), clean(_show(ws[i:j])), clean(_show(ws[j:]))


def _tidy(raw: list[dict], words: list[dict], ph: list[tuple[int, int]]) -> list[dict]:
    """Una escena por frase, siempre: la IA decide el contenido, no dónde se corta."""
    by = {}
    for x in raw:
        try:
            by.setdefault(int(x.get("frase")) - 1, x)
        except (TypeError, ValueError):
            pass
    out = []
    for i, (a, b) in enumerate(ph):
        x = by.get(i)
        out.append({**x, "desde": a, "hasta": b, "texto": x.get("clave") or ""} if x else _auto(words, i, a, b))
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
    ph = phrases(words)
    st0 = p["settings"]
    pur = PURPOSES.get(st0.get("purpose") or "")
    now += f"Formato: {E.FORMATS.get(st0.get('format'), {}).get('label', '')}.\n" + (f"Para qué es: {pur['label']} — {pur['guide']}.\n" if pur else "")
    focus = " ".join(str(st0.get("focus") or "").split())[:400]
    if focus:   # lo escribió la persona: manda sobre la guía general
        now += f"Enfoque que escribió la persona (úsalo para el tono, qué resaltar y el público; pesa más que la guía anterior): «{focus}».\n"
    msgs.append({"role": "user", "content": now + f"Duración del video: {pl['total']:.1f} s.\nFrases:\n{_prompt_lines(words, ph)}\n\n"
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
        plan = offline_plan(words, ph, style)
        engine_used = "automático"
        plan["respuesta"] = f"No pude usar la IA: {str(ex)[:200]}. Armé una versión automática, una escena por frase."
    est = plan.get("estilo") if plan.get("estilo") in S.STYLES else "video"
    raw_sc = [x for x in plan.get("escenas", []) if isinstance(x, dict)]
    clean = raw_sc if raw_sc and "desde" in raw_sc[0] and "frase" not in raw_sc[0] else _tidy(raw_sc, words, ph)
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

    box = {"off": 0}

    def apply(q):
        q["settings"]["subtitles"] = False   # las escenas ya llevan las palabras; con subtítulos se repetirían
        q["anims"] = [a for a in (q.get("anims") or []) if a.get("auto") != "asistente"] + new
        box["off"] = 0
        for a in q["anims"]:   # títulos que quedarían encima de una escena: se apagan (no se borran)
            t, d = float(a.get("start") or 0), float(a.get("dur") or 0)
            if a.get("auto") != "asistente" and a.get("on", True) and any(t < n["start"] + n["dur"] and t + d > n["start"] for n in new):
                a["on"] = False
                box["off"] += 1
        E.add_log(q, "claude" if engine_used == "claude" else "auto",
                  f"Asistente: {len(new)} escenas animadas ({S.STYLE_LABEL[est].lower()}).")
    E.update(pid, apply)
    _say(pid, f"Coloqué {len(new)} escenas, una por frase, y apagué los subtítulos para que el texto no se repita. "
              + ("También oculté los títulos que quedaban encima; siguen en la sección Títulos por si los quieres. " if box["off"] else "")
              + "Toca una escena para cambiarla.")
    return {"escenas": len(new), "motor": engine_used}
