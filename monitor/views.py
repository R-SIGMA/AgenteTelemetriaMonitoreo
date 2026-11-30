import platform
import socket
import psutil
from datetime import timedelta
from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.utils import timezone
from django.contrib.auth import login, logout
from django.contrib.auth.forms import UserCreationForm, AuthenticationForm
from django.contrib.auth.decorators import login_required
from .models import RegistroCritico
from .consumers import obtener_uso_disco_real

# Umbrales críticos (%)
UMBRAL_CPU = 85.0
UMBRAL_RAM = 85.0
UMBRAL_DISCO = 90.0
UMBRAL_BATERIA = 20.0


def leer_hardware():
    cpu = psutil.cpu_percent(interval=0.3)
    ram = psutil.virtual_memory().percent
    ruta_disco = 'C:\\' if platform.system() == 'Windows' else '/'
    disco = obtener_uso_disco_real()

    bat = psutil.sensors_battery()
    bateria = round(bat.percent, 1) if bat else None
    cargando = bat.power_plugged if bat else None

    return {
        'nombre': socket.gethostname(),
        'tipo': 'Laptop' if bat is not None else 'PC / Servidor',
        'os': f"{platform.system()} {platform.release()}",
        'cpu': cpu,
        'ram': ram,
        'disco': disco,
        'bateria': bateria,
        'cargando': cargando,
    }


def registro_view(request):
    """Permite crear nuevos usuarios desde la propia aplicación."""
    if request.method == 'POST':
        form = UserCreationForm(request.POST)
        if form.is_valid():
            usuario = form.save()
            login(request, usuario)
            return redirect('dashboard')
    else:
        form = UserCreationForm()
    return render(request, 'monitor/registro.html', {'form': form})


def login_view(request):
    """Inicio de sesión para múltiples usuarios."""
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            login(request, form.get_user())
            return redirect('dashboard')
    else:
        form = AuthenticationForm()
    return render(request, 'monitor/login.html', {'form': form})


def logout_view(request):
    logout(request)
    return redirect('login')


@login_required
def dashboard(request):
    datos = leer_hardware()
    return render(request, 'monitor/dashboard.html', {'datos': datos})


@login_required
def polling_metricas(request):
    """Endpoint que recibe el polling cada 5 segundos."""
    datos = leer_hardware()
    criticos = []

    if datos['cpu'] >= UMBRAL_CPU:
        criticos.append(('CPU', datos['cpu'], f"CPU en estado crítico ({datos['cpu']}%)"))
    if datos['ram'] >= UMBRAL_RAM:
        criticos.append(('RAM', datos['ram'], f"Memoria RAM saturada ({datos['ram']}%)"))
    if datos['disco'] >= UMBRAL_DISCO:
        criticos.append(('Almacenamiento', datos['disco'], f"Disco casi lleno ({datos['disco']}%)"))
    if datos['bateria'] is not None and datos['bateria'] <= UMBRAL_BATERIA and not datos['cargando']:
        criticos.append(('Batería', datos['bateria'], f"Batería crítica desconectada ({datos['bateria']}%)"))

    # Guardar en base de datos si hay estado crítico (evita repetir el mismo registro en menos de 1 min)
    for recurso, valor, detalle in criticos:
        ya_existe = RegistroCritico.objects.filter(
            equipo=datos['nombre'],
            recurso=recurso,
            fecha__gte=timezone.now() - timedelta(minutes=1)
        ).exists()
        if not ya_existe:
            RegistroCritico.objects.create(
                equipo=datos['nombre'],
                recurso=recurso,
                valor=valor,
                detalle=detalle,
                usuario_activo=request.user
            )

    # Últimos 8 registros críticos guardados en BD
    registros = list(
        RegistroCritico.objects.order_by('-fecha')[:8].values(
            'recurso', 'detalle', 'usuario_activo__username', 'fecha'
        )
    )
    for r in registros:
        r['fecha'] = timezone.localtime(r['fecha']).strftime('%d/%m %H:%M:%S')

    datos['en_alerta'] = len(criticos) > 0
    datos['alertas_activas'] = [c[2] for c in criticos]
    datos['historial_bd'] = registros
    datos['hora_servidor'] = timezone.localtime(timezone.now()).strftime('%H:%M:%S')

    return JsonResponse(datos)