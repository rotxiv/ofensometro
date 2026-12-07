"""Agente de moderación de comentarios sobre el Ofensómetro.

Patrones de diseño agéntico implementados:
    * Router y especialistas: un modelo de lenguaje decide la ruta de cada solicitud.
    * Human in the loop: las acciones de alto impacto pausan hasta que una persona las aprueba.
Base común: uso de herramientas (Tool use) con presupuesto y lista de permitidas por ruta.
"""
