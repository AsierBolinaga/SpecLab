# Android · Permisos BLE y dispositivos cercanos

En aplicaciones dirigidas a Android 12 o superior separar búsqueda BLUETOOTH_SCAN y comunicación BLUETOOTH_CONNECT. BLUETOOTH_ADVERTISE corresponde a anunciar el propio dispositivo. Los permisos aplicables se solicitan también en ejecución. Revisar por separado compatibilidad con versiones anteriores, uso de ubicación y restricciones de segundo plano. Si se deniega, conservar las funciones independientes.

**Entrevista** · ¿Qué versiones del sistema y SDK objetivo se admiten? ¿La app explora, se conecta a un dispositivo conocido o anuncia servicios?

**Prueba propuesta** · Ensayar primera instalación, rechazo, revocación posterior y radio apagada. La interfaz debe distinguir los cuatro casos y ofrecer recuperación.

[Android · Permisos](https://developer.android.com/develop/connectivity/bluetooth/bt-permissions) · [Segundo plano](https://developer.android.com/develop/connectivity/bluetooth/ble/background)
