"""
routing.py - Rutas del WebSocket (equivalente a urls.py, pero para WebSocket).

asgi.py envía aquí las conexiones WebSocket. La dirección ws://<servidor>/ws/telemetria/
la atiende TelemetriaConsumer (consumers.py).
"""
from django.urls import re_path
from . import consumers

websocket_urlpatterns = [
    # re_path usa una expresión regular: la ruta debe terminar exactamente en "ws/telemetria/"
    re_path(r'ws/telemetria/$', consumers.TelemetriaConsumer.as_asgi()),
]
