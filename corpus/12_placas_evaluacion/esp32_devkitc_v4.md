# Esquema ESP32-DevKitC V4 · Alimentación, USB y arranque

En la variante ESP-WROOM-32 del plano V4, el micro-USB J1 da servicio al puente U1 CP2102N. UART0 llega a J3-4 TXD0 y J3-5 RXD0. La ruta de alimentación desde J1 pasa por D3 a EXT_5V y por U2 AMS1117-3.3 a VDD33. El LED rojo D1 indica alimentación. SW1 lleva GPIO0 a masa, también en J3-14. SW2 actúa sobre EN, en J2-2. Q1 y Q2 participan en el arranque automático.

**Entrevista** · ¿Qué módulo monta la placa? ¿Hay un periférico compartiendo consola, GPIO0 o EN? Confirmar el uso de líneas de memoria.

**Prueba propuesta** · Contrastar serigrafía, módulo y hoja 1. Comprobar consola al reiniciar. D1 no confirma que se ejecute la aplicación.

[Espressif · Esquema V4, hoja 1](https://dl.espressif.com/dl/schematics/esp32_devkitc_v4_sch.pdf) · [Guía V4](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32/esp32-devkitc/user_guide.html)
