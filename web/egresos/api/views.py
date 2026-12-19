from django.db import transaction
from django.shortcuts import get_object_or_404

from django_filters.rest_framework import DjangoFilterBackend
from django.utils import timezone
from rest_framework.viewsets import ModelViewSet
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework import status

from drf_spectacular.utils import (
    extend_schema,
    extend_schema_view,
    OpenApiResponse,
)

from egresos.models import (
    EgresosFijos,
    EgresosExtra,
    EgresoPago,
)

from egresos.api.serializers import (
    EgresosFijosSerializer,
    EgresosExtraSerializer,
    EgresoPagoSerializer,
)

from cartera.models import MovimientoCartera

from cartera.services import (
    registrar_salida,
    ajustar_salida,
    revertir_salida,
    validar_monto,
)

from cartera.exceptions import (
    ErrorCartera,
    SaldoInsuficiente,
    CarteraNoInicializada,
    ConflictoCartera,
)


# ============================================================
# RESPUESTAS DE ERRORES FINANCIEROS
# ============================================================

def respuesta_error_cartera(error):

    if isinstance(
        error,
        (
            SaldoInsuficiente,
            CarteraNoInicializada,
            ConflictoCartera
        )
    ):

        codigo = status.HTTP_409_CONFLICT

    else:

        codigo = status.HTTP_400_BAD_REQUEST

    return Response(
        {"detail": str(error)},
        status=codigo
    )


# ============================================================
# VIEWSET: EGRESOS FIJOS
# ============================================================

@extend_schema_view(
    list=extend_schema(
        tags=["Egresos"],
        summary="Listar egresos fijos"
    ),
    create=extend_schema(
        tags=["Egresos"],
        summary="Crear egreso fijo"
    ),
    retrieve=extend_schema(
        tags=["Egresos"],
        summary="Consultar egreso fijo"
    ),
    update=extend_schema(
        tags=["Egresos"],
        summary="Actualizar egreso fijo"
    ),
    partial_update=extend_schema(
        tags=["Egresos"],
        summary="Actualizar parcialmente egreso fijo"
    ),
    destroy=extend_schema(
        tags=["Egresos"],
        summary="Eliminar egreso fijo"
    ),
)
class EgresosFijosApiViewSet(ModelViewSet):

    serializer_class = EgresosFijosSerializer
    permission_classes = [IsAuthenticated]

    filter_backends = [DjangoFilterBackend]

    filterset_fields = [
        "name",
        "quantity",
        "period"
    ]

    # ========================================================
    # CONSULTAR EGRESOS DEL USUARIO AUTENTICADO
    # ========================================================

    def get_queryset(self):

        user = getattr(
            self.request,
            "user",
            None
        )

        if not user or not user.is_authenticated:

            return EgresosFijos.objects.none()

        return EgresosFijos.objects.filter(
            owner=user
        ).order_by("-id")

    # ========================================================
    # CREAR EGRESO FIJO
    # No modifica el saldo disponible.
    # ========================================================

    def perform_create(self, serializer):

        serializer.save(
            owner=self.request.user
        )

    # ========================================================
    # ELIMINAR EGRESO FIJO Y REVERTIR SUS PAGOS
    # ========================================================

    def destroy(self, request, *args, **kwargs):

        try:

            with transaction.atomic():

                # Obtener exclusivamente el egreso del usuario.
                egreso = get_object_or_404(
                    self.get_queryset().select_for_update(),
                    pk=kwargs["pk"]
                )

                self.check_object_permissions(
                    request,
                    egreso
                )

                # Obtener todos los pagos asociados.
                pagos = egreso.pagos.select_for_update().order_by(
                    "id"
                )

                # Revertir todos los pagos contabilizados.
                for pago in pagos:

                    revertir_salida(
                        usuario=request.user,
                        referencia_tipo="egresos.EgresoPago",
                        referencia_id=pago.id,
                        descripcion=(
                            f"Eliminación de egreso fijo: "
                            f"{egreso.name}"
                        )
                    )

                # Eliminar el egreso y sus pagos asociados.
                egreso.delete()

        except ErrorCartera as error:

            return respuesta_error_cartera(error)

        return Response(
            status=status.HTTP_204_NO_CONTENT
        )


# ============================================================
# VIEWSET: EGRESOS EXTRAORDINARIOS
# ============================================================

@extend_schema_view(
    list=extend_schema(
        tags=["Egresos"],
        summary="Listar egresos extraordinarios"
    ),
    create=extend_schema(
        tags=["Egresos"],
        summary="Crear egreso extraordinario",
        responses={
            201: EgresosExtraSerializer,
            409: OpenApiResponse(
                description="Saldo insuficiente o conflicto de cartera"
            )
        }
    ),
    retrieve=extend_schema(
        tags=["Egresos"],
        summary="Consultar egreso extraordinario"
    ),
    update=extend_schema(
        tags=["Egresos"],
        summary="Actualizar egreso extraordinario"
    ),
    partial_update=extend_schema(
        tags=["Egresos"],
        summary="Actualizar parcialmente egreso extraordinario"
    ),
    destroy=extend_schema(
        tags=["Egresos"],
        summary="Eliminar egreso extraordinario"
    ),
)
class EgresosExtraApiViewSet(ModelViewSet):

    serializer_class = EgresosExtraSerializer
    permission_classes = [IsAuthenticated]

    filter_backends = [DjangoFilterBackend]

    filterset_fields = [
        "name",
        "quantity",
        "date"
    ]

    referencia_cartera = "egresos.EgresosExtra"

    # ========================================================
    # CONSULTAR EGRESOS DEL USUARIO AUTENTICADO
    # ========================================================

    def get_queryset(self):

        user = getattr(
            self.request,
            "user",
            None
        )

        if not user or not user.is_authenticated:

            return EgresosExtra.objects.none()

        return EgresosExtra.objects.filter(
            owner=user
        ).order_by("-date", "-id")

    # ========================================================
    # OBTENER EGRESO PARA OPERACIONES FINANCIERAS
    # ========================================================

    def _obtener_egreso_bloqueado(self, pk):

        egreso = get_object_or_404(
            self.get_queryset().select_for_update(),
            pk=pk
        )

        self.check_object_permissions(
            self.request,
            egreso
        )

        return egreso

    # ========================================================
    # CREAR EGRESO EXTRAORDINARIO
    #
    # POST /api/EgresosExtra/
    # ========================================================

    def create(self, request, *args, **kwargs):

        try:

            with transaction.atomic():

                return super().create(
                    request,
                    *args,
                    **kwargs
                )

        except ErrorCartera as error:

            return respuesta_error_cartera(error)

    def perform_create(self, serializer):

        # Crear el egreso del usuario autenticado.
        egreso = serializer.save(
            owner=self.request.user
        )

        # Descontar su importe de la cartera.
        #
        # Si no existe saldo suficiente, la transacción
        # cancela también la creación del egreso.
        registrar_salida(
            usuario=self.request.user,
            monto=egreso.quantity,
            tipo=MovimientoCartera.TipoMovimiento.EGRESO,
            descripcion=f"Egreso extraordinario: {egreso.name}",
            referencia_tipo=self.referencia_cartera,
            referencia_id=egreso.id,
            fecha_efectiva=egreso.date
        )

    # ========================================================
    # MODIFICAR EGRESO EXTRAORDINARIO
    #
    # PUT   /api/EgresosExtra/{id}/
    # PATCH /api/EgresosExtra/{id}/
    # ========================================================

    def update(self, request, *args, **kwargs):

        try:

            with transaction.atomic():

                # Obtener exclusivamente el egreso del usuario.
                egreso = self._obtener_egreso_bloqueado(
                    kwargs["pk"]
                )

                # Determinar si es una actualización parcial.
                parcial = kwargs.get("partial", False)

                serializer = self.get_serializer(
                    egreso,
                    data=request.data,
                    partial=parcial
                )

                serializer.is_valid(
                    raise_exception=True
                )

                # Recuperar el nuevo importe.
                monto_nuevo = serializer.validated_data.get(
                    "quantity",
                    egreso.quantity
                )

                monto_nuevo = validar_monto(monto_nuevo)

                # Recuperar la fecha.
                fecha_nueva = serializer.validated_data.get(
                    "date",
                    egreso.date
                )

                # No permitir egresos efectivos futuros.
                if fecha_nueva > timezone.localdate():

                    raise ValidationError({
                        "date": "La fecha no puede ser futura."
                    })

                # Comprobar si el egreso está contabilizado.
                contabilizado = MovimientoCartera.objects.filter(
                    cartera__owner=request.user,
                    tipo=MovimientoCartera.TipoMovimiento.EGRESO,
                    referencia_tipo=self.referencia_cartera,
                    referencia_id=egreso.id
                ).exists()

                # Proteger la fecha del movimiento original.
                if contabilizado and fecha_nueva != egreso.date:

                    raise ValidationError({
                        "date": (
                            "No se puede modificar la fecha de "
                            "un egreso ya contabilizado."
                        )
                    })

                # Si cambia el importe, ajustar únicamente
                # la diferencia correspondiente.
                if monto_nuevo != egreso.quantity:

                    ajustar_salida(
                        usuario=request.user,
                        referencia_tipo=self.referencia_cartera,
                        referencia_id=egreso.id,
                        monto_nuevo=monto_nuevo,
                        descripcion=(
                            f"Actualización de egreso: "
                            f"{egreso.name}"
                        )
                    )

                # Guardar los cambios después del ajuste.
                serializer.save(
                    owner=request.user
                )

                resultado = serializer.data

        except ErrorCartera as error:

            return respuesta_error_cartera(error)

        return Response(
            resultado,
            status=status.HTTP_200_OK
        )

    # ========================================================
    # ELIMINAR EGRESO EXTRAORDINARIO
    #
    # DELETE /api/EgresosExtra/{id}/
    # ========================================================

    def destroy(self, request, *args, **kwargs):

        try:

            with transaction.atomic():

                egreso = self._obtener_egreso_bloqueado(
                    kwargs["pk"]
                )

                # Devolver a la cartera el importe vigente.
                revertir_salida(
                    usuario=request.user,
                    referencia_tipo=self.referencia_cartera,
                    referencia_id=egreso.id,
                    descripcion=(
                        f"Eliminación de egreso: {egreso.name}"
                    )
                )

                # Eliminar el registro.
                egreso.delete()

        except ErrorCartera as error:

            return respuesta_error_cartera(error)

        return Response(
            status=status.HTTP_204_NO_CONTENT
        )


# ============================================================
# VIEWSET: PAGOS DE EGRESOS FIJOS
# ============================================================

@extend_schema_view(
    list=extend_schema(
        tags=["Egresos"],
        summary="Listar pagos de egresos fijos"
    ),
    create=extend_schema(
        tags=["Egresos"],
        summary="Registrar pago de egreso fijo",
        responses={
            201: EgresoPagoSerializer,
            409: OpenApiResponse(
                description="Saldo insuficiente o conflicto de cartera"
            )
        }
    ),
    retrieve=extend_schema(
        tags=["Egresos"],
        summary="Consultar pago de egreso fijo"
    ),
    update=extend_schema(
        tags=["Egresos"],
        summary="Actualizar pago de egreso fijo"
    ),
    partial_update=extend_schema(
        tags=["Egresos"],
        summary="Actualizar parcialmente pago de egreso fijo"
    ),
    destroy=extend_schema(
        tags=["Egresos"],
        summary="Eliminar pago de egreso fijo"
    ),
)
class EgresoPagoApiViewSet(ModelViewSet):

    serializer_class = EgresoPagoSerializer
    permission_classes = [IsAuthenticated]

    filter_backends = [DjangoFilterBackend]

    filterset_fields = [
        "egreso_fijo",
        "date"
    ]

    referencia_cartera = "egresos.EgresoPago"

    # ========================================================
    # CONSULTAR PAGOS DEL USUARIO AUTENTICADO
    # ========================================================

    def get_queryset(self):

        user = getattr(
            self.request,
            "user",
            None
        )

        if not user or not user.is_authenticated:

            return EgresoPago.objects.none()

        return EgresoPago.objects.filter(
            egreso_fijo__owner=user
        ).order_by("-date", "-id")

    # ========================================================
    # OBTENER PAGO PARA OPERACIONES FINANCIERAS
    # ========================================================

    def _obtener_pago_bloqueado(self, pk):

        # Identificar el egreso fijo relacionado.
        datos_pago = get_object_or_404(
            self.get_queryset().values("egreso_fijo_id"),
            pk=pk
        )

        # Bloquear primero el egreso fijo.
        egreso = get_object_or_404(
            EgresosFijos.objects.select_for_update(),
            pk=datos_pago["egreso_fijo_id"],
            owner=self.request.user
        )

        # Bloquear después el pago asociado.
        pago = get_object_or_404(
            EgresoPago.objects.select_for_update(),
            pk=pk,
            egreso_fijo=egreso
        )

        self.check_object_permissions(
            self.request,
            pago
        )

        return pago

    # ========================================================
    # REGISTRAR PAGO Y DESCONTAR DINERO
    #
    # POST /api/EgresoPago/
    # ========================================================

    def create(self, request, *args, **kwargs):

        try:

            with transaction.atomic():

                serializer = self.get_serializer(
                    data=request.data
                )

                serializer.is_valid(
                    raise_exception=True
                )

                # El serializer ya validó el propietario.
                egreso_validado = serializer.validated_data[
                    "egreso_fijo"
                ]

                # Obtener y bloquear el egreso fijo.
                egreso = get_object_or_404(
                    EgresosFijos.objects.select_for_update(),
                    pk=egreso_validado.pk,
                    owner=request.user
                )

                # Evitar utilizar un importe esperado que
                # haya cambiado durante la operación.
                if egreso.quantity != egreso_validado.quantity:

                    raise ConflictoCartera(
                        "El importe esperado ha cambiado. "
                        "Intenta nuevamente."
                    )

                # Guardar el pago y su importe esperado.
                pago = serializer.save(
                    egreso_fijo=egreso,
                    expected_amount=egreso.quantity
                )

                # Descontar el importe real pagado.
                # Si el saldo es insuficiente, se cancela
                # también la creación del pago.
                registrar_salida(
                    usuario=request.user,
                    monto=pago.amount,
                    tipo=MovimientoCartera.TipoMovimiento.EGRESO,
                    descripcion=f"Pago de {egreso.name}",
                    referencia_tipo=self.referencia_cartera,
                    referencia_id=pago.id,
                    fecha_efectiva=pago.date
                )

                resultado = serializer.data

        except ErrorCartera as error:

            return respuesta_error_cartera(error)

        return Response(
            resultado,
            status=status.HTTP_201_CREATED
        )

    # ========================================================
    # MODIFICAR PAGO Y AJUSTAR SALDO
    #
    # PUT   /api/EgresoPago/{id}/
    # PATCH /api/EgresoPago/{id}/
    # ========================================================

    def update(self, request, *args, **kwargs):

        try:

            with transaction.atomic():

                pago = self._obtener_pago_bloqueado(
                    kwargs["pk"]
                )

                parcial = kwargs.get("partial", False)

                serializer = self.get_serializer(
                    pago,
                    data=request.data,
                    partial=parcial
                )

                serializer.is_valid(
                    raise_exception=True
                )

                monto_nuevo = serializer.validated_data.get(
                    "amount",
                    pago.amount
                )

                fecha_nueva = serializer.validated_data.get(
                    "date",
                    pago.date
                )

                # Comprobar si existe un movimiento original.
                contabilizado = MovimientoCartera.objects.filter(
                    cartera__owner=request.user,
                    tipo=MovimientoCartera.TipoMovimiento.EGRESO,
                    referencia_tipo=self.referencia_cartera,
                    referencia_id=pago.id
                ).exists()

                # Proteger la fecha del movimiento original.
                if contabilizado and fecha_nueva != pago.date:

                    raise ValidationError({
                        "date": (
                            "No se puede modificar la fecha de "
                            "un pago ya contabilizado."
                        )
                    })

                # Ajustar exclusivamente la diferencia.
                if monto_nuevo != pago.amount:

                    ajustar_salida(
                        usuario=request.user,
                        referencia_tipo=self.referencia_cartera,
                        referencia_id=pago.id,
                        monto_nuevo=monto_nuevo,
                        descripcion=(
                            f"Actualización de pago: "
                            f"{pago.egreso_fijo.name}"
                        )
                    )

                # Guardar los cambios después del ajuste.
                serializer.save()

                resultado = serializer.data

        except ErrorCartera as error:

            return respuesta_error_cartera(error)

        return Response(
            resultado,
            status=status.HTTP_200_OK
        )

    # ========================================================
    # ELIMINAR PAGO Y DEVOLVER SU IMPORTE
    #
    # DELETE /api/EgresoPago/{id}/
    # ========================================================

    def destroy(self, request, *args, **kwargs):

        try:

            with transaction.atomic():

                pago = self._obtener_pago_bloqueado(
                    kwargs["pk"]
                )

                # Devolver el importe vigente del pago.
                revertir_salida(
                    usuario=request.user,
                    referencia_tipo=self.referencia_cartera,
                    referencia_id=pago.id,
                    descripcion=(
                        f"Eliminación de pago: "
                        f"{pago.egreso_fijo.name}"
                    )
                )

                # Eliminar únicamente el pago.
                pago.delete()

        except ErrorCartera as error:

            return respuesta_error_cartera(error)

        return Response(
            status=status.HTTP_204_NO_CONTENT
        )
