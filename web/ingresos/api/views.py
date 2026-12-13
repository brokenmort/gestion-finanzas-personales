from rest_framework.viewsets import ModelViewSet
from rest_framework.permissions import IsAuthenticated
from django_filters.rest_framework import DjangoFilterBackend
from django.utils.decorators import method_decorator
from drf_yasg.utils import swagger_auto_schema
from drf_yasg import openapi
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework import status
from django.shortcuts import get_object_or_404

from ingresos.models import IngresosFijos, IngresosExtra, IngresoPago
from ingresos.api.serializers import (
    IngresosFijosSerializer,
    IngresosExtraSerializer,
    IngresoPagoSerializer,
)

# ============================================================
# VIEWSET: Ingresos Fijos
# ============================================================
# CRUD completo sobre IngresosFijos.
# Incluye endpoints adicionales para consultar, registrar
# y eliminar pagos asociados a un ingreso fijo.

@method_decorator(
    name="list",
    decorator=swagger_auto_schema(
        tags=["Ingresos"],
        operation_summary="Listar ingresos fijos",
        responses={200: IngresosFijosSerializer(many=True)},
    ),
)
@method_decorator(
    name="create",
    decorator=swagger_auto_schema(
        tags=["Ingresos"],
        operation_summary="Crear ingreso fijo",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            required=["name", "reason", "quantity", "period"],
            properties={
                "name": openapi.Schema(
                    type=openapi.TYPE_STRING,
                    example="Salario"
                ),
                "reason": openapi.Schema(
                    type=openapi.TYPE_STRING,
                    example="Pago mensual"
                ),
                "quantity": openapi.Schema(
                    type=openapi.TYPE_STRING,
                    example="1000.00"
                ),
                "period": openapi.Schema(
                    type=openapi.TYPE_STRING,
                    example="Mensual"
                ),
            },
        ),
    ),
)
class IngresosFijosApiViewSet(ModelViewSet):

    # Serializer utilizado para los ingresos fijos.
    serializer_class = IngresosFijosSerializer

    # Solo permite el acceso a usuarios autenticados.
    permission_classes = [IsAuthenticated]

    # Habilita el filtrado de registros.
    filter_backends = [DjangoFilterBackend]

    # Campos disponibles para realizar filtros.
    filterset_fields = ["name", "quantity", "period"]

    # ========================================================
    # QUERYSET: INGRESOS DEL USUARIO AUTENTICADO
    # ========================================================

    def get_queryset(self):

        # Obtiene el usuario que realiza la petición.
        user = getattr(self.request, "user", None)

        # Si no existe un usuario autenticado,
        # devuelve un queryset vacío.
        if not user or not user.is_authenticated:
            return IngresosFijos.objects.none()

        # Retorna exclusivamente los ingresos del usuario,
        # ordenados del más reciente al más antiguo por ID.
        return IngresosFijos.objects.filter(
            owner=user
        ).order_by("-id")

    # ========================================================
    # CREACIÓN DE UN INGRESO FIJO
    # ========================================================

    def perform_create(self, serializer):

        # Asigna automáticamente el usuario autenticado
        # como propietario del nuevo ingreso fijo.
        serializer.save(owner=self.request.user)

    # ========================================================
    # ENDPOINT EXTRA: CONSULTAR Y REGISTRAR PAGOS
    # GET  /api/IngresosFijos/{id}/pagos/
    # POST /api/IngresosFijos/{id}/pagos/
    # ========================================================

    @action(
        detail=True,
        methods=["get", "post"],
        url_path="pagos"
    )
    def pagos(self, request, pk=None):

        # Obtiene el ingreso fijo solicitado,
        # respetando el queryset del usuario autenticado.
        ingreso = self.get_object()

        # ----------------------------------------------------
        # GET: Consultar todos los pagos del ingreso fijo
        # ----------------------------------------------------

        if request.method == "GET":

            # Obtiene todos los pagos asociados al ingreso,
            # ordenados por fecha descendente.
            pagos = ingreso.pagos.all().order_by("-date")

            # Convierte los registros de la base de datos
            # en datos serializables.
            serializer = IngresoPagoSerializer(
                pagos,
                many=True
            )

            # Devuelve los pagos en formato JSON.
            return Response(serializer.data)

        # ----------------------------------------------------
        # POST: Registrar un nuevo pago
        # ----------------------------------------------------

        if request.method == "POST":

            # Recibe los datos enviados desde el frontend.
            serializer = IngresoPagoSerializer(
                data=request.data
            )

            # Valida los datos recibidos.
            if serializer.is_valid():

                # Guarda el pago y lo asocia al ingreso fijo.
                serializer.save(ingreso_fijo=ingreso)

                # Devuelve HTTP 201: registro creado.
                return Response(
                    serializer.data,
                    status=status.HTTP_201_CREATED
                )

            # Si existen errores de validación,
            # devuelve HTTP 400 con sus detalles.
            return Response(
                serializer.errors,
                status=status.HTTP_400_BAD_REQUEST
            )

    # ========================================================
    # ENDPOINT EXTRA: ELIMINAR UN PAGO
    # DELETE /api/IngresosFijos/{id}/pagos/{pago_id}/
    # ========================================================

    # Configuración de la documentación en Swagger.
    @swagger_auto_schema(
        method="delete",
        tags=["Ingresos"],
        operation_summary="Eliminar pago de un ingreso fijo",
        operation_description=(
            "Elimina un pago específico asociado a un ingreso "
            "fijo del usuario autenticado."
        ),
        responses={
            204: "Pago eliminado correctamente",
            404: "Ingreso fijo o pago no encontrado",
        },
    )

    # Genera un endpoint personalizado para eliminar pagos.
    @action(
        detail=True,
        methods=["delete"],
        url_path=r"pagos/(?P<pago_id>[0-9]+)",
        url_name="eliminar-pago"
    )
    def eliminar_pago(self, request, pk=None, pago_id=None):

        # Obtiene el ingreso fijo correspondiente.
        # Garantiza que pertenezca al usuario autenticado.
        ingreso = self.get_object()

        # Busca el pago exclusivamente entre los pagos
        # relacionados con el ingreso fijo seleccionado.
        #
        # Si el pago no existe o pertenece a otro ingreso,
        # devuelve automáticamente un error HTTP 404.
        pago = get_object_or_404(
            ingreso.pagos.all(),
            pk=pago_id
        )

        # Elimina únicamente el pago seleccionado.
        # El ingreso fijo permanece en la base de datos.
        pago.delete()

        # Devuelve HTTP 204: eliminación satisfactoria
        # sin contenido en la respuesta.
        return Response(
            status=status.HTTP_204_NO_CONTENT
        )
        


# ============================================================
# VIEWSET: Ingresos Extra
# ============================================================
# CRUD completo sobre IngresosExtra
@method_decorator(
    name="list",
    decorator=swagger_auto_schema(
        tags=["Ingresos"],
        operation_summary="Listar ingresos extra",
        responses={200: IngresosExtraSerializer(many=True)},
    ),
)
@method_decorator(
    name="create",
    decorator=swagger_auto_schema(
        tags=["Ingresos"],
        operation_summary="Crear ingreso extra",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            required=["name", "reason", "quantity", "date"],
            properties={
                "name": openapi.Schema(type=openapi.TYPE_STRING, example="Freelance"),
                "reason": openapi.Schema(type=openapi.TYPE_STRING, example="Proyecto web"),
                "quantity": openapi.Schema(type=openapi.TYPE_STRING, example="250.50"),
                "date": openapi.Schema(type=openapi.TYPE_STRING, example="2025-08-28"),
            },
        ),
    ),
)
class IngresosExtraApiViewSet(ModelViewSet):
    serializer_class = IngresosExtraSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["name", "quantity", "date"]

    def get_queryset(self):
        # Retorna solo ingresos extra del usuario autenticado
        user = getattr(self.request, "user", None)
        if not user or not user.is_authenticated:
            return IngresosExtra.objects.none()
        return IngresosExtra.objects.filter(owner=user).order_by("-date", "-id")

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)
