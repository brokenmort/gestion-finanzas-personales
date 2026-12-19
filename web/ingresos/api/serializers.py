from rest_framework import serializers
from ingresos.models import IngresosFijos, IngresosExtra, IngresoPago
from decimal import Decimal


# ----------------------------
# SERIALIZER: IngresoPago
# ----------------------------
# Se encarga de representar los pagos individuales asociados
# a un ingreso fijo.

class IngresoPagoSerializer(serializers.ModelSerializer):

    # Validar que el importe realmente recibido sea positivo.
    amount = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.01")
    )

    # Propiedades calculadas del modelo.
    difference = serializers.DecimalField(
        max_digits=11,
        decimal_places=2,
        read_only=True
    )

    has_novelty = serializers.BooleanField(
        read_only=True
    )

    class Meta:

        model = IngresoPago

        fields = [
            "id",
            "ingreso_fijo",
            "date",
            "expected_amount",
            "amount",
            "difference",
            "has_novelty",
            "novelty_reason"
        ]

        read_only_fields = [
            "id",
            "ingreso_fijo",
            "expected_amount",
            "difference",
            "has_novelty"
        ]

    # ==============================================
    # VALIDAR LAS NOVEDADES DEL COBRO
    # ==============================================

    def validate(self, attrs):

        # Si editamos un pago, conservamos su importe esperado.
        if self.instance is not None:

            expected = self.instance.expected_amount

        else:

            # Obtenemos el ingreso fijo desde el contexto.
            ingreso = self.context.get("ingreso_fijo")

            if ingreso is None:
                raise serializers.ValidationError(
                    "No se ha especificado un ingreso fijo."
                )

            expected = ingreso.quantity

        if expected < Decimal("0.00"):
            raise serializers.ValidationError(
                "El importe esperado no puede ser negativo."
            )

        amount = attrs.get(
            "amount",
            getattr(self.instance, "amount", None)
        )

        reason = attrs.get(
            "novelty_reason",
            getattr(self.instance, "novelty_reason", "")
        ).strip()

        # Si existe una diferencia, solicitar una explicación.
        if amount != expected and not reason:

            raise serializers.ValidationError({
                "novelty_reason":
                    "Debes indicar el motivo de la diferencia."
            })

        # Si no existe diferencia, no hay motivo de novedad.
        attrs["novelty_reason"] = (
            reason if amount != expected else ""
        )

        return attrs

# ----------------------------
# SERIALIZER: IngresosFijos
# ----------------------------
# Serializa ingresos fijos, incluyendo también los pagos
# asociados (relación inversa `pagos`).
class IngresosFijosSerializer(serializers.ModelSerializer):
    # El owner se muestra como el email del usuario (no editable)
    owner = serializers.ReadOnlyField(source="owner.email")
    # Relación anidada: mostramos pagos asociados a este ingreso fijo
    pagos = IngresoPagoSerializer(many=True, read_only=True)

    class Meta:
        model = IngresosFijos
        fields = ["id", "owner", "name", "reason", "quantity", "period", "pagos"]


# ----------------------------
# SERIALIZER: IngresosExtra
# ----------------------------
# Serializa ingresos extra simples (freelance, horas extra, etc.)
class IngresosExtraSerializer(serializers.ModelSerializer):
    owner = serializers.ReadOnlyField(source="owner.email")

    class Meta:
        model = IngresosExtra
        fields = ["id", "owner", "name", "reason", "quantity", "date"]
