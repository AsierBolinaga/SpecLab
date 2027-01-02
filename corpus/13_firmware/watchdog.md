# ESP-IDF · Watchdog y diagnóstico de bloqueos

El watchdog de interrupciones ayuda a detectar períodos excesivos de bloqueo de interrupciones. El de tareas supervisa tareas o usuarios suscritos. Alimentar el temporizador desde un bucle independiente puede ocultar un fallo del trabajo que se quería supervisar. Asociar el aviso de progreso a una operación útil y conservar información mínima sobre la causa del reinicio.

**Entrevista** · ¿Qué tareas deben avanzar y qué espera legítima es la más larga? ¿Qué estado se restaura tras un reinicio?

**Prueba propuesta** · En un banco controlado, simular una tarea que no progresa. Comprobar la señal de diagnóstico y la política configurada. Repetir con una operación lenta válida para descartar falsas alarmas.

[Espressif · Watchdogs](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/system/wdts.html)
