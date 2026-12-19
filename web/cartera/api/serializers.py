
from decimal import Decimal
from rest_framework import serializers

from cartera.models import Cartera, MovimientoCartera


# ==================================================
# SERIALIZER: CARTERA
# ==================================================

class CarteraSerializer(serializers.ModelSerializer):

    class Meta:
        model = Cartera

        fields = [
            "saldo_disponible",
            "moneda",
            "inicializada",
            "fecha_actualizacion"
        ]

        read_only_fields = fields


# ==================================================
# SERIALIZER: SALDO INICIAL
# ==================================================

class SaldoInicialSerializer(serializers.Serializer):

    monto = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.00")
    )


# ==================================================
# SERIALIZER: MOVIMIENTOS
# ==================================================

class MovimientoCarteraSerializer(serializers.ModelSerializer):

    class Meta:
        model = MovimientoCartera

        fields = [
            "id",
            "tipo",
            "monto",
            "descripcion",
            "saldo_anterior",
            "saldo_posterior",
            "referencia_tipo",
            "referencia_id",
            "fecha_efectiva",
            "fecha_creacion"
        ]

        read_only_fields = fields
