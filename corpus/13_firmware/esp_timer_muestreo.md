# ESP-IDF · Muestreo periódico y deriva temporal

ESP Timer permite disparos periódicos en firmware. Conviene mantener breve la función de aviso y delegar operaciones lentas de radio o almacenamiento. Distinguir instante programado, instante de medida y envío real. Si la ejecución se retrasa, decidir si se procesan instantes acumulados o se publica solo el dato reciente. Repetir una espera después de trabajar puede acumular deriva.

**Entrevista** · ¿Cuánto retraso y cuánta variación del período se toleran? ¿Qué debe suceder si el procesador estuvo suspendido?

**Prueba propuesta** · Medir intervalos con carga de red y comparar cada muestra con el calendario previsto. Informar de percentil 95, máximo y número de plazos incumplidos por separado.

[Espressif · ESP Timer](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/system/esp_timer.html)
