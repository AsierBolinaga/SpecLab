# Web Bluetooth · Suscripción y reconexión GATT

Tras conectar, localizar servicio y característica, registrar el receptor de characteristicvaluechanged y comenzar las notificaciones con startNotifications. Al recibir gattserverdisconnected, marcar el enlace como caído y retirar escuchas obsoletas. Al reconectar, redescubrir los atributos y activar una sola suscripción. Si al apagar y encender la placa un mismo dato llega dos veces, revisar si quedó activo el receptor anterior.

**Entrevista** · ¿Se reconecta manualmente o con reintentos limitados? ¿Cómo se evita que vuelva a conectar tras pulsar Desconectar?

**Prueba propuesta** · Repetir tres desconexiones y reconexiones con números de secuencia únicos. Cada muestra válida debe producir una sola actualización y ninguna escucha duplicada.

[Chrome · Notificaciones y desconexión](https://developer.chrome.com/docs/capabilities/bluetooth)
