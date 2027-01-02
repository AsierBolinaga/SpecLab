# ESP-MQTT · Publicación y duplicados en telemetría

Un broker MQTT distribuye publicaciones a clientes suscritos. Acordar tema, esquema, identidad del dispositivo, sesión y secuencia. QoS 1 admite duplicados, por lo que un contador de eventos necesita una regla de deduplicación. Un mensaje retenido puede representar una lectura antigua. El panel debería exponer la fecha de la muestra y el estado de conexión por separado.

**Entrevista** · ¿Se conserva el último valor por tema? ¿Qué caduca al reconectar y cuántos mensajes caben en la cola de salida?

**Prueba propuesta** · Interrumpir el acceso al broker y reanudarlo. Repetir una publicación con la misma identidad y verificar que no duplica el efecto. Un cliente nuevo debe identificar una lectura retenida caducada.

[Espressif · ESP-MQTT](https://docs.espressif.com/projects/esp-mqtt/en/latest/)
