# Esquema ESP32-C3-DevKitM-1 V1.0 · LED, USB y BOOT

U4 es el ESP32-C3-MINI-1. GPIO8 sale a J3-6 y llega por R17 a la entrada de datos del RGB D6. D5 es el indicador de alimentación. SW1 comparte GPIO9 con J3-5 y SW2 actúa sobre CHIP_PU. GPIO2, GPIO8 y GPIO9 intervienen en el arranque. El micro-USB J2 llega a U3 CP2102N por R1 y R4. Las alternativas R2 y R3 hacia GPIO18 y GPIO19 figuran NC en este dibujo.

**Entrevista** · ¿Es DevKitM-1 V1.0? ¿Qué resistencias están montadas? No asumir que J2 da acceso al USB nativo.

**Prueba propuesta** · Identificar el puerto serie y probar el RGB direccionable sin una carga externa en GPIO8. Confirmar arranque en frío.

[Espressif · Esquema C3, hoja 2](https://dl.espressif.com/dl/schematics/SCH_ESP32-C3-DEVKITM-1_V1_20200915A.pdf) · [Guía C3](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32c3/esp32-c3-devkitm-1/user_guide.html)
