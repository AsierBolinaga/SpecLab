# ESP32 por Wi-Fi · Ingesta HTTP y panel remoto

El ESP32 puede enviar muestras por HTTPS al servidor. La interfaz puede consultar el último estado o recibir eventos WebSocket. Acordar identidad del equipo, sesión de arranque, secuencia y valor. Una clave conjunta permite deduplicar reenvíos. El instante de recepción en el servidor y la hora del dispositivo tienen significados distintos. Separar permisos de publicación y de lectura.

**Entrevista** · ¿Se necesita histórico o solo la última muestra? ¿Cuánto se conserva al perder la red? ¿Cómo se identifica al emisor?

**Prueba propuesta** · Simular un corte después de almacenar y antes de responder. Al reenviar la misma muestra queda un registro lógico. Un retraso no debe sustituir un estado más reciente.

[Espressif · HTTPS](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/protocols/esp_http_client.html) · [MDN · WebSocket](https://developer.mozilla.org/en-US/docs/Web/API/WebSocket)
