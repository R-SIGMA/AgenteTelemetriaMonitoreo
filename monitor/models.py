"""
models.py - Estructura de la base de datos de la web (la "M" de MVC en Django).

Define una sola tabla propia: RegistroCritico. Los usuarios los guarda la tabla
"auth_user" que Django ya trae (login, registro y contraseñas con hash).
Django convierte esta clase en una tabla de SQLite con "py manage.py migrate".
"""
from django.db import models
from django.contrib.auth.models import User  # tabla de usuarios propia de Django


class RegistroCritico(models.Model):
    # EXPLICAR - models.py
    # QUÉ:     cada fila es una alerta: un recurso que pasó su umbral.
    # CÓMO:    cada atributo es una columna; Django crea la tabla y el "id" solo.
    # POR QUÉ: se guardan solo los estados críticos, no cada lectura, para que el
    #          historial muestre lo importante y la base de datos no crezca sin control.
    equipo = models.CharField(max_length=100)   # nombre del equipo (hostname)
    recurso = models.CharField(max_length=50)   # Ej: CPU, RAM, Disco, Batería
    valor = models.FloatField()                 # porcentaje medido (con decimales)
    detalle = models.CharField(max_length=255)  # mensaje que se muestra en el dashboard
    # Relación con el usuario conectado: muchos registros -> un usuario (llave foránea).
    # SET_NULL: si se borra el usuario, el registro se conserva, pero sin usuario.
    usuario_activo = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    fecha = models.DateTimeField(auto_now_add=True)  # se llena sola al crear el registro

    def __str__(self):
        # Texto que se ve al imprimir el registro (por ejemplo, en el admin de Django)
        return f"[{self.fecha.strftime('%d/%m %H:%M:%S')}] {self.equipo} - {self.detalle}"
