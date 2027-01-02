# Esquema ESP32-S2-Saola-1 · GPIO18 y límite de radio

El ESP32-S2 carece de BLE integrado. Para el contador, valorar Wi-Fi, otra placa o un módulo externo documentado. En la hoja 2 consultada, GPIO18 de U1 se bifurca por R40 hacia el RGB U6 y por R41 hacia J3-21. J1 comunica con U4 CP2102N. R32 y R33 hacia GPIO19 y GPIO20 aparecen NC. SW1 actúa sobre GPIO0 y SW2 sobre CHIP_PU.

**Entrevista** · ¿Cuál es la revisión física? El nombre del PDF dice V1.1 y el cajetín de la hoja 2 dice V1.2. Hay que resolver esa diferencia antes de aplicar el mapa.

**Prueba propuesta** · Comprobar el montaje de R40 y R41. Descartar un plan que exija Web Bluetooth directo con la radio interna del S2.

[Espressif · Saola, hoja 2](https://dl.espressif.com/dl/schematics/ESP32-S2-SAOLA-1_V1.1_schematics.pdf) · [Comparativa de chips](https://docs.espressif.com/projects/esp-idf/en/v5.0/esp32s3/hw-reference/chip-series-comparison.html)
