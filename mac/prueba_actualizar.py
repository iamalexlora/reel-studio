"""Instala la app del DMG, finge que es vieja y comprueba que el reemplazo completo funciona (en GitHub Actions)."""
import hashlib, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

dmg = Path(sys.argv[1]).resolve()
tmp = Path(tempfile.mkdtemp())
root = tmp / "ReelStudio"
shutil.copytree("app", root / "app")
sys.path.insert(0, str(root / "app"))
import updater as U

app = Path("/Applications/Reel Studio.app")
mnt = tmp / "m"; mnt.mkdir()
subprocess.run(["hdiutil", "attach", "-nobrowse", "-mountpoint", str(mnt), str(dmg)], check=True, capture_output=True)
subprocess.run(["ditto", str(mnt / "Reel Studio.app"), str(app)], check=True)
subprocess.run(["hdiutil", "detach", str(mnt)], capture_output=True)
print("marcas:", subprocess.run(["xattr", "-l", str(app)], capture_output=True, text=True).stdout)
print("firma tal como viene:", subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], capture_output=True, text=True).stderr)
ver = app / "Contents/Resources/reel-studio/VERSION"
new = ver.read_text().strip()
ver.write_text("vieja")
assert U.shell_current() == "vieja"
sh = {"url": dmg.as_uri(), "name": dmg.name, "size": dmg.stat().st_size, "digest": "sha256:" + hashlib.sha256(dmg.read_bytes()).hexdigest()}
U._open = lambda url, c, t, accept="": open(dmg, "rb")
U.shell_apply({}, sh, reopen=False)
for _ in range(40):
    time.sleep(0.5)
    if ver.exists() and ver.read_text().strip() == new and not app.with_name(app.name + ".anterior").exists():
        break
print((root / "logs/actualizaciones.log").read_text())
assert U.shell_current() == new, "no se reemplazó"
subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)
name = subprocess.run(["swift", "-e", 'import Foundation; print(FileManager.default.displayName(atPath: "/Applications/Reel Studio.app"))'], capture_output=True, text=True)
print("nombre que muestra el Finder:", name.stdout.strip(), name.stderr[-300:])
assert not name.stdout.strip() or name.stdout.strip() == "Zenda", "el Finder no muestra el nombre nuevo"
print("ACTUALIZACIÓN COMPLETA OK")
