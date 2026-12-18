"""Conciliador de pedidos: cruza pedidos, llegadas de material y entregas planificadas."""

from .core import ENTREGADO, LISTO, PARCIAL, PENDIENTE, Resultado, conciliar

__all__ = ["conciliar", "Resultado", "LISTO", "PARCIAL", "PENDIENTE", "ENTREGADO"]
__version__ = "0.2.0"
