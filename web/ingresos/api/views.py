from django.db import transaction
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend

from rest_framework.viewsets import ModelViewSet
from rest_framework.permissions import IsAuthenticated
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework import status
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from drf_spectacular.utils import (
    extend_schema,
    extend_schema_view,
    OpenApiResponse,
)

from ingresos.models import IngresosFijos, IngresosExtra

from ingresos.api.serializers import (
    IngresosFijosSerializer,
    IngresosExtraSerializer,
    IngresoPagoSerializer,
)

from cartera.models import MovimientoCartera

from cartera.services import (
    registrar_entrada,
    revertir_entrada,
    ajustar_entrada,
    validar_monto,
)

from cartera.exceptions import (
    ErrorCartera,
    SaldoInsuficiente,
    CarteraNoInicializada,
    ConflictoCartera,
)


# ============================================================
# CONFIGURACIÓN DE RESPUESTAS DE ERRORES FINANCIEROS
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
# VIEWSET: INGRESOS FIJOS
# ============================================================

@extend_schema_view(
    list=extend_schema(
        tags=["Ingresos"],
        summary="Listar ingresos fijos"
    ),
    create=extend_schema(
        tags=["Ingresos"],
        summary="Crear ingreso fijo"
    ),
    retrieve=extend_schema(
        tags=["Ingresos"],
        summary="Consultar ingreso fijo"
    ),
    update=extend_schema(
        tags=["Ingresos"],
        summary="Actualizar ingreso fijo"
    ),
    partial_update=extend_schema(
        tags=["Ingresos"],
        summary="Actualizar parcialmente ingreso fijo"
    ),
    destroy=extend_schema(
        tags=["Ingresos"],
        summary="Eliminar ingreso fijo"
    ),
)
class IngresosFijosApiViewSet(ModelViewSet):

    serializer_class = IngresosFijosSerializer
    permission_classes = [IsAuthenticated]

    filter_backends = [DjangoFilterBackend]

    filterset_fields = [
        "name",
        "quantity",
        "period"
    ]

    # ========================================================
    # CONSULTAR INGRESOS DEL USUARIO AUTENTICADO
    # ========================================================

    def get_queryset(self):

        user = getattr(
            self.request,
            "user",
            None
        )

        if not user or not user.is_authenticated:
            return IngresosFijos.objects.none()

        return IngresosFijos.objects.filter(
            owner=user
        ).order_by("-id")

    # ========================================================
    # OBTENER INGRESO PARA OPERACIONES FINANCIERAS
    # ========================================================

    def _obtener_ingreso_bloqueado(self, pk):

        ingreso = get_object_or_404(
            self.get_queryset().select_for_update(),
            pk=pk
        )

        self.check_object_permissions(
            self.request,
            ingreso
        )

        return ingreso

    # ========================================================
    # CREAR INGRESO FIJO
    # No modifica el saldo disponible.
    # ========================================================

    def perform_create(self, serializer):

        serializer.save(
            owner=self.request.user
        )

    # ========================================================
    # CONSULTAR Y REGISTRAR COBROS
    #
    # GET  /api/IngresosFijos/{id}/pagos/
    # POST /api/IngresosFijos/{id}/pagos/
    # ========================================================

    @extend_schema(
        methods=["GET"],
        tags=["Ingresos"],
        summary="Consultar cobros de un ingreso fijo",
        responses={
            200: IngresoPagoSerializer(many=True)
        }
    )
    @extend_schema(
        methods=["POST"],
        tags=["Ingresos"],
        summary="Registrar cobro de un ingreso fijo",
        request=IngresoPagoSerializer,
        responses={
            201: IngresoPagoSerializer,
            409: OpenApiResponse(
                description="Conflicto con el estado de la cartera"
            )
        }
    )
    @action(
        detail=True,
        methods=["get", "post"],
        url_path="pagos",
        serializer_class=IngresoPagoSerializer,
        pagination_class=None
    )
    def pagos(self, request, pk=None):

        # ====================================================
        # GET: CONSULTAR HISTORIAL DE COBROS
        # ====================================================

        if request.method in ("GET", "HEAD"):

            ingreso = self.get_object()

            pagos = ingreso.pagos.all().order_by(
                "-date",
                "-id"
            )

            serializer = self.get_serializer(
                pagos,
                many=True
            )

            return Response(
                serializer.data,
                status=status.HTTP_200_OK
            )

        # ====================================================
        # POST: REGISTRAR COBRO Y ACTUALIZAR CARTERA
        # ====================================================

        try:

            with transaction.atomic():

                # Obtener el ingreso fijo del usuario.
                ingreso = self._obtener_ingreso_bloqueado(pk)

                # Contexto necesario para el serializer.
                context = self.get_serializer_context()
                context["ingreso_fijo"] = ingreso

                serializer = self.get_serializer(
                    data=request.data,
                    context=context
                )

                serializer.is_valid(
                    raise_exception=True
                )

                # Guardar el importe real recibido y el
                # importe esperado como referencia histórica.
                pago = serializer.save(
                    ingreso_fijo=ingreso,
                    expected_amount=ingreso.quantity
                )

                # Registrar la entrada de dinero en la cartera.
                registrar_entrada(
                    usuario=request.user,
                    monto=pago.amount,
                    tipo=MovimientoCartera.TipoMovimiento.INGRESO,
                    descripcion=f"Cobro de {ingreso.name}",
                    referencia_tipo="ingresos.IngresoPago",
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
    # ELIMINAR UN COBRO Y REVERTIR SU EFECTO FINANCIERO
    #
    # DELETE /api/IngresosFijos/{id}/pagos/{pago_id}/
    # ========================================================

    @extend_schema(
        tags=["Ingresos"],
        summary="Eliminar cobro de un ingreso fijo",
        responses={
            204: OpenApiResponse(
                description="Cobro eliminado correctamente"
            ),
            404: OpenApiResponse(
                description="Ingreso o cobro no encontrado"
            ),
            409: OpenApiResponse(
                description="Conflicto al revertir el cobro"
            )
        }
    )
    @action(
        detail=True,
        methods=["delete"],
        url_path=r"pagos/(?P<pago_id>[0-9]+)",
        url_name="eliminar-pago"
    )
    def eliminar_pago(self, request, pk=None, pago_id=None):

        try:

            with transaction.atomic():

                # Obtener el ingreso fijo del usuario.
                ingreso = self._obtener_ingreso_bloqueado(pk)

                # Buscar exclusivamente el pago asociado
                # al ingreso fijo seleccionado.
                pago = get_object_or_404(
                    ingreso.pagos.select_for_update(),
                    pk=pago_id
                )

                # Revertir el movimiento original de la cartera.
                # Si el saldo es insuficiente, se genera un error
                # y la transacción completa se cancela.
                revertir_entrada(
                    usuario=request.user,
                    referencia_tipo="ingresos.IngresoPago",
                    referencia_id=pago.id,
                    descripcion=f"Eliminación de cobro de {ingreso.name}"
                )

                # Eliminar únicamente el pago seleccionado.
                # El ingreso fijo permanece en la base de datos.
                pago.delete()

        except ErrorCartera as error:

            return respuesta_error_cartera(error)

        return Response(
            status=status.HTTP_204_NO_CONTENT
        )

    # ========================================================
    # ELIMINAR INGRESO FIJO Y REVERTIR TODOS SUS COBROS
    #
    # DELETE /api/IngresosFijos/{id}/
    # ========================================================

    def destroy(self, request, *args, **kwargs):

        try:

            with transaction.atomic():

                # Obtener el ingreso fijo del usuario.
                ingreso = self._obtener_ingreso_bloqueado(
                    kwargs["pk"]
                )

                # Obtener todos los pagos asociados.
                pagos = ingreso.pagos.select_for_update().order_by(
                    "id"
                )

                # Revertir todos los cobros contabilizados.
                for pago in pagos:

                    revertir_entrada(
                        usuario=request.user,
                        referencia_tipo="ingresos.IngresoPago",
                        referencia_id=pago.id,
                        descripcion=(
                            f"Eliminación del ingreso fijo {ingreso.name}"
                        )
                    )

                # Eliminar el ingreso fijo y sus pagos asociados.
                ingreso.delete()

        except ErrorCartera as error:

            return respuesta_error_cartera(error)

        return Response(
            status=status.HTTP_204_NO_CONTENT
        )


# ============================================================
# VIEWSET: INGRESOS EXTRAORDINARIOS
# ============================================================

@extend_schema_view(
    list=extend_schema(
        tags=["Ingresos"],
        summary="Listar ingresos extraordinarios"
    ),
    create=extend_schema(
        tags=["Ingresos"],
        summary="Crear ingreso extraordinario"
    ),
    retrieve=extend_schema(
        tags=["Ingresos"],
        summary="Consultar ingreso extraordinario"
    ),
    update=extend_schema(
        tags=["Ingresos"],
        summary="Actualizar ingreso extraordinario"
    ),
    partial_update=extend_schema(
        tags=["Ingresos"],
        summary="Actualizar parcialmente ingreso extraordinario"
    ),
    destroy=extend_schema(
        tags=["Ingresos"],
        summary="Eliminar ingreso extraordinario"
    ),
)
class IngresosExtraApiViewSet(ModelViewSet):

    serializer_class = IngresosExtraSerializer
    permission_classes = [IsAuthenticated]

    filter_backends = [DjangoFilterBackend]

    filterset_fields = [
        "name",
        "quantity",
        "date"
    ]

    referencia_cartera = "ingresos.IngresosExtra"

    # ========================================================
    # CONSULTAR INGRESOS DEL USUARIO AUTENTICADO
    # ========================================================

    def get_queryset(self):

        user = getattr(
            self.request,
            "user",
            None
        )

        if not user or not user.is_authenticated:

            return IngresosExtra.objects.none()

        return IngresosExtra.objects.filter(
            owner=user
        ).order_by("-date", "-id")

    # ========================================================
    # OBTENER INGRESO PARA OPERACIONES FINANCIERAS
    # ========================================================

    def _obtener_ingreso_bloqueado(self, pk):

        ingreso = get_object_or_404(
            self.get_queryset().select_for_update(),
            pk=pk
        )

        self.check_object_permissions(
            self.request,
            ingreso
        )

        return ingreso

    # ========================================================
    # CREAR INGRESO EXTRAORDINARIO
    #
    # POST /api/IngresosExtra/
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

        # Registrar el ingreso extraordinario.
        ingreso = serializer.save(
            owner=self.request.user
        )

        # Sumar el importe recibido a la cartera.
        registrar_entrada(
            usuario=self.request.user,
            monto=ingreso.quantity,
            tipo=MovimientoCartera.TipoMovimiento.INGRESO,
            descripcion=f"Ingreso extraordinario: {ingreso.name}",
            referencia_tipo=self.referencia_cartera,
            referencia_id=ingreso.id,
            fecha_efectiva=ingreso.date
        )

    # ========================================================
    # ACTUALIZAR INGRESO EXTRAORDINARIO
    #
    # PUT   /api/IngresosExtra/{id}/
    # PATCH /api/IngresosExtra/{id}/
    # ========================================================

    def update(self, request, *args, **kwargs):

        try:

            with transaction.atomic():

                # Obtener el ingreso del usuario.
                ingreso = self._obtener_ingreso_bloqueado(
                    kwargs["pk"]
                )

                # Determinar si es una actualización parcial.
                parcial = kwargs.get("partial", False)

                serializer = self.get_serializer(
                    ingreso,
                    data=request.data,
                    partial=parcial
                )

                serializer.is_valid(
                    raise_exception=True
                )

                # Recuperar el nuevo importe.
                monto_nuevo = serializer.validated_data.get(
                    "quantity",
                    ingreso.quantity
                )

                monto_nuevo = validar_monto(monto_nuevo)

                # Recuperar la fecha.
                fecha_nueva = serializer.validated_data.get(
                    "date",
                    ingreso.date
                )

                # No permitir ingresos efectivos futuros.
                if fecha_nueva > timezone.localdate():

                    raise ValidationError({
                        "date": "La fecha no puede ser futura."
                    })

                # Comprobar si el ingreso está contabilizado.
                contabilizado = MovimientoCartera.objects.filter(
                    cartera__owner=request.user,
                    tipo=MovimientoCartera.TipoMovimiento.INGRESO,
                    referencia_tipo=self.referencia_cartera,
                    referencia_id=ingreso.id
                ).exists()

                # Proteger la fecha del movimiento financiero
                # original hasta implementar su corrección.
                if contabilizado and fecha_nueva != ingreso.date:

                    raise ValidationError({
                        "date": (
                            "No se puede modificar la fecha de "
                            "un ingreso ya contabilizado."
                        )
                    })

                # Si cambia el importe, ajustar únicamente
                # la diferencia correspondiente.
                if monto_nuevo != ingreso.quantity:

                    ajustar_entrada(
                        usuario=request.user,
                        referencia_tipo=self.referencia_cartera,
                        referencia_id=ingreso.id,
                        monto_nuevo=monto_nuevo,
                        descripcion=(
                            f"Actualización de ingreso: {ingreso.name}"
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
    # ELIMINAR INGRESO EXTRAORDINARIO
    #
    # DELETE /api/IngresosExtra/{id}/
    # ========================================================

    def destroy(self, request, *args, **kwargs):

        try:

            with transaction.atomic():

                # Obtener únicamente el ingreso del usuario.
                ingreso = self._obtener_ingreso_bloqueado(
                    kwargs["pk"]
                )

                # Revertir el importe vigente del ingreso.
                revertir_entrada(
                    usuario=request.user,
                    referencia_tipo=self.referencia_cartera,
                    referencia_id=ingreso.id,
                    descripcion=(
                        f"Eliminación de ingreso: {ingreso.name}"
                    )
                )

                # Eliminar el registro.
                ingreso.delete()

        except ErrorCartera as error:

            return respuesta_error_cartera(error)

        return Response(
            status=status.HTTP_204_NO_CONTENT
        )