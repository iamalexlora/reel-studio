"""Simula una computadora sin certificados raíz: antes fallaba la búsqueda de actualizaciones."""
import ssl, sys, urllib.request
sys.path.insert(0, sys.argv[1])
ssl.SSLContext.load_default_certs = lambda *a, **k: None
URL = "https://api.github.com/repos/iamalexlora/reel-studio/releases/tags/windows"
req = lambda: urllib.request.Request(URL, headers={"User-Agent": "Zenda"})
def falla(f):
    try: f()
    except Exception as ex:
        print("  ->", ex); return "CERTIFICATE_VERIFY_FAILED" in str(ex)
    return False
assert falla(lambda: urllib.request.urlopen(req(), timeout=20)), "sin certificados debería fallar igual que en la captura"
import updater as U
try: j = U._get(URL, {}, timeout=20); assert j["tag_name"] == "windows"
except U.urllib.error.HTTPError as ex: print("GitHub respondió", ex.code, "(la conexión segura funcionó)")
try: urllib.request.urlopen(req(), timeout=20).read()
except U.urllib.error.HTTPError as ex: print("GitHub respondió", ex.code)
assert falla(lambda: urllib.request.urlopen("https://self-signed.badssl.com/", timeout=20)) , "la verificación debe seguir activa"
print("CERTIFICADOS OK")
