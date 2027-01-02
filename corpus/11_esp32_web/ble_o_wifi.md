# ESP32 y panel web · Elegir entre BLE directo y Wi-Fi con servidor

Web Bluetooth permite a una persona cercana elegir un periférico BLE desde un navegador compatible. El tráfico entre ese equipo y la placa puede ser local aunque la página esté alojada fuera. Si varias personas necesitan ver la lectura desde otra red, valorar un ESP32 con Wi-Fi que publique en un servicio. Esto añade red, autenticación, alojamiento y gestión de caídas. Ambas rutas son propuestas.

**Entrevista** · ¿Quién debe ver el contador, desde qué distancia, con qué navegador y con qué red disponible?

**Prueba propuesta** · Distinguir compartir pantalla y abrir el panel desde un segundo equipo. Anotar qué caso funciona sin servidor de datos y qué acceso se necesita.

[MDN · Web Bluetooth](https://developer.mozilla.org/en-US/docs/Web/API/Web_Bluetooth_API) · [Espressif · HTTP](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/protocols/esp_http_client.html)
