# ESP32 · Servidor GATT y notificaciones BLE

En una conexión Bluetooth Low Energy típica, la placa anuncia un servicio y actúa como servidor GATT. El cliente descubre el servicio y la característica por sus UUID. Una lectura obtiene un valor bajo demanda. Una notificación permite publicar cambios tras la suscripción del cliente por el descriptor CCCD. Una indicación añade confirmación ATT. Esa confirmación no acredita que el panel haya pintado el dato.

**Entrevista** · ¿Qué UUID, propiedades de lectura y notificación, período y valor inicial se acuerdan? ¿Hay más de un suscriptor?

**Prueba propuesta** · Con un cliente de prueba, leer, activar notificaciones y cancelarlas. Contar las recibidas por cada suscriptor y contrastarlas con las emitidas.

[Espressif · Intercambio GATT](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-guides/ble/get-started/ble-data-exchange.html)
