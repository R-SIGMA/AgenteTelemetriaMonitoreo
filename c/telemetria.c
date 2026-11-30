/*
 * telemetria.c - Lectura del hardware en C, para usarla desde Python.
 *
 * EXPLICAR - telemetria.c
 * QUÉ:     lee CPU, RAM, disco y batería directamente con la API del sistema
 *          operativo y devuelve todo en una estructura (LecturaC).
 * CÓMO:    se compila como librería compartida (telemetria.dll en Windows,
 *          libtelemetria.so en Linux). Python la carga con ctypes
 *          (monitor/lector_c.py) y llama a tel_leer().
 * POR QUÉ: C habla directo con el sistema operativo (las mismas funciones que usan
 *          los drivers y el Administrador de tareas); Python se queda con la web,
 *          la base de datos y las alertas.
 *
 * Compilar en Windows:  gcc -shared -O2 -o telemetria.dll telemetria.c
 * Compilar en Linux:    gcc -shared -fPIC -O2 -o libtelemetria.so telemetria.c
 */

#include <stdio.h>
#include <string.h>

/* En Windows, una función de una DLL debe marcarse como "exportada"
   para que Python la pueda encontrar por su nombre. */
#ifdef _WIN32
  #include <windows.h>
  #define EXPORTAR __declspec(dllexport)
#else
  #include <unistd.h>
  #include <sys/statvfs.h>
  #define EXPORTAR
#endif

/*
 * Estructura que se comparte con Python. El ORDEN y el TIPO de cada campo
 * deben ser iguales a la clase LecturaC de monitor/lector_c.py.
 */
typedef struct {
    double cpu;           /* % de CPU usada                                  */
    double ram;           /* % de RAM usada                                  */
    double disco;         /* % de disco usado (todas las unidades fijas)     */
    double bateria;       /* % de batería (solo vale si tiene_bateria == 1)  */
    int    tiene_bateria; /* 1 = hay batería; 0 = PC de escritorio           */
    int    cargando;      /* 1 = conectada al cargador                       */
} LecturaC;

/* Versión de la librería: Python la usa para comprobar que cargó bien. */
EXPORTAR int tel_version(void) {
    return 1;
}

#ifdef _WIN32
/* ------------------------------------------------------------- WINDOWS */

/* Convierte un FILETIME (dos números de 32 bits) en uno solo de 64 bits. */
static unsigned long long a_64(FILETIME t) {
    return ((unsigned long long)t.dwHighDateTime << 32) | t.dwLowDateTime;
}

/* CPU: toma dos "fotos" de los tiempos del procesador separadas por ms
   milisegundos y calcula qué parte de ese tiempo NO estuvo inactivo. */
static int leer_cpu(unsigned int ms, double *salida) {
    FILETIME inactivo1, kernel1, usuario1, inactivo2, kernel2, usuario2;
    if (!GetSystemTimes(&inactivo1, &kernel1, &usuario1)) return 0;
    Sleep(ms);
    if (!GetSystemTimes(&inactivo2, &kernel2, &usuario2)) return 0;

    unsigned long long inactivo = a_64(inactivo2) - a_64(inactivo1);
    /* el tiempo de kernel ya incluye el tiempo inactivo */
    unsigned long long total = (a_64(kernel2) - a_64(kernel1)) + (a_64(usuario2) - a_64(usuario1));
    if (total == 0) { *salida = 0.0; return 1; }
    *salida = 100.0 * (double)(total - inactivo) / (double)total;
    return 1;
}

/* RAM: GlobalMemoryStatusEx devuelve la memoria total y la disponible. */
static int leer_ram(double *salida) {
    MEMORYSTATUSEX m;
    m.dwLength = sizeof(m);  /* obligatorio antes de llamar a la función */
    if (!GlobalMemoryStatusEx(&m) || m.ullTotalPhys == 0) return 0;
    *salida = 100.0 * (double)(m.ullTotalPhys - m.ullAvailPhys) / (double)m.ullTotalPhys;
    return 1;
}

/* Disco: recorre las letras de unidad (A: a Z:) y suma solo los discos fijos,
   igual que obtener_uso_disco_real() en consumers.py. */
static int leer_disco(double *salida) {
    DWORD unidades = GetLogicalDrives();  /* un bit por cada letra que existe */
    unsigned long long total = 0, libre = 0;
    char ruta[] = "A:\\";
    for (int i = 0; i < 26; i++) {
        if (!(unidades & (1u << i))) continue;
        ruta[0] = (char)('A' + i);
        if (GetDriveTypeA(ruta) != DRIVE_FIXED) continue;  /* ignora USB, CD, red */
        ULARGE_INTEGER disponible, total_unidad, libre_unidad;
        if (GetDiskFreeSpaceExA(ruta, &disponible, &total_unidad, &libre_unidad)) {
            total += total_unidad.QuadPart;
            libre += libre_unidad.QuadPart;
        }
    }
    if (total == 0) return 0;
    *salida = 100.0 * (double)(total - libre) / (double)total;
    return 1;
}

/* Batería: GetSystemPowerStatus. BatteryFlag 128 = "no hay batería". */
static void leer_bateria(LecturaC *l) {
    SYSTEM_POWER_STATUS e;
    l->tiene_bateria = 0;
    l->cargando = 0;
    l->bateria = 0.0;
    if (!GetSystemPowerStatus(&e)) return;
    if (e.BatteryFlag == 128 || e.BatteryFlag == 255 || e.BatteryLifePercent == 255) return;
    l->tiene_bateria = 1;
    l->bateria = (double)e.BatteryLifePercent;
    l->cargando = (e.ACLineStatus == 1);  /* 1 = conectado a la corriente */
}

#else
/* --------------------------------------------- LINUX (para pruebas)  */

/* CPU: /proc/stat da los tiempos acumulados del procesador. */
static int foto_cpu(unsigned long long *inactivo, unsigned long long *total) {
    unsigned long long u, n, s, i, io, irq, sirq, st;
    FILE *f = fopen("/proc/stat", "r");
    if (!f) return 0;
    int ok = fscanf(f, "cpu %llu %llu %llu %llu %llu %llu %llu %llu",
                    &u, &n, &s, &i, &io, &irq, &sirq, &st) == 8;
    fclose(f);
    if (!ok) return 0;
    *inactivo = i + io;
    *total = u + n + s + i + io + irq + sirq + st;
    return 1;
}

static int leer_cpu(unsigned int ms, double *salida) {
    unsigned long long i1, t1, i2, t2;
    if (!foto_cpu(&i1, &t1)) return 0;
    usleep(ms * 1000);
    if (!foto_cpu(&i2, &t2)) return 0;
    if (t2 == t1) { *salida = 0.0; return 1; }
    *salida = 100.0 * (double)((t2 - t1) - (i2 - i1)) / (double)(t2 - t1);
    return 1;
}

/* RAM: /proc/meminfo (MemTotal y MemAvailable, en kB). */
static int leer_ram(double *salida) {
    char linea[128];
    unsigned long long total = 0, disponible = 0, valor;
    FILE *f = fopen("/proc/meminfo", "r");
    if (!f) return 0;
    while (fgets(linea, sizeof(linea), f)) {
        if (sscanf(linea, "MemTotal: %llu", &valor) == 1) total = valor;
        if (sscanf(linea, "MemAvailable: %llu", &valor) == 1) disponible = valor;
    }
    fclose(f);
    if (total == 0) return 0;
    *salida = 100.0 * (double)(total - disponible) / (double)total;
    return 1;
}

/* Disco: statvfs de la partición raíz "/". */
static int leer_disco(double *salida) {
    struct statvfs s;
    if (statvfs("/", &s) != 0 || s.f_blocks == 0) return 0;
    *salida = 100.0 * (double)(s.f_blocks - s.f_bfree) / (double)s.f_blocks;
    return 1;
}

/* Batería: /sys/class/power_supply/BAT0 (no existe en un servidor). */
static void leer_bateria(LecturaC *l) {
    int porcentaje;
    char estado[32] = "";
    l->tiene_bateria = 0;
    l->cargando = 0;
    l->bateria = 0.0;
    FILE *f = fopen("/sys/class/power_supply/BAT0/capacity", "r");
    if (!f) return;
    if (fscanf(f, "%d", &porcentaje) == 1) {
        l->tiene_bateria = 1;
        l->bateria = (double)porcentaje;
    }
    fclose(f);
    f = fopen("/sys/class/power_supply/BAT0/status", "r");
    if (f) {
        if (fscanf(f, "%31s", estado) == 1) l->cargando = (strcmp(estado, "Discharging") != 0);
        fclose(f);
    }
}
#endif

/*
 * Función principal que llama Python.
 * Recibe: ms_cpu (cuánto medir la CPU) y un puntero a la estructura que llenará.
 * Devuelve: 1 si leyó todo bien; 0 si algo falló (Python usa psutil de respaldo).
 */
EXPORTAR int tel_leer(unsigned int ms_cpu, LecturaC *salida) {
    if (salida == NULL) return 0;
    memset(salida, 0, sizeof(LecturaC));
    if (!leer_cpu(ms_cpu, &salida->cpu)) return 0;
    if (!leer_ram(&salida->ram)) return 0;
    if (!leer_disco(&salida->disco)) return 0;
    leer_bateria(salida);  /* sin batería no es un error */
    return 1;
}
