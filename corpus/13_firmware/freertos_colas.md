# FreeRTOS · Tareas de adquisición y transmisión

Separar productor y consumidor mediante una cola acotada hace explícito qué ocurre cuando la transmisión se atasca. Para un visor puede bastar el último valor. Para un registro que debe conservar todas las muestras hay que dimensionar almacenamiento y recuperación. Si se pasan punteros, especificar propietario, tiempo de vida y devolución del búfer. Desde una interrupción se requieren las operaciones compatibles con ISR.

**Entrevista** · ¿Puede bloquearse el productor? ¿Qué caudal máximo y qué duración de atasco debe absorber el sistema?

**Prueba propuesta** · Pausar el consumidor durante el intervalo acordado, reanudarlo y comprobar máximos de ocupación, pérdidas, orden y memoria libre. Explicar cada descarte.

[Espressif · FreeRTOS](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/system/freertos_idf.html)
