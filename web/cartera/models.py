from decimal import Decimal
from django.db import models
from django.conf import settings
from django.utils import timezone


# ==================================================
# MODELO: CARTERA
# ==================================================

class Cartera(models.Model):

    # Cada usuario puede tener una única cartera.
    owner = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="cartera"
    )

    # Dinero disponible para realizar operaciones.
    saldo_disponible = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00")
    )

    # Moneda utilizada en la cartera.
    moneda = models.CharField(
        max_length=3,
        default="EUR"
    )

    # Indica si el usuario ha configurado su saldo inicial.
    inicializada = models.BooleanField(default=False)

    fecha_creacion = models.DateTimeField(auto_now_add=True)

    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Cartera"
        verbose_name_plural = "Carteras"

        constraints = [
            models.CheckConstraint(
                condition=models.Q(saldo_disponible__gte=0),
                name="cartera_saldo_no_negativo"
            )
        ]

    def __str__(self):
        return f"{self.owner.email} - {self.saldo_disponible} {self.moneda}"


# ==================================================
# MODELO: MOVIMIENTOS DE CARTERA
# ==================================================

class MovimientoCartera(models.Model):

    class TipoMovimiento(models.TextChoices):
        SALDO_INICIAL = "SALDO_INICIAL", "Saldo inicial"
        INGRESO = "INGRESO", "Ingreso"
        EGRESO = "EGRESO", "Egreso"
        AHORRO = "AHORRO", "Ahorro"
        PRESTAMO = "PRESTAMO", "Préstamo"
        AJUSTE = "AJUSTE", "Ajuste"
        REVERSION = "REVERSION", "Reversión"

    # Cartera a la que pertenece el movimiento.
    cartera = models.ForeignKey(
        Cartera,
        on_delete=models.CASCADE,
        related_name="movimientos"
    )

    # Clasificación del movimiento financiero.
    tipo = models.CharField(
        max_length=20,
        choices=TipoMovimiento.choices
    )

    # Positivo para entradas y negativo para salidas.
    monto = models.DecimalField(
        max_digits=14,
        decimal_places=2
    )

    descripcion = models.TextField(blank=True, default="")

    # Saldo que existía antes de registrar el movimiento.
    saldo_anterior = models.DecimalField(
        max_digits=14,
        decimal_places=2
    )

    # Saldo resultante después del movimiento.
    saldo_posterior = models.DecimalField(
        max_digits=14,
        decimal_places=2
    )

    # Identifica el modelo que originó el movimiento.
    referencia_tipo = models.CharField(
        max_length=100,
        blank=True,
        default=""
    )

    # ID del registro que originó el movimiento.
    referencia_id = models.PositiveBigIntegerField(
        null=True,
        blank=True
    )

    # Fecha efectiva de la operación financiera.
    fecha_efectiva = models.DateField(
        default=timezone.localdate
    )

    # Momento en que se registró el movimiento en el sistema.
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Movimiento de cartera"
        verbose_name_plural = "Movimientos de cartera"

        ordering = ["-fecha_creacion", "-id"]

        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(monto__gt=0) |
                    models.Q(monto__lt=0)
                ),
                name="cartera_movimiento_monto_no_cero"
            ),
            models.CheckConstraint(
                condition=models.Q(saldo_anterior__gte=0),
                name="cartera_saldo_anterior_no_negativo"
            ),
            models.CheckConstraint(
                condition=models.Q(saldo_posterior__gte=0),
                name="cartera_saldo_posterior_no_negativo"
            )
        ]

    def __str__(self):
        return f"{self.tipo} - {self.monto}"
