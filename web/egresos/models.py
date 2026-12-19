from decimal import Decimal

from django.db import models
from django.conf import settings


# ============================================================
# MODELO: EGRESOS FIJOS
# ============================================================

class EgresosFijos(models.Model):

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="egresos_fijos"
    )

    name = models.CharField(max_length=255)
    reason = models.TextField()

    quantity = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )

    period = models.CharField(max_length=100)

    class Meta:
        verbose_name_plural = "Egresos Fijos"

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return f"/EgresosFijos/{self.name}/"


# ============================================================
# MODELO: EGRESOS EXTRAORDINARIOS
# ============================================================

class EgresosExtra(models.Model):

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="egresos_extra"
    )

    name = models.CharField(max_length=255)
    reason = models.TextField()

    quantity = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )

    date = models.DateField()

    class Meta:
        verbose_name_plural = "Egresos Extra"

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return f"/EgresosExtra/{self.name}/"


# ============================================================
# MODELO: PAGOS DE EGRESOS FIJOS
# ============================================================

class EgresoPago(models.Model):

    egreso_fijo = models.ForeignKey(
        EgresosFijos,
        related_name="pagos",
        on_delete=models.CASCADE
    )

    date = models.DateField()

    # Importe habitual del egreso en el momento del pago.
    expected_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )

    # Importe real pagado por el usuario.
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )

    # Motivo por el que el importe real es diferente
    # del importe esperado.
    novelty_reason = models.TextField(
        blank=True,
        default=""
    )

    class Meta:
        verbose_name_plural = "Pagos de Egresos"

    # Diferencia calculada automáticamente.
    @property
    def difference(self):
        return self.amount - self.expected_amount

    # Indica si el pago presenta una novedad.
    @property
    def has_novelty(self):
        return self.difference != Decimal("0.00")

    def __str__(self):
        return (
            f"Pago {self.amount} el {self.date} "
            f"para {self.egreso_fijo.name}"
        )