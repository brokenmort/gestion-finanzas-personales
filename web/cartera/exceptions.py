class ErrorCartera(Exception):
    """Excepción general del módulo de cartera."""
    pass


class SaldoInsuficiente(ErrorCartera):
    """El usuario no dispone de fondos suficientes."""
    pass


class MontoInvalido(ErrorCartera):
    """El monto indicado no es válido."""
    pass


class CarteraYaInicializada(ErrorCartera):
    """El saldo inicial ya ha sido establecido."""
    pass


class CarteraNoInicializada(ErrorCartera):
    """El usuario todavía no ha configurado su cartera."""
    pass


class ConflictoCartera(ErrorCartera):
    """El saldo fue modificado por otra operación."""
    pass