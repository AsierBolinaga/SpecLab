# Esquema STM32 NUCLEO-F446RE · MB1136, plano C04

En el STM32F446RET6, PA5 es D13 en CN5-6 y puede ser SPI1_SCK. Con SB21 cerrado comparte la línea con el LED LD2. Para SPI1, CN5-5 corresponde a PA6 MISO y CN5-4 a PA7 MOSI. El puerto virtual de ST-LINK usa USART2 con PA2 y PA3 en el montaje por defecto, con SB13 y SB14 cerrados y SB62 y SB63 abiertos.

**Entrevista** · ¿La tarjeta es MB1136 y coinciden sus puentes reales con los de la guía? ¿Se espera un reloj SPI y un LED independiente?

**Prueba propuesta** · Revisar la asignación de PA5 y la ruta de USART2. Si el LED refleja actividad del reloj no usarlo como indicador independiente de estado.

[ST · MB1136 C04, hoja 5](https://www.st.com/resource/en/schematic_pack/mb1136-default-c04_schematic.pdf) · [ST · UM1724 rev. 17, tabla 19](https://www.st.com/resource/en/user_manual/um1724-stm32-nucleo64-boards-mb1136-stmicroelectronics.pdf)
