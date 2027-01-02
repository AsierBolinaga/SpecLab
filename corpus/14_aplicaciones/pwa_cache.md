# Web instalable · PWA, caché y pérdida de red

Un service worker puede servir archivos almacenados para abrir el panel sin red después de una primera carga. Separar recursos estáticos, datos históricos y eventos en directo. Una página disponible sin conexión puede seguir mostrando datos antiguos. La instalación como PWA no añade por sí sola APIs de hardware ausentes en el navegador.

**Entrevista** · ¿Debe abrirse sin conexión desde el primer uso? ¿Qué información se guarda localmente y cuándo se descarta al cerrar sesión?

**Prueba propuesta** · Completar una carga inicial, cortar la red y recargar. Comprobar que la interfaz muestra la antigüedad y que no inventa mensajes. Repetir con una actualización del formato de la caché.

[MDN · Operación sin red](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Offline_and_background_operation) · [Web Bluetooth](https://developer.mozilla.org/en-US/docs/Web/API/Web_Bluetooth_API)
