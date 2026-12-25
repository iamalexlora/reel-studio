"""Inteligencia artificial de Zenda.

Por defecto usa servicios gratuitos que no piden cuenta ni instalar nada:
  - texto: Pollinations (carril anónimo) y, de respaldo, AI Horde (voluntarios)
  - imágenes generadas: Pollinations, que sin cuenta deja hacer una cada 45 segundos por red
  - fotos libres: Wikimedia Commons y Openverse, solo de dominio público o CC0 (no piden dar crédito)
Son servicios de terceros sin garantía: si no responden, el asistente usa cuadros del propio video.
Opcional: tu plan de Claude (Pro o Max), a través de Claude Code, el programa oficial de Anthropic instalado y
abierto por ti con tu cuenta. Aquí nunca se piden ni se leen tus datos de acceso: solo se le hace la pregunta.
Opcional: Claude, con una clave de API propia (platform.claude.com). La clave se guarda solo
en esta computadora, en ~/ReelStudio/config/ia.json, y nunca se sube a GitHub.
"""
from __future__ import annotations

import json
import os
import random
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import engine as E
import red  # noqa: F401  (certificados incluidos)

CONF = E.HOME / "config" / "ia.json"
UA = "ReelStudio/2 (+https://github.com/iamalexlora/reel-studio)"
CLAUDE_MODELS = {"claude-opus-5-6": "Claude Opus 5.6 (el más capaz)",
                 "claude-sonnet-5-6": "Claude Sonnet 5.6 (equilibrado)",
                 "claude-haiku-5-5": "Claude Haiku 5.5 (el más rápido)"}
OLD_MODELS = {"claude-sonnet-5-5": "claude-sonnet-5-6"}
DEFAULTS = {"engine": "gratis", "claude_key": "", "claude_model": "claude-haiku-5-5", "images": "auto"}


# ---------------------------------------------------------------- ajustes
def load_conf() -> dict:
    try:
        d = json.loads(CONF.read_text(encoding="utf-8"))
    except Exception:
        d = {}
    c = {**DEFAULTS, **{k: v for k, v in d.items() if k in DEFAULTS}}
    c["claude_model"] = OLD_MODELS.get(c["claude_model"], c["claude_model"])
    if c["claude_model"] not in CLAUDE_MODELS:
        c["claude_model"] = DEFAULTS["claude_model"]
    return c


def public_conf() -> dict:
    """Lo que ve la interfaz: la clave nunca sale completa."""
    c = load_conf()
    k = c.pop("claude_key", "")
    c["has_key"] = bool(k)
    c["key_hint"] = ("…" + k[-4:]) if k else ""
    c["models"] = CLAUDE_MODELS
    c["plan_ready"] = bool(claude_code())
    c["chosen"] = CONF.exists()
    c["active"] = "claude" if c["engine"] == "claude" and k else "plan" if c["engine"] == "plan" and c["plan_ready"] else "gratis"
    return c


def save_conf(upd: dict) -> dict:
    c = load_conf()
    if "engine" in upd and upd["engine"] in ("gratis", "claude", "plan"):
        c["engine"] = upd["engine"]
    if "claude_model" in upd and upd["claude_model"] in CLAUDE_MODELS:
        c["claude_model"] = upd["claude_model"]
    if "images" in upd and upd["images"] in ("auto", "video", "fotos", "ia"):
        c["images"] = upd["images"]
    if "claude_key" in upd:
        c["claude_key"] = str(upd["claude_key"] or "").strip()
        if not c["claude_key"] and c["engine"] == "claude":
            c["engine"] = "gratis"
    CONF.parent.mkdir(parents=True, exist_ok=True)
    CONF.write_text(json.dumps(c, indent=1), encoding="utf-8")
    try:
        CONF.chmod(0o600)
    except Exception:
        pass
    return public_conf()


# ---------------------------------------------------------------- red
def _req(url: str, data: dict | None = None, headers: dict | None = None, timeout=90) -> bytes:
    h = {"User-Agent": UA, **(headers or {})}
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        h["Content-Type"] = "application/json"
    r = urllib.request.Request(url, data=body, headers=h, method="POST" if body is not None else "GET")
    with urllib.request.urlopen(r, timeout=timeout) as resp:
        return resp.read()


def _http_error(ex) -> str:
    try:
        txt = ex.read().decode("utf-8", "ignore")
        msg = json.loads(txt).get("error", {})
        msg = msg.get("message") if isinstance(msg, dict) else msg
        return f"{ex.code}: {msg or txt[:200]}"
    except Exception:
        return str(ex)


# ---------------------------------------------------------------- texto
def chat(system: str, messages: list[dict], max_tokens=4000) -> tuple[str, str]:
    """→ (respuesta, motor usado). Con Claude si hay clave; si no, la IA gratuita."""
    c = load_conf()
    if c["engine"] == "claude" and c["claude_key"]:
        return _claude(c, system, messages, max_tokens), "claude"
    if c["engine"] == "plan":
        return _claude_plan(c["claude_model"], system, messages), "plan"
    return _free_text(system, messages), "gratis"


def claude_code() -> str:
    """Dónde está Claude Code en esta computadora ('' si no está)."""
    h = Path.home()
    if E.IS_WIN:
        cand = [h / ".local/bin/claude.exe", Path(os.environ.get("LOCALAPPDATA", h)) / "Microsoft/WinGet/Links/claude.exe"]
    else:
        cand = [h / ".local/bin/claude", Path("/opt/homebrew/bin/claude"), Path("/usr/local/bin/claude")]
    for f in cand:
        if f.is_file():
            return str(f)
    f = shutil.which("claude") or ""
    return "" if f.lower().endswith((".cmd", ".bat", ".ps1")) else f


def _claude_plan(model: str, system: str, messages: list[dict], retry=True) -> str:
    exe = claude_code()
    if not exe:
        raise RuntimeError("No encuentro Claude Code en esta computadora. Instálalo o cambia a la IA gratuita.")
    ask = "\n\n".join(("" if m["role"] == "user" else "[Tu respuesta anterior]\n") + str(m["content"]) for m in messages)
    # sin claves en el entorno: así usa la sesión del plan y no se cobra nada por API
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    kw = {"creationflags": 0x08000000} if E.IS_WIN else {}
    try:
        with tempfile.TemporaryDirectory() as td:   # carpeta vacía y sin herramientas: solo responde texto
            sp = Path(td) / "instrucciones.txt"
            sp.write_text(system, encoding="utf-8")
            r = subprocess.run([exe, "-p", "--output-format", "json", "--model", model if model in CLAUDE_MODELS else DEFAULTS["claude_model"],
                                "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence",
                                "--system-prompt-file", str(sp)],
                               input=ask, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=td, env=env, timeout=420, **kw)
    except subprocess.TimeoutExpired:
        raise RuntimeError("Claude tardó demasiado en responder. Prueba otra vez.")
    try:
        d = json.loads(r.stdout)
    except ValueError:
        d = {"is_error": True, "result": (r.stderr or r.stdout).strip()[:200]}
    if r.returncode or d.get("is_error"):
        m = str(d.get("result") or r.stderr or "").strip()
        low = m.lower()
        if "login" in low or "logged" in low or "authenticat" in low or "oauth" in low:
            raise RuntimeError("Falta entrar con tu cuenta de Claude. Toca «Entrar con mi cuenta».")
        if "model" in low or "update" in low:   # componente desactualizado: se pone al día y se intenta una vez más
            if retry:
                try:
                    subprocess.run([exe, "update"], capture_output=True, timeout=300, stdin=subprocess.DEVNULL, env=env, **kw)
                except Exception:
                    pass
                return _claude_plan(model, system, messages, retry=False)
            raise RuntimeError(f"Tu cuenta no pudo usar {CLAUDE_MODELS.get(model, model).split(' (')[0]}: {m[:160]}. Prueba con otro modelo.")
        if "limit" in low:
            raise RuntimeError("Llegaste al límite de uso de tu plan de Claude. Espera a que se renueve o usa la IA gratuita.")
        raise RuntimeError("Claude no respondió (" + (m[:200] or "sin detalle") + ")")
    return str(d.get("result") or "")


def _env() -> dict:
    return {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}


NOWIN = {"creationflags": 0x08000000} if E.IS_WIN else {}
SESSION = {"proc": None, "url": "", "step": "", "error": ""}


def plan_session() -> dict:
    """¿Está abierta la sesión de Claude en esta computadora? Lo responde el programa oficial; aquí no se ve ningún dato de acceso."""
    exe = claude_code()
    out = {"installed": bool(exe), "logged": False, "url": SESSION["url"], "step": SESSION["step"], "error": SESSION["error"],
           "busy": bool(SESSION["proc"] and SESSION["proc"].poll() is None) or SESSION["step"] == "instalando"}
    if exe:
        try:
            r = subprocess.run([exe, "auth", "status"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=20, env=_env(), **NOWIN)
            out["logged"] = bool(json.loads(r.stdout).get("loggedIn"))
        except Exception:
            pass
    return out


def plan_login() -> dict:
    """Abre en el navegador la página oficial de Claude para entrar. Si falta el componente de Anthropic, lo instala primero."""
    import threading
    old = SESSION["proc"]
    if SESSION["step"] == "instalando":
        return plan_session()
    if old and old.poll() is None:
        old.terminate()
    SESSION.update(proc=None, url="", error="", step="abriendo" if claude_code() else "instalando")

    def work():
        try:
            if not claude_code():
                cmd = (["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", "irm https://claude.ai/install.ps1 | iex"]
                       if E.IS_WIN else ["/bin/bash", "-c", "set -o pipefail; curl -fsSL https://claude.ai/install.sh | bash"])
                r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=900, stdin=subprocess.DEVNULL, env=_env(), **NOWIN)
                if not claude_code():
                    raise RuntimeError("No se pudo instalar el componente de Claude. " + (r.stderr or r.stdout or "").strip()[-160:])
                SESSION["step"] = "abriendo"
            pr = subprocess.Popen([claude_code(), "auth", "login", "--claudeai"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=_env(), **NOWIN)
            SESSION.update(proc=pr, step="esperando")
            threading.Timer(600, lambda: pr.poll() is None and pr.terminate()).start()
            for ln in pr.stdout:
                m = re.search(r"https://\S+", ln)
                if m:
                    SESSION["url"] = m.group(0)
            pr.wait()
            SESSION["step"] = ""
        except Exception as ex:
            SESSION.update(step="", error=str(ex)[:260])
    threading.Thread(target=work, daemon=True).start()
    return plan_session()


def test_plan(model: str) -> dict:
    try:
        _claude_plan(model, "Responde solo: ok", [{"role": "user", "content": "ok"}])
        return {"ok": True}
    except Exception as ex:
        return {"ok": False, "error": str(ex)}


def _claude(c: dict, system: str, messages: list[dict], max_tokens: int) -> str:
    try:
        raw = _req("https://api.anthropic.com/v1/messages",
                   {"model": c["claude_model"], "max_tokens": max_tokens, "system": system, "messages": messages},
                   {"x-api-key": c["claude_key"], "anthropic-version": "2023-06-01"}, timeout=180)
    except urllib.error.HTTPError as ex:
        m = _http_error(ex)
        if ex.code == 401:
            raise RuntimeError("Claude rechazó la clave. Cópiala de nuevo desde platform.claude.com.")
        if ex.code in (402, 429) or "credit" in m.lower():
            raise RuntimeError("Tu cuenta de Claude no tiene saldo o llegó a su límite. Recarga en platform.claude.com "
                               "o cambia a la IA gratuita.")
        raise RuntimeError("Claude no respondió (" + m + ")")
    d = json.loads(raw)
    return "".join(b.get("text", "") for b in d.get("content", []) if b.get("type") == "text")


def _wait_hint(ex) -> float | None:
    """Los servicios gratis avisan cuánto esperar («Retry after 30s»)."""
    if getattr(ex, "code", 0) not in (402, 429, 503):
        return None
    try:
        txt = ex.read().decode("utf-8", "ignore")
    except Exception:
        txt = ""
    m = re.search(r"[Rr]etry after (\d+)", txt)
    h = ex.headers.get("Retry-After") if ex.headers else None
    if m or (h and h.isdigit()):
        return min(60.0, float(m.group(1) if m else h) + 1)
    return 20.0


def _free_text(system: str, messages: list[dict]) -> str:
    msgs = [{"role": "system", "content": system}] + messages
    last, end = None, time.time() + 110
    while time.time() < end:
        try:
            d = json.loads(_req("https://text.pollinations.ai/openai", {"model": "openai", "messages": msgs}, timeout=70))
            txt = d["choices"][0]["message"]["content"]
            if txt and txt.strip():
                return txt
        except urllib.error.HTTPError as ex:
            last = ex
            w = _wait_hint(ex)
            if w is None or time.time() + w > end:
                break
            time.sleep(w)
        except Exception as ex:
            last = ex
            time.sleep(3)
    try:   # respaldo: AI Horde
        h = {"Authorization": "Bearer 0000000000"}
        models = [m["id"] for m in json.loads(_req("https://oai.aihorde.net/v1/models", headers=h, timeout=20))["data"]]
        d = json.loads(_req("https://oai.aihorde.net/v1/chat/completions",
                            {"model": models[0], "messages": msgs, "max_tokens": 1500}, h, timeout=150))
        return d["choices"][0]["message"]["content"]
    except Exception as ex:
        last = last or ex
    raise RuntimeError("la IA gratuita está saturada ahora mismo")


def test_claude(key: str, model: str) -> dict:
    try:
        _claude({"claude_key": key.strip(), "claude_model": model if model in CLAUDE_MODELS else DEFAULTS["claude_model"]},
                "Responde solo: ok", [{"role": "user", "content": "ok"}], 5)
        return {"ok": True}
    except Exception as ex:
        return {"ok": False, "error": str(ex)}


def parse_json(text: str) -> dict:
    """Saca el JSON de una respuesta aunque venga con texto alrededor, saltos de línea o cortado al final."""
    t = (text or "").strip()
    i = t.find("{")
    if i < 0:
        raise ValueError("la IA no devolvió un plan legible")
    t = t[i:]
    fixed = re.sub(r",\s*([\]}])", r"\1", t)
    for cand in (t, fixed):
        try:
            return json.JSONDecoder(strict=False).raw_decode(cand)[0]
        except ValueError:
            pass
    ends = [m.end() for m in re.finditer(r"\}\s*(?=,|\])", fixed)]   # cortado: hasta la última escena completa
    for e in reversed(ends):
        try:
            return json.JSONDecoder(strict=False).raw_decode(fixed[:e] + "]}")[0]
        except ValueError:
            continue
    raise ValueError("la IA no devolvió un plan legible")


# ---------------------------------------------------------------- imágenes
def image_ai(prompt: str, w: int, h: int, out: Path, tries: int = 3) -> Path:
    q = urllib.parse.quote(prompt[:400])
    url = f"https://image.pollinations.ai/prompt/{q}?width={w}&height={h}&nologo=true&seed={random.randint(1, 99999)}"
    for i in range(tries):
        try:
            data = _req(url, timeout=120 if tries > 1 else 60)
            if len(data) < 2000:
                raise RuntimeError("la imagen llegó vacía")
            out.write_bytes(data)
            return out
        except urllib.error.HTTPError as ex:
            wait = _wait_hint(ex)
            if wait is None or i == tries - 1:
                raise
            time.sleep(wait)
    raise RuntimeError("no se pudo generar la imagen")


def _commons(query: str) -> list[str]:
    """Fotos de Wikimedia Commons que no piden atribución (dominio público o CC0)."""
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": 30,
        "gsrsearch": f"{query[:80]} filetype:bitmap haslicense:unrestricted", "prop": "imageinfo", "iiprop": "url|extmetadata|size",
        "iiurlwidth": 1280})
    pages = list((json.loads(_req(url, timeout=30)).get("query") or {}).get("pages", {}).values())
    pages.sort(key=lambda x: x.get("index", 99))
    out = []
    for pg in pages:
        ii = (pg.get("imageinfo") or [{}])[0]
        lic = ((ii.get("extmetadata") or {}).get("LicenseShortName") or {}).get("value", "").lower()
        if ("public domain" in lic or "cc0" in lic) and ii.get("width", 0) >= 800:
            out.append(ii.get("thumburl") or ii["url"])
    return out


def _openverse(query: str) -> list[str]:
    url = "https://api.openverse.org/v1/images/?" + urllib.parse.urlencode(
        {"q": query[:80], "page_size": 6, "license": "cc0,pdm", "mature": "false"})
    return [r["url"] for r in json.loads(_req(url, timeout=30)).get("results", []) if r.get("url")]


def photo_free(query: str, out: Path) -> Path:
    for find in (_commons, _openverse):
        try:
            urls = find(query)
        except Exception:
            continue
        for u in urls[:4]:
            try:
                data = _req(u, timeout=30)
                if len(data) > 5000:
                    out.write_bytes(data)
                    return out
            except Exception:
                continue
    raise RuntimeError(f"no encontré fotos libres de «{query}»")


def video_frame(src: Path, t: float, out: Path) -> Path:
    subprocess.run([E.FFMPEG, "-v", "error", "-y", "-ss", f"{max(0.0, t):.3f}", "-i", str(src), "-frames:v", "1",
                    "-vf", "scale='min(1600,iw)':-2", "-q:v", "3", str(out)], check=True, capture_output=True)
    if not out.exists() or out.stat().st_size < 1000:
        raise RuntimeError("no pude sacar el cuadro del video")
    return out


def normalize_image(path: Path, max_side=1600) -> Path:
    """Convierte lo que llegue (png, webp…) a JPG liviano."""
    out = path.with_suffix(".jpg")
    tmp = path.with_name(path.stem + ".n.jpg")
    subprocess.run([E.FFMPEG, "-v", "error", "-y", "-i", str(path), "-frames:v", "1", "-vf",
                    f"scale='min({max_side},iw)':-2", "-q:v", "3", str(tmp)], check=True, capture_output=True)
    if path != out and path.exists():
        path.unlink()
    tmp.replace(out)
    return out
