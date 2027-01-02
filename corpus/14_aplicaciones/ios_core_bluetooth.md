# iOS · Core Bluetooth como central BLE

En una app nativa, CBCentralManager permite observar el estado de Bluetooth, descubrir periféricos y conectar con ellos. El periférico ofrece servicios y características. En una aplicación enlazada con iOS 13 o posterior, declarar la finalidad mediante NSBluetoothAlwaysUsageDescription. Tratar autorización y radio disponible como estados diferentes. Analizar aparte la recepción en segundo plano.

**Entrevista** · ¿Se descubre por UUID de servicio o se recupera un dispositivo conocido? ¿Qué se muestra al denegar el acceso?

**Prueba propuesta** · En un iPhone compatible probar permiso inicial, radio apagada y pérdida del periférico. Volver a descubrir el servicio y comprobar una sola suscripción.

[Apple · Core Bluetooth](https://developer.apple.com/documentation/corebluetooth) · [Descripción de uso](https://developer.apple.com/documentation/bundleresources/information-property-list/nsbluetoothalwaysusagedescription)
