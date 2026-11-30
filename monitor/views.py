"""
views.py - Vistas HTTP de la web (el "controlador" en el MVC de Django).

Cada función recibe una petición (request) y devuelve una página HTML o un JSON:
- registro_view, login_view, logout_view: manejo de usuarios.
- dashboard: la página principal (solo con sesión iniciada).
- polling_metricas: alternativa por polling HTTP al WebSocket (ver consumers.py).
"""
import platform
import socket
import psutil  # librería que consulta CPU, RAM, disco y batería al sistema operativo
from datetime import timedelta
from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.utils import timezone
from django.contrib.auth import login, logout
from django.contrib.auth.forms import UserCreationForm, AuthenticationForm
from django.contrib.auth.decorators import login_required
from .models import RegistroCritico
from .consumers import obtener_uso_disco_real
from .lector_c import leer_con_c  # lectura del hardware hecha en C (c/telemetria.c)

# Umbrales críticos (%): si un valor llega a estos límites, se marca como alerta
UMBRAL_CPU = 85.0
UMBRAL_RAM = 85.0
UMBRAL_DISCO = 90.0
UMBRAL_BATERIA = 20.0


def leer_hardware():
    # EXPLICAR 1/3 - views.py
    # QUÉ:     toma una lectura del hardware del equipo.
    # CÓMO:    primero la pide a la librería en C (lector_c.py); si no está compilada,
    #          usa psutil para CPU, RAM y batería, y obtener_uso_disco_real() para el disco.
    # POR QUÉ: no escribimos un driver: C y psutil leen lo que el sistema operativo ya expone.
    lectura_c = leer_con_c(300)
    if lectura_c is not None:
        cpu = lectura_c['cpu']
        ram = lectura_c['ram']
        disco = lectura_c['disco']
        bateria = lectura_c['bateria']
        cargando = lectura_c['cargando']
        fuente = 'C (API del sistema)'
    else:
        cpu = psutil.cpu_percent(interval=0.3)  # mide la CPU durante 0.3 segundos
        ram = psutil.virtual_memory().percent   # porcentaje de RAM usada
        disco = obtener_uso_disco_real()        # suma todas las particiones del equipo

        bat = psutil.sensors_battery()          # devuelve None si el equipo no tiene batería
        bateria = round(bat.percent, 1) if bat else None
        cargando = bat.power_plugged if bat else None
        fuente = 'psutil'

    # Diccionario con todo lo que necesita el dashboard
    return {
        'nombre': socket.gethostname(),
        'tipo': 'Laptop' if bateria is not None else 'PC / Servidor',
        'os': f"{platform.system()} {platform.release()}",
        'cpu': cpu,
        'ram': ram,
        'disco': disco,
        'bateria': bateria,
        'cargando': cargando,
        'fuente': fuente,  # quién hizo la lectura: C o psutil
    }


def registro_view(request):
    """Permite crear nuevos usuarios desde la propia aplicación."""
    # GET: muestra el formulario vacío. POST: recibe los datos enviados.
    if request.method == 'POST':
        form = UserCreationForm(request.POST)  # formulario de Django: valida y guarda la contraseña con hash
        if form.is_valid():
            usuario = form.save()      # crea el usuario en la tabla auth_user
            login(request, usuario)    # inicia su sesión de inmediato
            return redirect('dashboard')
    else:
        form = UserCreationForm()
    return render(request, 'monitor/registro.html', {'form': form})


def login_view(request):
    """Inicio de sesión para múltiples usuarios."""
    # Si ya inició sesión, no tiene sentido mostrar el login: va directo al dashboard
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        # AuthenticationForm comprueba usuario y contraseña contra la base de datos
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            login(request, form.get_user())  # crea la sesión (cookie)
            return redirect('dashboard')
    else:
        form = AuthenticationForm()
    return render(request, 'monitor/login.html', {'form': form})


def logout_view(request):
    logout(request)  # cierra la sesión
    return redirect('login')


@login_required  # sin sesión iniciada, Django redirige al login (LOGIN_URL en settings.py)
def dashboard(request):
    # Primera lectura para pintar la página; luego el WebSocket la actualiza cada 5 s
    datos = leer_hardware()
    return render(request, 'monitor/dashboard.html', {'datos': datos})


@login_required
def polling_metricas(request):
    """Endpoint que recibe el polling cada 5 segundos."""
    # EXPLICAR 2/3 - views.py
    # QUÉ:     alternativa por polling HTTP: devuelve las métricas en JSON.
    # CÓMO:    (1) lee el hardware, (2) compara con los umbrales, (3) guarda las
    #          alertas en la BD y (4) responde con los datos y el historial.
    # POR QUÉ: si el WebSocket no estuviera disponible, el navegador podría
    #          preguntar aquí cada 5 segundos. Hoy el dashboard usa el WebSocket.
    datos = leer_hardware()  # (1)
    criticos = []

    # (2) Cada recurso que llegue a su umbral se agrega como (recurso, valor, mensaje)
    if datos['cpu'] >= UMBRAL_CPU:
        criticos.append(('CPU', datos['cpu'], f"CPU en estado crítico ({datos['cpu']}%)"))
    if datos['ram'] >= UMBRAL_RAM:
        criticos.append(('RAM', datos['ram'], f"Memoria RAM saturada ({datos['ram']}%)"))
    if datos['disco'] >= UMBRAL_DISCO:
        criticos.append(('Almacenamiento', datos['disco'], f"Disco casi lleno ({datos['disco']}%)"))
    # La batería es al revés: lo malo es que esté BAJA y además desconectada
    if datos['bateria'] is not None and datos['bateria'] <= UMBRAL_BATERIA and not datos['cargando']:
        criticos.append(('Batería', datos['bateria'], f"Batería crítica desconectada ({datos['bateria']}%)"))

    # (3) Guardar en base de datos si hay estado crítico (evita repetir el mismo registro en menos de 1 min)
    for recurso, valor, detalle in criticos:
        # EXPLICAR 3/3 - views.py
        # QUÉ:     evita duplicados: no guarda la misma alerta dos veces en 1 minuto.
        # CÓMO:    busca con el ORM (sin escribir SQL) un registro igual del último minuto.
        # POR QUÉ: si la RAM sigue alta, no queremos una fila nueva cada 5 segundos.
        ya_existe = RegistroCritico.objects.filter(
            equipo=datos['nombre'],
            recurso=recurso,
            fecha__gte=timezone.now() - timedelta(minutes=1)  # fecha >= hace 1 minuto
        ).exists()
        if not ya_existe:
            # INSERT en la tabla RegistroCritico, junto con el usuario conectado
            RegistroCritico.objects.create(
                equipo=datos['nombre'],
                recurso=recurso,
                valor=valor,
                detalle=detalle,
                usuario_activo=request.user
            )

    # Últimos 8 registros críticos guardados en BD (del más nuevo al más antiguo)
    registros = list(
        RegistroCritico.objects.order_by('-fecha')[:8].values(
            'recurso', 'detalle', 'usuario_activo__username', 'fecha'
        )
    )
    # Convierte la fecha a la hora local y a texto, para poder enviarla en JSON
    for r in registros:
        r['fecha'] = timezone.localtime(r['fecha']).strftime('%d/%m %H:%M:%S')

    # (4) Se agregan al diccionario los datos que pinta el dashboard
    datos['en_alerta'] = len(criticos) > 0
    datos['alertas_activas'] = [c[2] for c in criticos]
    datos['historial_bd'] = registros
    datos['hora_servidor'] = timezone.localtime(timezone.now()).strftime('%H:%M:%S')

    return JsonResponse(datos)  # responde en formato JSON
