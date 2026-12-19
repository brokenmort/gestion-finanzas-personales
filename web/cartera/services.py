
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone
from django.db.models import Sum
from cartera.models import Cartera, MovimientoCartera

from cartera.exceptions import (
    ErrorCartera,
    SaldoInsuficiente,
    MontoInvalido,
    CarteraYaInicializada,
    CarteraNoInicializada,
    ConflictoCartera,
)


# Constantes para el manejo de cantidades monetarias.
CENTIMO = Decimal("0.01")
CERO = Decimal("0.00")
MONTO_MAXIMO = Decimal("999999999999.99")


# ==================================================
# VALIDAR MONTO
# ==================================================

def validar_monto(monto, permitir_cero=False):

    try:
        monto = Decimal(str(monto))
    except (InvalidOperation, ValueError, TypeError):
        raise MontoInvalido("El monto no es válido.")

    # Evitar valores especiales como infinito o NaN.
    if not monto.is_finite():
        raise MontoInvalido("El monto debe ser un número válido.")

    # Validar que el importe no sea negativo.
    if monto < CERO:
        raise MontoInvalido("El monto no puede ser negativo.")

    # Por defecto, no se permiten operaciones de cero.
    if monto == CERO and not permitir_cero:
        raise MontoInvalido("El monto debe ser mayor que cero.")

    # Validar el límite admitido por DecimalField.
    if monto > MONTO_MAXIMO:
        raise MontoInvalido("El monto supera el límite permitido.")

    # Validar que tenga un máximo de dos decimales.
    if monto != monto.quantize(CENTIMO):
        raise MontoInvalido(
            "El monto no puede tener más de dos decimales."
        )

    return monto.quantize(CENTIMO)


# ==================================================
# OBTENER O CREAR CARTERA
# ==================================================

def obtener_cartera(usuario):

    cartera, creada = Cartera.objects.get_or_create(
        owner=usuario
    )

    return cartera


# ==================================================
# ACTUALIZAR SALDO DE FORMA CONDICIONAL
# ==================================================

def _actualizar_saldo(cartera, nuevo_saldo):

    ahora = timezone.now()

    # Actualizar únicamente si el saldo y el estado
    # siguen siendo los mismos que hemos consultado.
    actualizadas = Cartera.objects.filter(
        pk=cartera.pk,
        saldo_disponible=cartera.saldo_disponible,
        inicializada=cartera.inicializada
    ).update(
        saldo_disponible=nuevo_saldo,
        inicializada=True,
        fecha_actualizacion=ahora
    )

    if actualizadas != 1:
        raise ConflictoCartera(
            "El saldo ha cambiado. Intenta nuevamente."
        )

    # Actualizar también el objeto en memoria.
    cartera.saldo_disponible = nuevo_saldo
    cartera.inicializada = True
    cartera.fecha_actualizacion = ahora


# ==================================================
# INICIALIZAR CARTERA
# ==================================================

@transaction.atomic
def inicializar_cartera(usuario, monto):

    monto = validar_monto(monto, permitir_cero=True)

    cartera = obtener_cartera(usuario)

    if cartera.inicializada:
        raise CarteraYaInicializada(
            "La cartera ya tiene un saldo inicial configurado."
        )

    if cartera.saldo_disponible != CERO:
        raise ErrorCartera(
            "La cartera pendiente tiene un saldo inconsistente."
        )

    # Establecer el saldo inicial.
    _actualizar_saldo(cartera, monto)

    # Solo se registra un movimiento si existe dinero.
    if monto > CERO:
        MovimientoCartera.objects.create(
            cartera=cartera,
            tipo=MovimientoCartera.TipoMovimiento.SALDO_INICIAL,
            monto=monto,
            descripcion="Configuración del saldo inicial",
            saldo_anterior=CERO,
            saldo_posterior=monto
        )

    return cartera


# ==================================================
# REGISTRAR MOVIMIENTO FINANCIERO
# Método interno utilizado por entradas y salidas.
# ==================================================

@transaction.atomic
def _registrar_movimiento(
    usuario,
    tipo,
    monto,
    descripcion="",
    referencia_tipo="",
    referencia_id=None,
    fecha_efectiva=None
):

    tipos_permitidos = (
        MovimientoCartera.TipoMovimiento.INGRESO,
        MovimientoCartera.TipoMovimiento.EGRESO,
        MovimientoCartera.TipoMovimiento.AHORRO,
        MovimientoCartera.TipoMovimiento.PRESTAMO,
        MovimientoCartera.TipoMovimiento.AJUSTE,
        MovimientoCartera.TipoMovimiento.REVERSION
    )

    if tipo not in tipos_permitidos:
        raise ErrorCartera("Tipo de movimiento no permitido.")

    if tipo == MovimientoCartera.TipoMovimiento.INGRESO and monto < CERO:
        raise ErrorCartera("Un ingreso debe ser una entrada.")

    if tipo == MovimientoCartera.TipoMovimiento.EGRESO and monto > CERO:
        raise ErrorCartera("Un egreso debe ser una salida.")

    cartera = obtener_cartera(usuario)

    if not cartera.inicializada:
        raise CarteraNoInicializada(
            "Debes configurar el saldo inicial de tu cartera."
        )

    fecha = fecha_efectiva or timezone.localdate()

    if fecha > timezone.localdate():
        raise ErrorCartera(
            "No se pueden registrar movimientos efectivos futuros."
        )

    saldo_anterior = cartera.saldo_disponible
    saldo_posterior = saldo_anterior + monto

    # Validar fondos disponibles.
    if saldo_posterior < CERO:
        raise SaldoInsuficiente(
            f"Saldo insuficiente. Disponible: {saldo_anterior}"
        )

    if saldo_posterior > MONTO_MAXIMO:
        raise MontoInvalido(
            "El saldo resultante supera el límite permitido."
        )

    # Actualizar saldo.
    _actualizar_saldo(cartera, saldo_posterior)

    # Registrar el movimiento en el historial.
    movimiento = MovimientoCartera.objects.create(
        cartera=cartera,
        tipo=tipo,
        monto=monto,
        descripcion=descripcion,
        saldo_anterior=saldo_anterior,
        saldo_posterior=saldo_posterior,
        referencia_tipo=referencia_tipo,
        referencia_id=referencia_id,
        fecha_efectiva=fecha
    )

    return movimiento


# ==================================================
# REGISTRAR ENTRADA DE DINERO
# ==================================================

def registrar_entrada(
    usuario,
    monto,
    tipo,
    descripcion="",
    referencia_tipo="",
    referencia_id=None,
    fecha_efectiva=None
):

    monto = validar_monto(monto)

    return _registrar_movimiento(
        usuario=usuario,
        tipo=tipo,
        monto=monto,
        descripcion=descripcion,
        referencia_tipo=referencia_tipo,
        referencia_id=referencia_id,
        fecha_efectiva=fecha_efectiva
    )


# ==================================================
# REGISTRAR SALIDA DE DINERO
# ==================================================

def registrar_salida(
    usuario,
    monto,
    tipo,
    descripcion="",
    referencia_tipo="",
    referencia_id=None,
    fecha_efectiva=None
):

    monto = validar_monto(monto)

    return _registrar_movimiento(
        usuario=usuario,
        tipo=tipo,
        monto=-monto,
        descripcion=descripcion,
        referencia_tipo=referencia_tipo,
        referencia_id=referencia_id,
        fecha_efectiva=fecha_efectiva
    )

# ==================================================
# OBTENER MOVIMIENTO DE INGRESO ORIGINAL
# ==================================================

def _obtener_entrada_original(
    usuario,
    referencia_tipo,
    referencia_id
):

    cartera = Cartera.objects.select_for_update().filter(
        owner=usuario
    ).first()

    if cartera is None:
        return None

    try:

        return MovimientoCartera.objects.select_for_update().get(
            cartera=cartera,
            tipo=MovimientoCartera.TipoMovimiento.INGRESO,
            referencia_tipo=referencia_tipo,
            referencia_id=referencia_id
        )

    except MovimientoCartera.DoesNotExist:

        # Ingreso anterior a la implementación de la cartera.
        return None

    except MovimientoCartera.MultipleObjectsReturned:

        raise ErrorCartera(
            "Existen movimientos duplicados para este ingreso."
        )


# ==================================================
# CALCULAR IMPORTE VIGENTE DE UN INGRESO
# ==================================================

def _calcular_importe_vigente(movimiento_original):

    # Obtener la suma de todos los ajustes asociados
    # al movimiento original.

    total_ajustes = MovimientoCartera.objects.filter(
        cartera_id=movimiento_original.cartera_id,
        tipo=MovimientoCartera.TipoMovimiento.AJUSTE,
        referencia_tipo="cartera.MovimientoCartera",
        referencia_id=movimiento_original.id
    ).aggregate(
        total=Sum("monto")
    )["total"] or CERO

    importe_vigente = (
        movimiento_original.monto + total_ajustes
    )

    return validar_monto(importe_vigente)


# ==================================================
# COMPROBAR SI UN MOVIMIENTO YA FUE REVERTIDO
# ==================================================

def _obtener_reversion(movimiento_original):

    try:

        return MovimientoCartera.objects.get(
            cartera_id=movimiento_original.cartera_id,
            tipo=MovimientoCartera.TipoMovimiento.REVERSION,
            referencia_tipo="cartera.MovimientoCartera",
            referencia_id=movimiento_original.id
        )

    except MovimientoCartera.DoesNotExist:

        return None

    except MovimientoCartera.MultipleObjectsReturned:

        raise ErrorCartera(
            "Existen reversiones duplicadas para este movimiento."
        )


# ==================================================
# AJUSTAR EL IMPORTE DE UNA ENTRADA DE DINERO
# ==================================================

@transaction.atomic
def ajustar_entrada(
    usuario,
    referencia_tipo,
    referencia_id,
    monto_nuevo,
    descripcion=""
):

    monto_nuevo = validar_monto(monto_nuevo)

    # Obtener el movimiento original.
    movimiento_original = _obtener_entrada_original(
        usuario=usuario,
        referencia_tipo=referencia_tipo,
        referencia_id=referencia_id
    )

    # Los ingresos antiguos no contabilizados no modifican
    # retroactivamente el saldo de la cartera.
    if movimiento_original is None:
        return None

    # No permitir ajustes sobre ingresos ya revertidos.
    if _obtener_reversion(movimiento_original) is not None:

        raise ConflictoCartera(
            "No se puede modificar un ingreso revertido."
        )

    # Calcular el importe teniendo en cuenta los ajustes
    # registrados anteriormente.
    importe_vigente = _calcular_importe_vigente(
        movimiento_original
    )

    diferencia = monto_nuevo - importe_vigente

    # Si el importe no cambia, no generar movimientos.
    if diferencia == CERO:
        return None

    # Si el nuevo importe es mayor, sumar la diferencia.
    if diferencia > CERO:

        return registrar_entrada(
            usuario=usuario,
            monto=diferencia,
            tipo=MovimientoCartera.TipoMovimiento.AJUSTE,
            descripcion=descripcion or "Aumento de ingreso",
            referencia_tipo="cartera.MovimientoCartera",
            referencia_id=movimiento_original.id
        )

    # Si el nuevo importe es menor, descontar la diferencia.
    return registrar_salida(
        usuario=usuario,
        monto=abs(diferencia),
        tipo=MovimientoCartera.TipoMovimiento.AJUSTE,
        descripcion=descripcion or "Reducción de ingreso",
        referencia_tipo="cartera.MovimientoCartera",
        referencia_id=movimiento_original.id
    )


# ==================================================
# REVERTIR UNA ENTRADA DE DINERO
# ==================================================

@transaction.atomic
def revertir_entrada(
    usuario,
    referencia_tipo,
    referencia_id,
    descripcion=""
):

    # Buscar el movimiento original.
    movimiento_original = _obtener_entrada_original(
        usuario=usuario,
        referencia_tipo=referencia_tipo,
        referencia_id=referencia_id
    )

    if movimiento_original is None:
        return None

    # Comprobar si ya existe una reversión.
    reversion_existente = _obtener_reversion(
        movimiento_original
    )

    if reversion_existente is not None:

        return reversion_existente

    # Obtener el importe real después de todas
    # las modificaciones que haya tenido el ingreso.
    importe_vigente = _calcular_importe_vigente(
        movimiento_original
    )

    # Descontar únicamente el importe vigente.
    return registrar_salida(
        usuario=usuario,
        monto=importe_vigente,
        tipo=MovimientoCartera.TipoMovimiento.REVERSION,
        descripcion=descripcion or "Reversión de ingreso",
        referencia_tipo="cartera.MovimientoCartera",
        referencia_id=movimiento_original.id
    )

# ==================================================
# OBTENER MOVIMIENTO DE EGRESO ORIGINAL
# ==================================================

def _obtener_salida_original(
    usuario,
    referencia_tipo,
    referencia_id
):

    cartera = Cartera.objects.select_for_update().filter(
        owner=usuario
    ).first()

    if cartera is None:

        return None

    try:

        return MovimientoCartera.objects.select_for_update().get(
            cartera=cartera,
            tipo=MovimientoCartera.TipoMovimiento.EGRESO,
            referencia_tipo=referencia_tipo,
            referencia_id=referencia_id
        )

    except MovimientoCartera.DoesNotExist:

        # Egreso antiguo no contabilizado en la cartera.
        return None

    except MovimientoCartera.MultipleObjectsReturned:

        raise ErrorCartera(
            "Existen movimientos duplicados para este egreso."
        )


# ==================================================
# CALCULAR IMPORTE VIGENTE DE UN EGRESO
# ==================================================

def _calcular_importe_salida_vigente(
    movimiento_original
):

    total_ajustes = MovimientoCartera.objects.filter(
        cartera_id=movimiento_original.cartera_id,
        tipo=MovimientoCartera.TipoMovimiento.AJUSTE,
        referencia_tipo="cartera.MovimientoCartera",
        referencia_id=movimiento_original.id
    ).aggregate(
        total=Sum("monto")
    )["total"] or CERO

    # Los egresos tienen importes negativos en el historial.
    # Convertimos su efecto vigente en un importe positivo.
    importe_vigente = -(
        movimiento_original.monto + total_ajustes
    )

    return validar_monto(importe_vigente)


# ==================================================
# AJUSTAR EL IMPORTE DE UNA SALIDA DE DINERO
# ==================================================

@transaction.atomic
def ajustar_salida(
    usuario,
    referencia_tipo,
    referencia_id,
    monto_nuevo,
    descripcion=""
):

    monto_nuevo = validar_monto(monto_nuevo)

    movimiento_original = _obtener_salida_original(
        usuario=usuario,
        referencia_tipo=referencia_tipo,
        referencia_id=referencia_id
    )

    if movimiento_original is None:

        return None

    # Un egreso revertido no puede volver a modificarse.
    if _obtener_reversion(movimiento_original) is not None:

        raise ConflictoCartera(
            "No se puede modificar un egreso revertido."
        )

    importe_vigente = _calcular_importe_salida_vigente(
        movimiento_original
    )

    diferencia = monto_nuevo - importe_vigente

    # Si el importe no cambia, no generar movimientos.
    if diferencia == CERO:

        return None

    # Si aumenta el egreso, descontar la diferencia.
    if diferencia > CERO:

        return registrar_salida(
            usuario=usuario,
            monto=diferencia,
            tipo=MovimientoCartera.TipoMovimiento.AJUSTE,
            descripcion=descripcion or "Aumento de egreso",
            referencia_tipo="cartera.MovimientoCartera",
            referencia_id=movimiento_original.id
        )

    # Si disminuye el egreso, devolver la diferencia.
    return registrar_entrada(
        usuario=usuario,
        monto=abs(diferencia),
        tipo=MovimientoCartera.TipoMovimiento.AJUSTE,
        descripcion=descripcion or "Reducción de egreso",
        referencia_tipo="cartera.MovimientoCartera",
        referencia_id=movimiento_original.id
    )


# ==================================================
# REVERTIR UNA SALIDA DE DINERO
# ==================================================

@transaction.atomic
def revertir_salida(
    usuario,
    referencia_tipo,
    referencia_id,
    descripcion=""
):

    movimiento_original = _obtener_salida_original(
        usuario=usuario,
        referencia_tipo=referencia_tipo,
        referencia_id=referencia_id
    )

    if movimiento_original is None:

        return None

    # Evitar devolver dos veces el mismo dinero.
    reversion_existente = _obtener_reversion(
        movimiento_original
    )

    if reversion_existente is not None:

        return reversion_existente

    # Recuperar el importe vigente después de los ajustes.
    importe_vigente = _calcular_importe_salida_vigente(
        movimiento_original
    )

    # Revertir una salida implica devolver dinero.
    return registrar_entrada(
        usuario=usuario,
        monto=importe_vigente,
        tipo=MovimientoCartera.TipoMovimiento.REVERSION,
        descripcion=descripcion or "Reversión de egreso",
        referencia_tipo="cartera.MovimientoCartera",
        referencia_id=movimiento_original.id
    )