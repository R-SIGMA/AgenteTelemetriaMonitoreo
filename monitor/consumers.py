"""
consumers.py - Canal WebSocket del dashboard (la comunicación en tiempo real).

Un WebSocket es una conexión que queda abierta entre el navegador y el servidor:
el servidor envía las métricas cada 5 segundos sin que la página tenga que pedirlas.
Lo maneja Django Channels; la ruta está en routing.py (ws/telemetria/).
"""
import os
import json
import asyncio
import platform
import socket
import traceback
import psutil  # consulta CPU, RAM, disco y batería al sistema operativo
from datetime import timedelta
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from django.utils import timezone
from django.contrib.auth.models import User
from .models import RegistroCritico
from .lector_c import leer_con_c  # lectura del hardware hecha en C (c/telemetria.c)

# Umbrales críticos (%): si un valor llega a estos límites, se marca como alerta
UMBRAL_CPU = 85.0
UMBRAL_RAM = 85.0
UMBRAL_DISCO = 90.0
UMBRAL_BATERIA = 20.0


def obtener_uso_disco_real():
    """Calcula el almacenamiento real de forma segura en Windows, macOS y Linux."""
    # EXPLICAR 1/4 - consumers.py
    # QUÉ:     porcentaje de disco usado, sumando todas las unidades del equipo.
    # CÓMO:    según el sistema operativo, recorre las particiones y suma bytes.
    # POR QUÉ: cada sistema guarda los discos distinto; en macOS la partición "/"
    #          no muestra el uso real, y en Windows puede haber varias unidades (C:, D:...).
    sistema = platform.system()

    if sistema == 'Darwin':  # macOS
        ruta = '/System/Volumes/Data' if os.path.exists('/System/Volumes/Data') else '/'
        uso = psutil.disk_usage(ruta)
        return round((uso.used / uso.total) * 100, 1)

    elif sistema == 'Windows':
        total_bytes = 0
        usados_bytes = 0
        for part in psutil.disk_partitions(all=False):
            # Ignora unidades sin sistema de archivos o CD-ROMs vacíos
            if not part.fstype or 'cdrom' in part.opts.lower():
                continue
            try:
                uso = psutil.disk_usage(part.mountpoint)
                total_bytes += uso.total
                usados_bytes += uso.used
            except Exception:
                continue  # una unidad que no se puede leer no detiene el cálculo

        if total_bytes > 0:
            return round((usados_bytes / total_bytes) * 100, 1)
        return psutil.disk_usage('C:\\').percent  # respaldo: solo la unidad C:

    else:  # Linux
        uso = psutil.disk_usage('/')
        return round((uso.used / uso.total) * 100, 1)


class TelemetriaConsumer(AsyncWebsocketConsumer):
    """Una instancia por cada navegador conectado al dashboard."""

    async def connect(self):
        # EXPLICAR 2/4 - consumers.py
        # QUÉ:     se ejecuta cuando el navegador abre el WebSocket.
        # CÓMO:    (1) rechaza si no hay sesión, (2) acepta la conexión y
        #          (3) lanza en segundo plano la tarea que envía datos cada 5 s.
        # POR QUÉ: solo usuarios con login ven la telemetría; la tarea en segundo
        #          plano permite seguir recibiendo mensajes (los botones de simular).
        user = self.scope.get("user")  # el usuario lo agrega AuthMiddlewareStack (asgi.py)
        if not user or not user.is_authenticated:
            await self.close()  # (1)
            return

        self.user_id = user.id
        await self.accept()  # (2)
        self.activo = True
        self.tarea_envio = asyncio.create_task(self.enviar_telemetria_continua())  # (3)

    async def disconnect(self, close_code):
        # El navegador se cerró o se perdió la conexión: se detiene el envío
        self.activo = False
        if hasattr(self, 'tarea_envio'):
            self.tarea_envio.cancel()

    async def receive(self, text_data):
        """Recibe comandos desde el dashboard sin cerrar el socket si hay errores."""
        # Llega cuando el usuario pulsa un botón "Simular anomalía" en el dashboard
        try:
            data = json.loads(text_data)  # texto JSON -> diccionario
            if data.get('accion') == 'simular_anomalia':
                tipo = data.get('tipo', 'total')  # cpu, ram, disco, bateria o total
                datos_simulados = await self.obtener_y_registrar_datos(tipo_simulacion=tipo)
                await self.send(text_data=json.dumps(datos_simulados))  # responde al momento
        except Exception as e:
            # Un mensaje mal formado no debe tumbar la conexión
            print("ERROR EN RECEIVE WEBSOCKET:", e)
            traceback.print_exc()

    async def enviar_telemetria_continua(self):
        # EXPLICAR 3/4 - consumers.py
        # QUÉ:     el ciclo que envía la telemetría al navegador.
        # CÓMO:    mientras la conexión siga activa: lee, guarda, envía y espera 5 s.
        # POR QUÉ: asyncio.sleep no bloquea el servidor: puede atender a otros
        #          usuarios mientras espera. Si una lectura falla, el ciclo sigue.
        try:
            while self.activo:
                try:
                    datos = await self.obtener_y_registrar_datos(tipo_simulacion=None)
                    await self.send(text_data=json.dumps(datos))  # diccionario -> texto JSON
                except Exception as e:
                    print("ERROR EN LOOP TELEMETRIA:", e)
                    traceback.print_exc()
                await asyncio.sleep(5)
        except asyncio.CancelledError:
            pass  # la tarea se canceló en disconnect(): termina sin error

    @database_sync_to_async  # el ORM de Django es síncrono: esto lo ejecuta sin bloquear el WebSocket
    def obtener_y_registrar_datos(self, tipo_simulacion=None):
        # EXPLICAR 4/4 - consumers.py
        # QUÉ:     un ciclo completo: leer -> (simular) -> evaluar -> guardar -> responder.
        # CÓMO:    sigue los pasos numerados (1) a (5) de abajo.
        # POR QUÉ: el mismo código sirve para datos reales y simulados; la simulación
        #          solo reemplaza valores y se marca con [SIMULADO] en el historial.
        usuario = User.objects.filter(id=self.user_id).first()

        # 1. Lecturas reales base: primero con C; si la DLL no está, con psutil
        lectura_c = leer_con_c(200)
        if lectura_c is not None:
            cpu = lectura_c['cpu']
            ram = lectura_c['ram']
            disco = lectura_c['disco']
            bateria = lectura_c['bateria']
            cargando = lectura_c['cargando']
            fuente = 'C (API del sistema)'
        else:
            cpu = psutil.cpu_percent(interval=0.2)
            ram = psutil.virtual_memory().percent
            disco = obtener_uso_disco_real()

            bat = psutil.sensors_battery()  # None si el equipo no tiene batería
            bateria = round(bat.percent, 1) if bat else None
            cargando = bat.power_plugged if bat else None
            fuente = 'psutil'

        # 2. Sobrescribir valores según el botón de simulación presionado
        if tipo_simulacion in ('cpu', 'total'):
            cpu = 97.5
        if tipo_simulacion in ('ram', 'total'):
            ram = 94.2
        if tipo_simulacion in ('disco', 'total'):
            disco = 96.8
        if tipo_simulacion in ('bateria', 'total'):
            bateria = 8.0
            cargando = False

        nombre_equipo = socket.gethostname()
        criticos = []  # lista de (recurso, valor, mensaje)

        # 3. Evaluar umbrales críticos
        if cpu >= UMBRAL_CPU:
            tag = " [SIMULADO]" if tipo_simulacion in ('cpu', 'total') else ""
            criticos.append(('CPU', cpu, f"CPU en estado crítico ({cpu}%){tag}"))

        if ram >= UMBRAL_RAM:
            tag = " [SIMULADO]" if tipo_simulacion in ('ram', 'total') else ""
            criticos.append(('RAM', ram, f"Memoria RAM saturada ({ram}%){tag}"))

        if disco >= UMBRAL_DISCO:
            tag = " [SIMULADO]" if tipo_simulacion in ('disco', 'total') else ""
            criticos.append(('Almacenamiento', disco, f"Almacenamiento lleno ({disco}%){tag}"))

        # Batería: alerta si está baja Y desconectada (cargando no es un problema)
        if bateria is not None and bateria <= UMBRAL_BATERIA and not cargando:
            tag = " [SIMULADO]" if tipo_simulacion in ('bateria', 'total') else ""
            criticos.append(('Batería', bateria, f"Batería crítica desconectada ({bateria}%){tag}"))

        # 4. Guardar en SQLite
        for recurso, valor, detalle in criticos:
            # Las simulaciones siempre se guardan; las reales, máximo 1 por minuto y recurso
            ya_existe = False if tipo_simulacion else RegistroCritico.objects.filter(
                equipo=nombre_equipo,
                recurso=recurso,
                fecha__gte=timezone.now() - timedelta(minutes=1)
            ).exists()

            if not ya_existe:
                RegistroCritico.objects.create(  # INSERT con el ORM de Django
                    equipo=nombre_equipo,
                    recurso=recurso,
                    valor=valor,
                    detalle=detalle,
                    usuario_activo=usuario
                )

        # Últimos 10 registros guardados, del más reciente al más antiguo
        registros = list(
            RegistroCritico.objects.order_by('-fecha')[:10].values(
                'recurso', 'detalle', 'usuario_activo__username', 'fecha'
            )
        )
        for r in registros:
            r['fecha'] = timezone.localtime(r['fecha']).strftime('%d/%m %H:%M:%S')

        # 5. Respuesta que recibe el navegador (ver socket.onmessage en dashboard.html)
        return {
            'cpu': cpu,
            'ram': ram,
            'disco': disco,
            'bateria': bateria,
            'cargando': cargando,
            'en_alerta': len(criticos) > 0,
            'alertas_activas': [c[2] for c in criticos],
            'historial_bd': registros,
            'hora_servidor': timezone.localtime(timezone.now()).strftime('%H:%M:%S'),
            'fuente': fuente,  # quién hizo la lectura: C o psutil
        }
