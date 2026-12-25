"""Conexiones seguras: Zenda trae su propia lista de certificados.

Windows solo guarda los certificados raíz que ya usó, así que en una computadora nueva puede faltar
el de GitHub (CERTIFICATE_VERIFY_FAILED). Se usan los del sistema y, además, los incluidos
(app/certificados.pem, la lista de Mozilla que publica certifi, licencia MPL-2.0).
La verificación nunca se desactiva."""
from __future__ import annotations
import ssl
import urllib.request
from pathlib import Path

PEM = Path(__file__).resolve().parent / "certificados.pem"


def context() -> ssl.SSLContext:
    try:
        ctx = ssl.create_default_context()
    except ssl.SSLError:   # un certificado dañado en el almacén de Windows no debe dejar sin internet al programa
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    if PEM.exists():
        ctx.load_verify_locations(cafile=str(PEM))
    return ctx


def handler() -> urllib.request.HTTPSHandler:
    return urllib.request.HTTPSHandler(context=context())


urllib.request.install_opener(urllib.request.build_opener(handler()))   # vale para todo urlopen del programa


def explain(ex) -> str:
    """El error de conexión, en palabras simples."""
    t = str(ex)
    if "CERTIFICATE_VERIFY_FAILED" in t:
        return ("No se pudo comprobar que la conexión sea segura. Revisa que la fecha y la hora de la computadora "
                "estén bien, y si tienes un antivirus que revisa internet, prueba a pausarlo un momento.")
    if isinstance(ex, (urllib.request.URLError, TimeoutError, ConnectionError)) and not hasattr(ex, "code"):
        return "No hay conexión a internet o GitHub no responde. Inténtalo de nuevo en un momento."
    return t
