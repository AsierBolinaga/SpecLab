# Aplicación móvil sin conexión · Datos locales y sincronización

En un diseño offline-first, la interfaz lee de una fuente local y el repositorio la actualiza desde la red. Distinguir última descarga, cambios locales aún sin enviar y estado confirmado por el servidor. Una cola de escrituras necesita identidad estable, reintentos y política de conflictos. Para un visor de solo lectura puede bastar una caché con fecha de actualización.

**Entrevista** · ¿Se admite editar sin red? ¿Qué ocurre si otro dispositivo modifica el mismo registro antes de sincronizar?

**Prueba propuesta** · Editar en modo avión, reiniciar y recuperar la conexión tras un cambio remoto. Verificar que se conserva la intención local y que un reintento no crea dos operaciones.

[Android · Arquitectura sin conexión](https://developer.android.com/topic/architecture/data-layer/offline-first)
