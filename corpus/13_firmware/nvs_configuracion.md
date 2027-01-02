# ESP32 · Configuración persistente en NVS

NVS almacena valores por clave. Resulta apropiada para parámetros pequeños, como intervalo de publicación y versión de configuración. Para telemetría continua, estudiar frecuencia de escrituras, volumen y retención antes de elegir soporte. Acordar valores iniciales, límites válidos y comportamiento al migrar un formato. Al usar la API de NVS, comprobar el resultado del guardado y de nvs_commit.

**Entrevista** · ¿Qué valores deben sobrevivir al reinicio o a una actualización? ¿Qué implica restaurar valores de fábrica?

**Prueba propuesta** · Arrancar sin claves, guardar un período, reiniciar y leerlo. Probar después una configuración de versión desconocida y verificar una recuperación explícita sin sobrescribirla silenciosamente.

[Espressif · NVS](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/storage/nvs_flash.html)
