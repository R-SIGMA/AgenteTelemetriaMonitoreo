from django.db import models
from django.contrib.auth.models import User


class RegistroCritico(models.Model):
    equipo = models.CharField(max_length=100)
    recurso = models.CharField(max_length=50)  # Ej: CPU, RAM, Disco, Batería
    valor = models.FloatField()
    detalle = models.CharField(max_length=255)
    usuario_activo = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    fecha = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"[{self.fecha.strftime('%d/%m %H:%M:%S')}] {self.equipo} - {self.detalle}"