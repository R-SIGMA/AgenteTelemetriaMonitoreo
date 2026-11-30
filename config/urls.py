"""
urls.py - Rutas HTTP de la web: qué vista atiende cada dirección.

Las rutas del WebSocket están aparte, en monitor/routing.py.
"""
from django.contrib import admin
from django.urls import path
from monitor import views

urlpatterns = [
    path('admin/', admin.site.urls),                     # panel de administración de Django
    path('', views.dashboard, name='dashboard'),          # página principal (requiere login)
    path('login/', views.login_view, name='login'),       # iniciar sesión
    path('registro/', views.registro_view, name='registro'),  # crear usuario
    path('logout/', views.logout_view, name='logout'),    # cerrar sesión
    path('polling/', views.polling_metricas, name='polling_metricas'),  # métricas en JSON (alternativa al WebSocket)
]
