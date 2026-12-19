from django.urls import path

from cartera.api.views import (
    CarteraAPIView,
    SaldoInicialAPIView,
    MovimientoCarteraAPIView,
)


urlpatterns = [

    path(
        "cartera/",
        CarteraAPIView.as_view(),
        name="cartera"
    ),

    path(
        "cartera/saldo-inicial/",
        SaldoInicialAPIView.as_view(),
        name="cartera-saldo-inicial"
    ),

    path(
        "cartera/movimientos/",
        MovimientoCarteraAPIView.as_view(),
        name="cartera-movimientos"
    ),

]