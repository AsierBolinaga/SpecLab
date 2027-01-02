# Sensores · Elegir y verificar I²C o SPI

Con I²C importan dirección, pull-ups, carga del bus y líneas SDA y SCL. Con SPI convencional importan modo de reloj, selección de chip, frecuencia y líneas de datos. El manual del sensor determina el formato de registro y los tiempos. El esquema confirma las redes accesibles y posibles conflictos con memorias, LED u otros dispositivos. La velocidad teórica del bus no determina sola la tasa de adquisición.

**Entrevista** · ¿Qué sensor y revisión se usan? ¿Qué otros dispositivos comparten el bus y a qué frecuencia se lee?

**Prueba propuesta** · Comparar lectura de identificación, secuencia de bytes y polaridad de reloj con la ficha del periférico. Ensayar sensor ausente y tiempo de espera acotado.

[Espressif · SPI](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/peripherals/spi_master.html) · [I²C](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/peripherals/i2c.html)
