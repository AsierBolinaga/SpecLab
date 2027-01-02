# Unreal Engine 5 · Guardado de partidas y migraciones

Un objeto SaveGame puede representar progreso, versión de formato e identificadores estables del mundo. Separar ajustes locales de progreso del perfil. Definir cuándo es seguro capturar el estado y qué ocurre si se solicita guardar de nuevo durante una escritura asíncrona. Mantener una vía de recuperación antes de migrar una partida.

**Entrevista** · ¿Hay varias ranuras, autoguardado, perfiles y versiones antiguas que deban seguir funcionando? ¿Quién confirma que se ha escrito correctamente?

**Prueba propuesta** · Cargar una partida de la versión anterior, guardar, cerrar y abrir. Repetir con un archivo incompleto de prueba. Verificar que se puede recuperar el progreso anterior.

[Epic · SaveGame](https://dev.epicgames.com/documentation/en-us/unreal-engine/saving-and-loading-your-game-in-unreal-engine)
