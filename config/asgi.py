"""
asgi.py - Punto de entrada del servidor (lo usa Daphne al correr "runserver").

ASGI permite atender dos tipos de conexiones en el mismo servidor:
- "http": las páginas normales (login, registro, dashboard).
- "websocket": la conexión en tiempo real del dashboard.
"""
import os
from django.core.asgi import get_asgi_application
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.auth import AuthMiddlewareStack
import monitor.routing

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

application = ProtocolTypeRouter({
    "http": get_asgi_application(),  # peticiones HTTP: las atiende Django normal (urls.py)
    # AuthMiddlewareStack lee la sesión y agrega el usuario a la conexión,
    # así consumers.py sabe si hay login (self.scope["user"])
    "websocket": AuthMiddlewareStack(
        URLRouter(
            monitor.routing.websocket_urlpatterns
        )
    ),
})
