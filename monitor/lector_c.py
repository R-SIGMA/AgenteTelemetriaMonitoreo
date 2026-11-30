"""
lector_c.py - Conexión entre C y Python (punto 5 del examen final).

EXPLICAR - lector_c.py
QUÉ:     carga la librería en C (c/telemetria.dll) y la usa para leer el hardware.
CÓMO:    (1) ctypes abre la librería, (2) LecturaC copia la estructura de C campo
         por campo, (3) se declaran los tipos de tel_leer y (4) se llama a la
         función pasándole la estructura por referencia, para que C la llene.
POR QUÉ: C lee el hardware directo con la API del sistema operativo; Python recibe
         los números ya listos. Si la librería no está compilada, devuelve None
         y la web sigue funcionando con psutil.
"""
import ctypes
import platform
from pathlib import Path

# Carpeta "c/" en la raíz del proyecto (al lado de manage.py)
CARPETA_C = Path(__file__).resolve().parent.parent / "c"
NOMBRE_LIBRERIA = "telemetria.dll" if platform.system() == "Windows" else "libtelemetria.so"


class LecturaC(ctypes.Structure):
    # (2) Mismos campos, mismo orden y mismos tipos que "LecturaC" en telemetria.c.
    #     double en C = c_double en Python; int en C = c_int.
    _fields_ = [
        ("cpu", ctypes.c_double),
        ("ram", ctypes.c_double),
        ("disco", ctypes.c_double),
        ("bateria", ctypes.c_double),
        ("tiene_bateria", ctypes.c_int),
        ("cargando", ctypes.c_int),
    ]


def _cargar_libreria():
    """(1) Abre la librería de C. Devuelve None si no está o no se puede cargar."""
    ruta = CARPETA_C / NOMBRE_LIBRERIA
    if not ruta.exists():
        return None
    try:
        lib = ctypes.CDLL(str(ruta))
    except OSError:
        return None  # por ejemplo, una DLL de 32 bits con Python de 64 bits
    # (3) Le decimos a Python qué recibe y qué devuelve cada función de C
    lib.tel_version.restype = ctypes.c_int
    lib.tel_leer.argtypes = [ctypes.c_uint, ctypes.POINTER(LecturaC)]
    lib.tel_leer.restype = ctypes.c_int
    return lib


_LIB = _cargar_libreria()  # se carga una sola vez, al importar el módulo


def disponible():
    """True si la librería de C se cargó y responde."""
    return _LIB is not None and _LIB.tel_version() == 1


def leer_con_c(ms_cpu=200):
    """(4) Lee el hardware con C. Devuelve un diccionario o None si no se pudo."""
    if _LIB is None:
        return None
    lectura = LecturaC()  # estructura vacía que C va a llenar
    if _LIB.tel_leer(ms_cpu, ctypes.byref(lectura)) != 1:  # byref = se pasa su dirección
        return None
    return {
        "cpu": round(lectura.cpu, 1),
        "ram": round(lectura.ram, 1),
        "disco": round(lectura.disco, 1),
        # sin batería: None, igual que psutil.sensors_battery()
        "bateria": round(lectura.bateria, 1) if lectura.tiene_bateria else None,
        "cargando": bool(lectura.cargando) if lectura.tiene_bateria else None,
    }
