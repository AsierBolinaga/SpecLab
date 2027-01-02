# iOS y SwiftUI · Volver de segundo plano

La vista muestra la lectura, la hora y el enlace. SwiftUI no garantiza recepción continua. Para BLE en segundo plano, evaluar el modo bluetooth-central, la restauración de estado y las limitaciones de planificación de iOS en la versión objetivo. No comprometer una frecuencia fija sin medirla.

**Entrevista** · ¿Debe detectar eventos en segundo plano o basta actualizar al regresar?

**Prueba propuesta** · Bloquear el teléfono, interrumpir el periférico y volver. Registrar si se perdió algún evento y exigir que la vista marque los datos caducados antes de presentarlos como actuales.

[Apple · Guía archivada de BLE](https://developer.apple.com/library/archive/documentation/NetworkingInternetWeb/Conceptual/CoreBluetooth_concepts/CoreBluetoothBackgroundProcessingForIOSApps/PerformingTasksWhileYourAppIsInTheBackground.html) · [SwiftUI](https://developer.apple.com/documentation/swiftui/managing-model-data-in-your-app)
