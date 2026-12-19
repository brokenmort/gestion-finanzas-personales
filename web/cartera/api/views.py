
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.pagination import PageNumberPagination

from drf_spectacular.utils import extend_schema

from cartera.models import Cartera, MovimientoCartera

from cartera.api.serializers import (
    CarteraSerializer,
    SaldoInicialSerializer,
    MovimientoCarteraSerializer,
)

from cartera.services import inicializar_cartera

from cartera.exceptions import (
    ErrorCartera,
    CarteraYaInicializada,
    ConflictoCartera,
)


# ==================================================
# CONSULTAR CARTERA
# GET /api/cartera/
# ==================================================

class CarteraAPIView(APIView):

    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Cartera"],
        summary="Consultar saldo disponible",
        responses={200: CarteraSerializer}
    )
    def get(self, request):

        # Buscar únicamente la cartera del usuario autenticado.
        cartera = Cartera.objects.filter(
            owner=request.user
        ).first()

        # Si todavía no existe, devolver su estado inicial
        # sin crear registros mediante una petición GET.
        if cartera is None:
            cartera = Cartera(owner=request.user)

        serializer = CarteraSerializer(cartera)

        return Response(
            serializer.data,
            status=status.HTTP_200_OK
        )


# ==================================================
# CONFIGURAR SALDO INICIAL
# POST /api/cartera/saldo-inicial/
# ==================================================

class SaldoInicialAPIView(APIView):

    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Cartera"],
        summary="Configurar saldo inicial",
        request=SaldoInicialSerializer,
        responses={201: CarteraSerializer}
    )
    def post(self, request):

        serializer = SaldoInicialSerializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)

        monto = serializer.validated_data["monto"]

        try:

            cartera = inicializar_cartera(
                usuario=request.user,
                monto=monto
            )

        except (CarteraYaInicializada, ConflictoCartera) as error:

            return Response(
                {"detail": str(error)},
                status=status.HTTP_409_CONFLICT
            )

        except ErrorCartera as error:

            return Response(
                {"detail": str(error)},
                status=status.HTTP_400_BAD_REQUEST
            )

        return Response(
            CarteraSerializer(cartera).data,
            status=status.HTTP_201_CREATED
        )


# ==================================================
# PAGINACIÓN DE MOVIMIENTOS
# ==================================================

class MovimientoCarteraPagination(PageNumberPagination):

    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 100


# ==================================================
# CONSULTAR HISTORIAL FINANCIERO
# GET /api/cartera/movimientos/
# ==================================================

class MovimientoCarteraAPIView(ListAPIView):

    serializer_class = MovimientoCarteraSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = MovimientoCarteraPagination

    def get_queryset(self):

        # Evitar consultas durante la generación del esquema.
        if getattr(self, "swagger_fake_view", False):
            return MovimientoCartera.objects.none()

        # Devolver exclusivamente los movimientos del usuario.
        return MovimientoCartera.objects.filter(
            cartera__owner=self.request.user
        ).order_by("-fecha_creacion", "-id")

    @extend_schema(
        tags=["Cartera"],
        summary="Consultar historial de movimientos"
    )
    def get(self, request, *args, **kwargs):

        return super().get(request, *args, **kwargs)
