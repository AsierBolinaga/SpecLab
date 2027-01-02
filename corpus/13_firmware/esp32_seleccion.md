# Firmware ESP32 · Elegir chip, módulo y placa

Los chips ESP32 difieren. ESP32-S2 integra Wi-Fi y carece de BLE. ESP32-C3 y ESP32-S3 admiten Bluetooth LE. El módulo determina memoria, antena y ciertas conexiones internas. La placa añade regulador, puente USB, conectores, pulsadores y LED. Un pin del silicio puede estar ocupado en la placa.

**Entrevista** · ¿Qué referencia exacta figura en la serigrafía de la placa y en el blindaje del módulo? ¿Se requiere Bluetooth LE, Wi-Fi, USB nativo o memoria externa?

**Prueba propuesta** · Cruzar requisitos con la ficha del chip, la variante de memoria y el esquema de esa revisión. Marcar cada interfaz como disponible, compartida o pendiente y justificarla.

[Espressif · Familias ESP32](https://docs.espressif.com/projects/esp-idf/en/v5.0/esp32s3/hw-reference/chip-series-comparison.html) · [GPIO](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/peripherals/gpio.html)
