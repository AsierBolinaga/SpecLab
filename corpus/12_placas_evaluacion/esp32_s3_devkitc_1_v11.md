# Esquema ESP32-S3-DevKitC-1 v1.1 · Puertos y LED RGB

Esta revisión conecta GPIO38 a J3-10 y a R17, que lleva RGB_CTRL al LED direccionable D6. La versión inicial usaba GPIO48. J2 accede a UART0 mediante U3 CP2102N. J4 conecta el USB del propio ESP32-S3 por GPIO19 D− y GPIO20 D+, compartidos con J3-20 y J3-19. El uso de GPIO35, GPIO36 y GPIO37 depende del módulo y de su memoria octal.

**Entrevista** · ¿Qué versión y referencia de módulo figuran en la placa? ¿Se requiere consola o USB nativo?

**Prueba propuesta** · Contrastar la revisión con el esquema antes de fijar el GPIO del LED. Probar cada ruta USB por separado con el firmware adecuado.

[Espressif · Esquema S3 v1.1, hoja 2](https://dl.espressif.com/dl/schematics/SCH_ESP32-S3-DevKitC-1_V1.1_20221130.pdf) · [Guía y revisión previa](https://docs.espressif.com/projects/esp-idf/en/v5.2/esp32s3/hw-reference/esp32s3/user-guide-devkitc-1.html)
