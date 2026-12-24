"""Prueba rápida del motor en Windows (la corre GitHub Actions antes de publicar el instalador)."""
import json, os, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

app = Path(sys.argv[1]).resolve()            # ...\ReelStudio\app
os.environ["REEL_HOME"] = tempfile.mkdtemp()
os.environ.setdefault("REEL_WHISPER_MODEL", "tiny")
sys.path.insert(0, str(app))
import engine as E  # noqa

print("ffmpeg:", E.FFMPEG, "· versión mayor:", E.ffmpeg_major(), "· libx264:", E.has_encoder("libx264"))
if os.name == "nt":
    assert "runtime" in E.FFMPEG, "debería usar el ffmpeg incluido"

src = Path(os.environ["REEL_HOME"]) / "prueba.mp4"
subprocess.run([E.FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=6",
                "-f", "lavfi", "-i", "sine=f=440:d=6", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-shortest", str(src)], check=True)

p = E.create_project("Prueba Windows")
pid = p["id"]
c, dest = E.new_clip(pid, "prueba.mp4")
dest.write_bytes(src.read_bytes())
info = E.probe(dest)


def add(q):
    cc = E.clip_by_id(q, c["id"])
    cc.update(info)
    cc["status"] = "listo"
    cc["speech"] = True
    q["timeline"].append({"clip": c["id"], "in": 0.0, "out": round(info["duration"], 3)})


E.update(pid, add)
E.make_clip_media(E.load(pid), E.clip_by_id(E.load(pid), c["id"]))

if os.environ.get("REEL_SMOKE_SKIP_WHISPER") != "1":
    t = time.time()
    words, eng = E.transcribe_file(dest, info["duration"])
    print(f"transcripción OK ({eng}) en {time.time() - t:.1f}s · {len(words)} palabras")

fake = []
for i, w in enumerate("hola esto es una prueba de reel studio en windows".split()):
    fake.append({"id": i, "text": w, "orig": w, "start": 0.4 + i * 0.5, "end": 0.8 + i * 0.5, "prob": 1,
                 "cut": i == 3, "reason": "", "by": "", "suggest": "", "clip": c["id"]})
E.update(pid, lambda q: q.update(words=fake))

for fmt, fps in (("vertical", 30), ("horizontal", 60)):
    E.update(pid, lambda q: q["settings"].update(format=fmt))
    r = E.export(E.load(pid), {"fps": fps, "srt": fmt == "horizontal", "loudnorm": False})
    out = Path(r["path"]) if r.get("path") else E.find_export(E.load(pid), r["file"])
    pr = E.probe(out)
    print("export OK:", out.name, f"{pr['width']}x{pr['height']}", f"{pr['duration']:.2f}s")
    assert pr["duration"] > 2

env = dict(os.environ, PYTHONUTF8="1")
srv = subprocess.Popen([sys.executable, "server.py", "--sin-navegador"], cwd=str(app), env=env)
try:
    h = None
    for _ in range(80):
        try:
            h = json.loads(urllib.request.urlopen("http://127.0.0.1:8765/api/health", timeout=1).read())
            break
        except Exception:
            time.sleep(0.25)
    print("servidor OK:", h)
    assert h is not None
    html = urllib.request.urlopen("http://127.0.0.1:8765/", timeout=3).read()
    assert b"Reel Studio" in html
    urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8765/api/shutdown", data=b"", method="POST"), timeout=3)
    srv.wait(timeout=10)
    print("apagado OK")
finally:
    if srv.poll() is None:
        srv.kill()
print("TODO OK")
