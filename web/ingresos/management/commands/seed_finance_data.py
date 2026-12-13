from ast import In
import random
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from faker import Faker

from ingresos.models import IngresosFijos, IngresosExtra, IngresoPago
from egresos.models import EgresosFijos, EgresosExtra, EgresoPago


fake = Faker("es_ES")
User = get_user_model()

INGRESOS_NOMBRES = [
    "Salario",
    "Trabajo freelance",
    "Comisión",
    "Arriendo recibido",
    "Pago quincenal",
]

INGRESOS_RAZONES = [
    "Pago por servicios",
    "Ingreso recurrente",
    "Trabajo adicional",
    "Pago de cliente fijo",
]

EGRESOS_FIJOS_NOMBRES = [
    "Arriendo",
    "Energía",
    "Internet",
    "Agua",
    "Transporte",
    "Suscripción",
]

EGRESOS_EXTRA_NOMBRES = [
    "Ropa",
    "Tenis",
    "Mercado",
    "Farmacia",
    "Restaurante",
    "Reparación",
    "Trámite",
]

PERIODOS = ["diario", "semanal", "quincenal", "mensual"]


class Command(BaseCommand):
    help = "Puebla la base de datos con datos falsos financieros"

    def add_arguments(self, parser):
        parser.add_argument(
            "--email",
            type=str,
            required=True,
            help="Email del usuario propietario de los datos"
        )
        parser.add_argument(
            "--ingresos",
            type=int,
            default=10,
            help="Cantidad de ingresos fijos a crear"
        )
        parser.add_argument(
            "--egresos_fijos",
            type=int,
            default=8,
            help="Cantidad de egresos fijos a crear"
        )
        parser.add_argument(
            "--egresos_extra",
            type=int,
            default=30,
            help="Cantidad de egresos extra a crear"
        )

    def handle(self, *args, **options):
        email = options["email"]
        ingresos_count = options["ingresos"]
        egresos_fijos_count = options["egresos_fijos"]
        egresos_extra_count = options["egresos_extra"]

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            self.stdout.write(self.style.ERROR(f"No existe usuario con email {email}"))
            return

        self.stdout.write(self.style.WARNING(f"Poblando datos para {email}..."))

        ingresos_creados = 0
        pagos_creados = 0
        egresos_fijos_creados = 0
        egresos_extra_creados = 0

        for _ in range(ingresos_count):
            ingreso = IngresosFijos.objects.create(
                owner=user,
                name=random.choice(INGRESOS_NOMBRES),
                reason=random.choice(INGRESOS_RAZONES),
                quantity=Decimal(str(round(random.uniform(50, 2000), 2))),
                period=random.choice(PERIODOS),
            )
            ingresos_creados += 1

            for _ in range(random.randint(1, 6)):
                novelty = random.choice([0, 1])

                IngresoPago.objects.create(
                    ingreso_fijo=ingreso,
                    date=fake.date_between(start_date="-6M", end_date="today"),
                    amount=Decimal(str(round(random.uniform(50, 2000), 2))) if novelty == 0 else Decimal("0.00"),
                    novelty=novelty,
                    novelty_amount=Decimal(str(round(random.uniform(10, 500), 2))) if novelty == 1 else Decimal("0.00"),
                    novelty_reason=fake.sentence(nb_words=4) if novelty == 1 else "",
                )
                pagos_creados += 1

        for _ in range(egresos_fijos_count):
            EgresosFijos.objects.create(
                owner=user,
                name=random.choice(EGRESOS_FIJOS_NOMBRES),
                reason=fake.sentence(nb_words=5),
                quantity=Decimal(str(round(random.uniform(20, 800), 2))),
                period=random.choice(["mensual", "quincenal"]),
            )
            egresos_fijos_creados += 1

        for _ in range(egresos_extra_count):
            EgresosExtra.objects.create(
                owner=user,
                name=random.choice(EGRESOS_EXTRA_NOMBRES),
                reason=fake.sentence(nb_words=6),
                quantity=Decimal(str(round(random.uniform(5, 300), 2))),
                date=fake.date_between(start_date="-6M", end_date="today"),
            )
            egresos_extra_creados += 1

        self.stdout.write(self.style.SUCCESS("Datos generados correctamente"))
        self.stdout.write(f"Ingresos fijos creados: {ingresos_creados}")
        self.stdout.write(f"Pagos de ingresos creados: {pagos_creados}")
        self.stdout.write(f"Egresos fijos creados: {egresos_fijos_creados}")
        self.stdout.write(f"Egresos extra creados: {egresos_extra_creados}")
