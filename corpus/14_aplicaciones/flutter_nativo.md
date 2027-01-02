# Flutter · Funciones nativas en Android e iOS

Flutter permite comunicar Dart con código de plataforma mediante canales. Es útil cuando una función requiere un SDK nativo y el complemento existente no cubre una necesidad. Acordar nombres de operaciones, tipos serializables, eventos, cancelación y errores. La interfaz compartida puede ofrecer las mismas acciones aunque permisos y segundo plano difieran en cada sistema.

**Entrevista** · ¿Qué aporta el complemento disponible y qué parte necesitaría implementación específica en Kotlin o Swift? ¿Qué versiones se prueban?

**Prueba propuesta** · Ejecutar el mismo contrato en ambos sistemas. Probar función ausente, cancelación y pérdida de la actividad. Una nueva pantalla no debe recibir resultados de la anterior.

[Flutter · Canales de plataforma](https://docs.flutter.dev/platform-integration/platform-channels)
