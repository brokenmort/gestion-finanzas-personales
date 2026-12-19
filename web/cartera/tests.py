from django.test import TestCase

# Create your tests here.

from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.contrib.auth import get_user_model

from cartera.models import Cartera, MovimientoCartera

from cartera.services import (
    obtener_cartera,
    inicializar_cartera,
    registrar_entrada,
    registrar_salida,
)

from cartera.exceptions import (
    SaldoInsuficiente,
    MontoInvalido,
    CarteraYaInicializada,
    CarteraNoInicializada,
)


class CarteraServiceTest(TestCase):

    def setUp(self):

        User = get_user_model()

        self.usuario = User.objects.create_user(
            email="cartera-test@example.com",
            password="Prueba12345!"
        )

    # PRUEBA 1: Crear una única cartera.
    def test_crear_cartera(self):

        cartera1 = obtener_cartera(self.usuario)
        cartera2 = obtener_cartera(self.usuario)

        self.assertEqual(cartera1.pk, cartera2.pk)
        self.assertEqual(
            cartera1.saldo_disponible,
            Decimal("0.00")
        )

    # PRUEBA 2: Configurar un saldo inicial.
    def test_inicializar_cartera(self):

        cartera = inicializar_cartera(
            self.usuario,
            "500.00"
        )

        self.assertTrue(cartera.inicializada)

        self.assertEqual(
            cartera.saldo_disponible,
            Decimal("500.00")
        )

        self.assertEqual(cartera.movimientos.count(), 1)

    # PRUEBA 3: Inicializar con cero euros.
    def test_inicializar_en_cero(self):

        cartera = inicializar_cartera(
            self.usuario,
            "0.00"
        )

        self.assertTrue(cartera.inicializada)
        self.assertEqual(cartera.movimientos.count(), 0)

    # PRUEBA 4: Impedir inicializar dos veces.
    def test_no_inicializar_dos_veces(self):

        inicializar_cartera(self.usuario, "500.00")

        with self.assertRaises(CarteraYaInicializada):
            inicializar_cartera(self.usuario, "1000.00")

    # PRUEBA 5: Registrar entradas y salidas.
    def test_entrada_y_salida(self):

        inicializar_cartera(self.usuario, "500.00")

        registrar_entrada(
            usuario=self.usuario,
            monto="200.00",
            tipo=MovimientoCartera.TipoMovimiento.INGRESO
        )

        registrar_salida(
            usuario=self.usuario,
            monto="100.00",
            tipo=MovimientoCartera.TipoMovimiento.EGRESO
        )

        cartera = obtener_cartera(self.usuario)

        self.assertEqual(
            cartera.saldo_disponible,
            Decimal("600.00")
        )

        self.assertEqual(cartera.movimientos.count(), 3)

    # PRUEBA 6: Impedir pagos sin saldo suficiente.
    def test_saldo_insuficiente(self):

        inicializar_cartera(self.usuario, "500.00")

        with self.assertRaises(SaldoInsuficiente):

            registrar_salida(
                usuario=self.usuario,
                monto="600.00",
                tipo=MovimientoCartera.TipoMovimiento.EGRESO
            )

        cartera = obtener_cartera(self.usuario)

        self.assertEqual(
            cartera.saldo_disponible,
            Decimal("500.00")
        )

        self.assertEqual(cartera.movimientos.count(), 1)

    # PRUEBA 7: Impedir montos inválidos.
    def test_montos_invalidos(self):

        inicializar_cartera(self.usuario, "500.00")

        for monto in ["-50", "0", "10.999", "NaN"]:

            with self.subTest(monto=monto):

                with self.assertRaises(MontoInvalido):

                    registrar_entrada(
                        usuario=self.usuario,
                        monto=monto,
                        tipo=MovimientoCartera.TipoMovimiento.INGRESO
                    )

    # PRUEBA 8: Impedir operar sin inicializar.
    def test_cartera_no_inicializada(self):

        with self.assertRaises(CarteraNoInicializada):

            registrar_entrada(
                usuario=self.usuario,
                monto="100.00",
                tipo=MovimientoCartera.TipoMovimiento.INGRESO
            )

    # PRUEBA 9: Revertir el saldo si falla el historial.
    def test_integridad_transaccion(self):

        inicializar_cartera(self.usuario, "500.00")

        with patch(
            "cartera.services.MovimientoCartera.objects.create",
            side_effect=RuntimeError("Error simulado")
        ):

            with self.assertRaises(RuntimeError):

                registrar_salida(
                    usuario=self.usuario,
                    monto="100.00",
                    tipo=MovimientoCartera.TipoMovimiento.EGRESO
                )

        cartera = obtener_cartera(self.usuario)

        self.assertEqual(
            cartera.saldo_disponible,
            Decimal("500.00")
        )

        self.assertEqual(cartera.movimientos.count(), 1)
