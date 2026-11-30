# Lectura del hardware en C

- `telemetria.c`: lee CPU, RAM, disco y batería con la API de Windows (y de Linux, para pruebas).
- `telemetria.dll`: la librería ya compilada para Windows de 64 bits.
- `compilar.bat`: vuelve a compilar la DLL con gcc (MinGW-w64).
- `probar_c.py`: compara la lectura de C con la de psutil, sin abrir la web.

Python la usa desde `monitor/lector_c.py` con `ctypes`. Si la DLL no está, la web usa psutil.

```
py c\probar_c.py        # prueba rápida
c\compilar.bat          # recompilar (requiere gcc)
```
