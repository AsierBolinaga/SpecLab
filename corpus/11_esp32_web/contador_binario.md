# Contador ESP32 · Formato binario de una muestra

Ejemplo negociable de contrato de 9 bytes. El byte 0 indica versión 1. Los bytes 1 a 4 llevan un número de secuencia uint32 y los bytes 5 a 8 llevan el contador uint32. Ambos enteros usan orden little-endian. JavaScript puede leerlos mediante DataView.getUint32 con el segundo parámetro en true. Rechazar longitudes o versiones desconocidas antes de interpretar el contenido. Un reinicio y un desbordamiento necesitan una regla acordada.

**Entrevista** · ¿Se permite perder muestras? ¿Se distingue una sesión de arranque de la anterior?

**Prueba propuesta** · La trama hexadecimal `01 07 00 00 00 2A 00 00 00` da secuencia 7 y valor 42. Truncarla un byte debe conservar el último valor válido.

[MDN · Lectura de enteros](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/DataView/getUint32)
