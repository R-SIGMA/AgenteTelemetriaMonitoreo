import os
import json
import asyncio
import platform
import socket
import traceback
import psutil
from datetime import timedelta
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from django.utils import timezone
from django.contrib.auth.models import User
from .models import RegistroCritico

# Umbrales críticos (%)
UMBRAL_CPU = 85.0
UMBRAL_RAM = 85.0
UMBRAL_DISCO = 90.0
UMBRAL_BATERIA = 20.0


def obtener_uso_disco_real():
    """Calcula el almacenamiento real de forma segura en Windows, macOS y Linux."""
    sistema = platform.system()

    if sistema == 'Darwin':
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
                continue

        if total_bytes > 0:
            return round((usados_bytes / total_bytes) * 100, 1)
        return psutil.disk_usage('C:\\').percent

    else:
        uso = psutil.disk_usage('/')
        return round((uso.used / uso.total) * 100, 1)


class TelemetriaConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        user = self.scope.get("user")
        if not user or not user.is_authenticated:
            await self.close()
            return

        self.user_id = user.id
        await self.accept()
        self.activo = True
        self.tarea_envio = asyncio.create_task(self.enviar_telemetria_continua())

    async def disconnect(self, close_code):
        self.activo = False
        if hasattr(self, 'tarea_envio'):
            self.tarea_envio.cancel()

    async def receive(self, text_data):
        """Recibe comandos desde el dashboard sin cerrar el socket si hay errores."""
        try:
            data = json.loads(text_data)
            if data.get('accion') == 'simular_anomalia':
                tipo = data.get('tipo', 'total')
                datos_simulados = await self.obtener_y_registrar_datos(tipo_simulacion=tipo)
                await self.send(text_data=json.dumps(datos_simulados))
        except Exception as e:
            print("ERROR EN RECEIVE WEBSOCKET:", e)
            traceback.print_exc()

    async def enviar_telemetria_continua(self):
        try:
            while self.activo:
                try:
                    datos = await self.obtener_y_registrar_datos(tipo_simulacion=None)
                    await self.send(text_data=json.dumps(datos))
                except Exception as e:
                    print("ERROR EN LOOP TELEMETRIA:", e)
                    traceback.print_exc()
                await asyncio.sleep(5)
        except asyncio.CancelledError:
            pass

    @database_sync_to_async
    def obtener_y_registrar_datos(self, tipo_simulacion=None):
        usuario = User.objects.filter(id=self.user_id).first()

        # 1. Lecturas reales base
        cpu = psutil.cpu_percent(interval=0.2)
        ram = psutil.virtual_memory().percent
        disco = obtener_uso_disco_real()

        bat = psutil.sensors_battery()
        bateria = round(bat.percent, 1) if bat else None
        cargando = bat.power_plugged if bat else None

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
        criticos = []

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

        if bateria is not None and bateria <= UMBRAL_BATERIA and not cargando:
            tag = " [SIMULADO]" if tipo_simulacion in ('bateria', 'total') else ""
            criticos.append(('Batería', bateria, f"Batería crítica desconectada ({bateria}%){tag}"))

        # 4. Guardar en SQLite
        for recurso, valor, detalle in criticos:
            ya_existe = False if tipo_simulacion else RegistroCritico.objects.filter(
                equipo=nombre_equipo,
                recurso=recurso,
                fecha__gte=timezone.now() - timedelta(minutes=1)
            ).exists()

            if not ya_existe:
                RegistroCritico.objects.create(
                    equipo=nombre_equipo,
                    recurso=recurso,
                    valor=valor,
                    detalle=detalle,
                    usuario_activo=usuario
                )

        registros = list(
            RegistroCritico.objects.order_by('-fecha')[:10].values(
                'recurso', 'detalle', 'usuario_activo__username', 'fecha'
            )
        )
        for r in registros:
            r['fecha'] = timezone.localtime(r['fecha']).strftime('%d/%m %H:%M:%S')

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
        }