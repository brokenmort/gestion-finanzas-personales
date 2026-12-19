from decimal import Decimal

from django.utils import timezone
from rest_framework import serializers

from egresos.models import (
    EgresosFijos,
    EgresosExtra,
    EgresoPago,
)


# ============================================================
# SERIALIZER: PAGOS DE EGRESOS FIJOS
# ============================================================

class EgresoPagoSerializer(serializers.ModelSerializer):

    # El cliente debe indicar el egreso fijo que desea pagar.
    egreso_fijo = serializers.PrimaryKeyRelatedField(
        queryset=EgresosFijos.objects.none()
    )

    difference = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        read_only=True
    )

    has_novelty = serializers.BooleanField(
        read_only=True
    )

    novelty_reason = serializers.CharField(
        required=False,
        allow_blank=True,
        trim_whitespace=True
    )

    class Meta:

        model = EgresoPago

        fields = [
            "id",
            "egreso_fijo",
            "date",
            "expected_amount",
            "amount",
            "difference",
            "has_novelty",
            "novelty_reason",
        ]

        read_only_fields = [
            "id",
            "expected_amount",
            "difference",
            "has_novelty",
        ]

    # ========================================================
    # RESTRINGIR EGRESOS AL USUARIO AUTENTICADO
    # ========================================================

    def get_fields(self):

        fields = super().get_fields()

        request = self.context.get("request")

        if request and request.user.is_authenticated:

            fields["egreso_fijo"].queryset = (
                EgresosFijos.objects.filter(
                    owner=request.user
                )
            )

        # No es obligatorio volver a enviar el egreso fijo
        # al actualizar un pago existente.
        if self.instance is not None:

            fields["egreso_fijo"].required = False

        return fields

    # ========================================================
    # VALIDAR IMPORTE REAL
    # ========================================================

    def validate_amount(self, value):

        if value <= Decimal("0.00"):

            raise serializers.ValidationError(
                "El importe debe ser mayor que cero."
            )

        return value

    # ========================================================
    # VALIDAR FECHA
    # ========================================================

    def validate_date(self, value):

        if value > timezone.localdate():

            raise serializers.ValidationError(
                "No se pueden registrar pagos futuros."
            )

        return value

    # ========================================================
    # VALIDACIÓN GENERAL DEL PAGO
    # ========================================================

    def validate(self, attrs):

        instancia = self.instance

        # Evitar que el cliente utilice la lógica antigua.
        if (
            "novelty" in self.initial_data
            or "novelty_amount" in self.initial_data
        ):

            raise serializers.ValidationError(
                "Utiliza amount y novelty_reason para registrar "
                "las novedades del pago."
            )

        # ====================================================
        # CREACIÓN DE UN PAGO
        # ====================================================

        if instancia is None:

            egreso = attrs["egreso_fijo"]

            importe_esperado = egreso.quantity
            importe_real = attrs["amount"]

            motivo = attrs.get(
                "novelty_reason",
                ""
            )

        # ====================================================
        # ACTUALIZACIÓN DE UN PAGO
        # ====================================================

        else:

            egreso = attrs.get(
                "egreso_fijo",
                instancia.egreso_fijo
            )

            # Un pago no puede trasladarse a otro egreso.
            if egreso.id != instancia.egreso_fijo_id:

                raise serializers.ValidationError({
                    "egreso_fijo": (
                        "No se puede cambiar el egreso asociado "
                        "a un pago existente."
                    )
                })

            # Conservar el importe esperado original.
            importe_esperado = instancia.expected_amount

            importe_real = attrs.get(
                "amount",
                instancia.amount
            )

            motivo = attrs.get(
                "novelty_reason",
                instancia.novelty_reason
            )

        # Calcular la diferencia real del pago.
        diferencia = importe_real - importe_esperado

        # Obligar a registrar el motivo de la novedad.
        if diferencia != Decimal("0.00") and not motivo.strip():

            raise serializers.ValidationError({
                "novelty_reason": (
                    "Debes indicar el motivo de la diferencia."
                )
            })

        # Si no existe diferencia, no conservar una novedad.
        if diferencia == Decimal("0.00"):

            attrs["novelty_reason"] = ""

        return attrs


# ============================================================
# SERIALIZER: EGRESOS FIJOS
# ============================================================

class EgresosFijosSerializer(serializers.ModelSerializer):

    owner = serializers.ReadOnlyField(
        source="owner.email"
    )

    class Meta:

        model = EgresosFijos

        fields = [
            "id",
            "owner",
            "name",
            "reason",
            "quantity",
            "period",
        ]

    def validate_quantity(self, value):

        if value <= Decimal("0.00"):

            raise serializers.ValidationError(
                "El importe debe ser mayor que cero."
            )

        return value


# ============================================================
# SERIALIZER: EGRESOS EXTRAORDINARIOS
# ============================================================

class EgresosExtraSerializer(serializers.ModelSerializer):

    owner = serializers.ReadOnlyField(
        source="owner.email"
    )

    class Meta:

        model = EgresosExtra

        fields = [
            "id",
            "owner",
            "name",
            "reason",
            "quantity",
            "date",
        ]

    def validate_quantity(self, value):

        if value <= Decimal("0.00"):

            raise serializers.ValidationError(
                "El importe debe ser mayor que cero."
            )

        return value