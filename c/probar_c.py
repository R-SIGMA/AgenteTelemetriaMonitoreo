r"""
probar_c.py - Prueba la conexión C <-> Python sin abrir la web.

Uso (desde la raíz del proyecto):  py c\probar_c.py
Muestra la lectura de C y la de psutil lado a lado: deben ser parecidas.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # para importar "monitor"

import psutil
from monitor.lector_c import disponible, leer_con_c, CARPETA_C, NOMBRE_LIBRERIA

if not disponible():
    print(f"No se encontró {NOMBRE_LIBRERIA} en {CARPETA_C}. Compílala con c\\compilar.bat")
    sys.exit(1)

c = leer_con_c(500)
bat = psutil.sensors_battery()
py = {
    "cpu": psutil.cpu_percent(interval=0.5),
    "ram": psutil.virtual_memory().percent,
    "bateria": round(bat.percent, 1) if bat else None,
}

print("Librería de C cargada correctamente.\n")
print(f"{'Recurso':<10}{'C (API del sistema)':>22}{'psutil':>12}")
for clave in ("cpu", "ram", "disco", "bateria"):
    valor_c = "N/A" if c[clave] is None else f"{c[clave]}%"
    valor_py = py.get(clave, "-")
    valor_py = "N/A" if valor_py is None else (valor_py if valor_py == "-" else f"{valor_py}%")
    print(f"{clave.upper():<10}{valor_c:>22}{valor_py:>12}")
print("\nLa CPU varía entre mediciones; la RAM y la batería deben coincidir casi exacto.")
