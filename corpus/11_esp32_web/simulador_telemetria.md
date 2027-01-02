# Pruebas del panel · Simular el contador sin una placa

Un simulador puede exponer los mismos eventos que el adaptador BLE o de red. Separar decodificación, reloj y presentación permite inyectar fallos. La prueba cubre la interfaz. La compatibilidad del navegador, el enlace físico y la latencia real requieren otro ensayo con el dispositivo.

**Entrevista** · ¿Qué parte de la demostración debe funcionar sin hardware? ¿Qué dato identifica una muestra duplicada o mal formada?

**Prueba propuesta** · Con un reloj controlado, entregar un valor válido, un duplicado, un paquete truncado, silencio y una muestra nueva. Verificar los estados visibles y que un paquete inválido no reinicia el plazo. Identificar los datos simulados en pantalla.

[Espressif · Pruebas de componentes](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-guides/unit-tests.html) · [MDN · Tiempo](https://developer.mozilla.org/en-US/docs/Web/API/Performance/now)
