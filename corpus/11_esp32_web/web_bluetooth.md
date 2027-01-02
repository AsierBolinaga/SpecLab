# Web Bluetooth · Permiso y selección de un dispositivo BLE

La API tiene compatibilidad limitada y exige un contexto seguro. En la web, comprobar la disponibilidad de navigator.bluetooth y lanzar requestDevice desde un gesto de la persona, por ejemplo un clic. Filtrar por el servicio anunciado. Si el filtro usa el nombre, declarar en optionalServices los servicios adicionales que se vayan a consultar. Prever cancelación y ausencia de dispositivos sin fingir una conexión.

**Entrevista** · ¿Qué combinación de navegador, sistema y adaptador se ha ensayado? ¿Se dispone de HTTPS o de un origen local de desarrollo seguro?

**Prueba propuesta** · Cancelar el selector, reintentar y otorgar acceso. En un navegador incompatible, mostrar una explicación y la alternativa disponible.

[Chrome · Web Bluetooth](https://developer.chrome.com/docs/capabilities/bluetooth) · [MDN · Compatibilidad](https://developer.mozilla.org/en-US/docs/Web/API/Web_Bluetooth_API)
