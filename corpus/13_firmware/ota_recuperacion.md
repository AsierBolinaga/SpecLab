# ESP-IDF · Actualización OTA y recuperación de firmware

El diseño OTA debe reservar espacio para la imagen nueva y conservar una ruta de recuperación. Con rollback habilitado, una imagen pendiente de validación realiza una prueba de arranque antes de confirmarse. Incluir en la decisión la variante de placa, la autenticidad de la imagen, la compatibilidad de datos persistentes y la versión mínima permitida. Una migración irreversible puede romper la versión anterior.

**Entrevista** · ¿Qué comprobación mínima confirma que el firmware nuevo es operativo? ¿Qué versión previa sigue siendo válida?

**Prueba propuesta** · En banco, interrumpir una descarga y ensayar una imagen de prueba que falla el autodiagnóstico. Verificar versión arrancada, parámetros y acceso de recuperación.

[Espressif · OTA y rollback](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/system/ota.html)
