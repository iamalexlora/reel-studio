#!/usr/bin/env python3
"""Zenda — actualizador automático desde GitHub.

Lee ~/ReelStudio/config/update.json:
    {"repo": "usuario/reel-studio", "branch": "main", "token": ""}
(token solo hace falta si el repositorio es privado).

  updater.py check   → dice si hay versión nueva (sale con código 10 si la hay)
  updater.py apply   → descarga e instala la versión nueva (no toca tus proyectos)

Cada sistema sigue su propio canal, la rama «mac» o «windows» del repositorio, para poder publicar
en uno sin tocar el otro. Se actualizan dos cosas:
  1. el contenido (editor, motor), en segundos;
  2. el programa instalado (la ventana y sus componentes), cuando hay un instalador más nuevo en
     Releases: se descarga, se comprueba, el programa se cierra, se reemplaza y se vuelve a abrir.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

import red

ROOT = Path(__file__).resolve().parent.parent          # ~/ReelStudio
CONFIG = ROOT / "config" / "update.json"
VERSION = ROOT / "VERSION"
KEEP = {"proyectos", ".venv", "runtime", "logs", "config", "VERSION"}   # nunca se tocan


CHANNEL = "mac" if sys.platform == "darwin" else "windows" if os.name == "nt" else "main"
RELEASE = {"mac": "app", "windows": "windows"}.get(CHANNEL)
PROGRESS = {"pct": 0, "step": ""}


def cfg() -> dict:
    try:
        c = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
        return c if c.get("repo") else {}
    except Exception:
        return {}


class _NoAuthRedirect(urllib.request.HTTPRedirectHandler):
    """GitHub manda las descargas a otro servidor; ahí no debe viajar el token."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        r = super().redirect_request(req, fp, code, msg, headers, newurl)
        if r:
            r.headers.pop("Authorization", None)
        return r


def _open(url: str, c: dict, timeout: float, accept="application/vnd.github+json"):
    h = {"User-Agent": "ReelStudio-updater", "Accept": accept}
    if c.get("token"):
        h["Authorization"] = f"Bearer {c['token']}"
    op = urllib.request.build_opener(_NoAuthRedirect, red.handler())
    try:
        return op.open(urllib.request.Request(url, headers=h), timeout=timeout)
    except urllib.error.HTTPError as ex:
        if ex.code == 401 and "Authorization" in h:   # token vencido: el repositorio público no lo necesita
            h.pop("Authorization")
            return op.open(urllib.request.Request(url, headers=h), timeout=timeout)
        raise


def _get(url: str, c: dict, timeout=8, raw=False):
    with _open(url, c, timeout) as r:
        data = r.read()
    return data if raw else json.loads(data)


def current() -> str:
    try:
        return VERSION.read_text().strip()
    except Exception:
        return ""


_CMP = {}


def _older(a: str, b: str, c: dict) -> bool:
    """¿La versión a es anterior a la b? (no cambia nunca, así que se recuerda)"""
    if not re.fullmatch(r"[0-9a-f]{40}", a or "") or not re.fullmatch(r"[0-9a-f]{40}", b or "") or a == b:
        return False
    if (a, b) not in _CMP:
        try:
            _CMP[(a, b)] = _get(f"https://api.github.com/repos/{c['repo']}/compare/{a}...{b}?per_page=1", c).get("status") == "ahead"
        except Exception:
            return False
    return _CMP[(a, b)]


def latest(c: dict) -> dict:
    """La versión que se ofrece es la del instalador publicado: así el programa y lo de adentro cambian siempre juntos."""
    want = c.get("branch") or "main"
    if RELEASE and want == "main":
        try:
            j = _get(f"https://api.github.com/repos/{c['repo']}/releases/tags/{RELEASE}", c)
            m = re.search(r"Build: ([0-9a-f]{40})", j.get("body") or "")
            if m:
                now = current()
                sha = now if _older(m.group(1), now, c) else m.group(1)   # nunca se ofrece volver a una versión anterior
                j = _get(f"https://api.github.com/repos/{c['repo']}/commits/{sha}", c)
                return {"sha": j["sha"], "message": j["commit"]["message"].split("\n")[0], "date": j["commit"]["committer"]["date"]}
        except Exception:
            pass
    for br in ([CHANNEL] if want == "main" else []) + [want]:
        try:
            j = _get(f"https://api.github.com/repos/{c['repo']}/commits/{br}", c)
            return {"sha": j["sha"], "message": j["commit"]["message"].split("\n")[0], "date": j["commit"]["committer"]["date"]}
        except urllib.error.HTTPError as ex:
            if ex.code not in (404, 422):   # el canal todavía no existe: se usa la rama principal
                raise
    raise RuntimeError("no encontré la versión publicada")


# ---------------------------------------------------------------- el programa instalado
def mac_app() -> Path | None:
    for p in (Path("/Applications/Reel Studio.app"), Path.home() / "Applications" / "Reel Studio.app"):
        if (p / "Contents" / "MacOS").is_dir():
            return p
    return None


def shell_current() -> str:
    try:
        if CHANNEL == "mac":
            return (mac_app() / "Contents/Resources/reel-studio/VERSION").read_text().strip()
        if CHANNEL == "windows":
            f = ROOT / "runtime" / "SHELL"
            return f.read_text().strip() if f.exists() else "anterior"
    except Exception:
        pass
    return ""


def shell_latest(c: dict) -> dict | None:
    """Instalador más nuevo, si es distinto del que está puesto."""
    cur = shell_current() if RELEASE else ""
    if not cur:
        return None
    try:
        j = _get(f"https://api.github.com/repos/{c['repo']}/releases/tags/{RELEASE}", c)
    except Exception:
        return None
    m = re.search(r"Build: ([0-9a-f]{40})", j.get("body") or "")
    a = next((x for x in j.get("assets", []) if x["name"].endswith((".dmg", ".exe")) and x.get("state") == "uploaded"), None)
    if not m or not a or m.group(1) == cur or _older(m.group(1), cur, c):
        return None
    return {"build": m.group(1), "url": a["url"], "name": a["name"], "size": a["size"], "digest": a.get("digest") or ""}


def _download(sh: dict, c: dict, dest: Path):
    h, got = hashlib.sha256(), 0
    with _open(sh["url"], c, 60, "application/octet-stream") as r, open(dest, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
            h.update(chunk)
            got += len(chunk)
            PROGRESS.update(pct=round(20 + 65 * got / max(1, sh["size"])),
                            step=f"Descargando el programa… {got >> 20} de {sh['size'] >> 20} MB")
    if got != sh["size"] or (sh["digest"].startswith("sha256:") and sh["digest"][7:] != h.hexdigest()):
        dest.unlink(missing_ok=True)
        raise RuntimeError("la descarga llegó incompleta")


MAC_SWAP = r"""#!/bin/bash
# Cambia Reel Studio.app por la versión nueva; si algo falla, deja la anterior.
APP="$1"; NEW="$2"; SRV="$3"; OPEN="$4"
sleep 1.5
pkill -x ReelStudio; [ "$SRV" != "0" ] && kill "$SRV" 2>/dev/null
for i in $(seq 1 40); do pgrep -x ReelStudio >/dev/null || break; sleep 0.25; done
OLD="$APP.anterior"; rm -rf "$OLD"
if mv "$APP" "$OLD" && mv "$NEW" "$APP"; then rm -rf "$OLD"; echo "programa actualizado"
else [ -d "$APP" ] || mv "$OLD" "$APP"; echo "no se pudo reemplazar; sigue la versión anterior"; fi
[ "$OPEN" = "1" ] && open "$APP"
"""

WIN_SWAP = r"""param($Setup, $Exe, $Log)
Start-Sleep -Seconds 2
Get-Process ReelStudio -ErrorAction SilentlyContinue | Stop-Process -Force
Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.ExecutablePath -like "*\ReelStudio\runtime\*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 1
$p = Start-Process -FilePath $Setup -ArgumentList "/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART" -Wait -PassThru
"instalador: codigo $($p.ExitCode)" | Out-File -Append -Encoding utf8 $Log
Remove-Item $Setup -ErrorAction SilentlyContinue
if (Test-Path $Exe) { Start-Process $Exe }
"""


def shell_apply(c: dict, sh: dict, reopen=True, server_pid=0) -> bool:
    """Descarga el instalador y deja lanzado el reemplazo. El programa se cierra y vuelve a abrir solo."""
    logs = ROOT / "logs"
    logs.mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="reelstudio-"))
    pkg = tmp / sh["name"]
    _download(sh, c, pkg)
    PROGRESS.update(pct=88, step="Preparando la instalación…")
    if CHANNEL == "mac":
        app, mnt = mac_app(), tmp / "dmg"
        mnt.mkdir()
        subprocess.run(["hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", str(mnt), str(pkg)], check=True, capture_output=True)
        new = app.with_name("Reel Studio.nueva.app")
        try:
            shutil.rmtree(new, ignore_errors=True)
            subprocess.run(["ditto", str(mnt / "Reel Studio.app"), str(new)], check=True, capture_output=True)
        finally:
            subprocess.run(["hdiutil", "detach", str(mnt)], capture_output=True)
        # el DMG le pone a la app una marca de Finder (ocultar ".app") que la firma no admite; solo se quita esa
        subprocess.run(["xattr", "-d", "com.apple.FinderInfo", str(new)], capture_output=True)
        v = subprocess.run(["codesign", "--verify", "--deep", "--strict", str(new)], capture_output=True, text=True)
        if v.returncode:
            shutil.rmtree(new, ignore_errors=True)
            print("codesign:", v.stderr.strip(), flush=True)
            raise RuntimeError("el programa descargado no pasó la comprobación")
        pkg.unlink()
        sc = tmp / "cambiar.sh"
        sc.write_text(MAC_SWAP)
        with open(logs / "actualizaciones.log", "a") as lg:
            subprocess.Popen(["/bin/bash", str(sc), str(app), str(new), str(server_pid), "1" if reopen else "0"],
                             stdout=lg, stderr=lg, start_new_session=True)
    else:
        sc = tmp / "cambiar.ps1"
        sc.write_text(WIN_SWAP, encoding="utf-8-sig")
        exe = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Reel Studio" / "ReelStudio.exe"
        args = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", str(sc),
                str(pkg), str(exe) if reopen else "nada", str(logs / "actualizaciones.log")]
        flags = 0x08000000 | 0x00000200   # sin ventana, en su propio grupo
        try:   # suelto del programa, para que siga vivo cuando se cierre
            subprocess.Popen(args, creationflags=flags | 0x01000000, close_fds=True)
        except OSError:
            subprocess.Popen(args, creationflags=flags, close_fds=True)
    PROGRESS.update(pct=95, step="Zenda se cierra y vuelve a abrir solo…")
    return True


def check() -> dict:
    c = cfg()
    if not c:
        return {"configured": False, "available": False, "current": current()}
    try:
        lt = latest(c)
    except Exception as ex:
        return {"configured": True, "available": False, "current": current(), "error": red.explain(ex)}
    sh = shell_latest(c)
    avail = lt["sha"] != current() or bool(sh)
    news = []
    if avail:  # lo nuevo, escrito en lenguaje simple (app/static/novedades.json de la versión nueva)
        try:
            import base64
            j = _get(f"https://api.github.com/repos/{c['repo']}/contents/app/static/novedades.json?ref={lt['sha']}", c)
            remote = json.loads(base64.b64decode(j["content"]).decode())
            mine = []
            loc = ROOT / "app" / "static" / "novedades.json"
            if loc.exists():
                mine = json.loads(loc.read_text())
            seen = {json.dumps(x, sort_keys=True) for x in mine}
            news = [x for x in remote if json.dumps(x, sort_keys=True) not in seen][:3] or remote[:1]
        except Exception:
            news = []
    return {"configured": True, "available": avail, "current": current(),
            "latest": lt["sha"], "message": lt["message"], "date": lt["date"], "news": news,
            "full": bool(sh), "size": sh["size"] if sh else 0}


def apply(log=print) -> dict:
    c = cfg()
    PROGRESS.update(pct=5, step="Descargando las novedades…")
    if not c:
        raise RuntimeError("Actualizaciones no configuradas (falta config/update.json).")
    lt = latest(c)
    if lt["sha"] == current():
        return {"updated": False, "current": current()}
    log("Descargando versión nueva…")
    blob = _get(f"https://api.github.com/repos/{c['repo']}/tarball/{lt['sha']}", c, timeout=120, raw=True)
    old_req = (ROOT / "requirements-mac.txt").read_text(encoding="utf-8") if (ROOT / "requirements-mac.txt").exists() else ""
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tf:
            safe = [m for m in tf.getmembers() if not (m.name.startswith("/") or ".." in Path(m.name).parts)]
            try:
                tf.extractall(tmp, members=safe, filter="data")
            except TypeError:  # Python sin filtros de seguridad
                tf.extractall(tmp, members=safe)
        top = next(Path(tmp).iterdir())
        if not (top / "app" / "server.py").exists():
            raise RuntimeError("La descarga no parece Zenda; no se instaló nada.")
        # copia todo menos lo del usuario; borra archivos del programa que ya no existen
        for item in ROOT.iterdir():
            if item.name not in KEEP and not (top / item.name).exists():
                shutil.rmtree(item) if item.is_dir() else item.unlink()
        for item in top.iterdir():
            if item.name in KEEP:
                continue
            dest = ROOT / item.name
            if dest.is_dir() and not dest.is_symlink():
                shutil.rmtree(dest)
            elif dest.exists():
                dest.unlink()
            shutil.copytree(item, dest) if item.is_dir() else shutil.copy2(item, dest)
    for f in list(ROOT.glob("*.sh")) + list(ROOT.glob("*.command")) + [ROOT / "app" / "reel.py"]:
        if f.exists():
            f.chmod(0o755)
    new_req = (ROOT / "requirements-mac.txt").read_text(encoding="utf-8") if (ROOT / "requirements-mac.txt").exists() else ""
    pip = ROOT / ".venv" / "bin" / "pip"
    if new_req and new_req != old_req and pip.exists():
        log("Instalando componentes nuevos…")
        subprocess.run([str(pip), "install", "-q", "-r", str(ROOT / "requirements-mac.txt")], check=False)
    VERSION.write_text(lt["sha"] + "\n")
    log(f"Actualizado: {lt['message']}")
    return {"updated": True, "current": lt["sha"], "message": lt["message"]}


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "check":
        r = check()
        print(json.dumps(r, ensure_ascii=False))
        sys.exit(10 if r.get("available") else 0)
    elif cmd == "apply":
        try:
            print(json.dumps(apply(), ensure_ascii=False))
        except Exception as ex:
            print("No se pudo actualizar:", red.explain(ex))
            sys.exit(1)
