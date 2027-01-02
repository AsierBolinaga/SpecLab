# Android con Kotlin y Jetpack Compose · Estado de pantalla

La interfaz puede representar estados observables de carga, permiso pendiente, datos válidos y error. La recomposición redibuja lo que depende del estado. Abrir una conexión dentro del cuerpo de una función de interfaz puede duplicar suscripciones. Separar el ciclo de vida de la comunicación del ciclo de presentación y decidir qué sobrevive a recrear la actividad o al cierre del proceso.

**Entrevista** · ¿Quién mantiene la conexión si el usuario navega a otra pantalla? ¿Qué puede restaurarse desde almacenamiento?

**Prueba propuesta** · Rotar la pantalla y volver atrás varias veces. Una muestra debe provocar un solo cambio efectivo. Tras recrear el proceso, distinguir último valor guardado de lectura en directo.

[Android · Estado en Compose](https://developer.android.com/develop/ui/compose/state)
