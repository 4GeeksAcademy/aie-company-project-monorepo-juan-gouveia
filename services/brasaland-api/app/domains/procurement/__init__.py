"""Compras de Brasaland (PR 6): por ahora, las compras consolidadas por proveedor.

Es el dominio `procurement/` de la propuesta de arquitectura (secciones 2.3 y 2.7). No tiene tablas
propias: lee las entradas a través de `inventory.service` y los nombres a través de `suppliers.service`
(regla 2 de la sección 2.5).
"""
