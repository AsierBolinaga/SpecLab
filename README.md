# SpecLab

SpecLab es un asistente conversacional que transforma una idea de software en un PRD, una propuesta técnica y, por historia, especificaciones, planes de implementación y listas de tareas, con apoyo de un corpus de fichas Markdown. Permite revisar las fuentes utilizadas y descargar los resultados. Está pensado para ayudar a planificar un producto; no genera el código de ese producto ni se conecta a Jira.

## Funcionalidad

1. Conversar para concretar la idea y los requisitos del producto.
2. Generar y modificar un PRD con objetivos, casos de uso e historias de usuario.
3. Definir preferencias y restricciones técnicas para la propuesta.
4. Recuperar fragmentos relevantes del corpus y generar una propuesta técnica con fuentes.
5. Descargar el PRD y el documento técnico en Markdown, y las historias de usuario en CSV.
6. Elegir una historia, concretar sus requisitos en una entrevista y generar su especificación.
7. Entrevistar y generar un plan de implementación para cada historia, con fuentes recuperadas.
8. Desglosar cada plan en tareas verificables, con sus dependencias y los requisitos que cubren.
9. Retomar un proyecto en otra sesión cargando los Markdown descargados.

## Cómo usar SpecLab

La aplicación está disponible en [ab-speclab.streamlit.app](https://ab-speclab.streamlit.app).

1. Asigna un **nombre al proyecto** en la barra lateral. Es obligatorio para descargar archivos y se utiliza para nombrarlos. Introduce también una API key de Google y selecciona el modelo.
2. Describe el producto en el chat y continúa la conversación para concretar sus requisitos.
3. Pulsa **Generar PRD** cuando esté disponible.
4. Si necesitas corregirlo, pulsa **Modificar PRD**, explica el cambio en el chat y vuelve a generar el PRD. La versión anterior permanece disponible hasta que se genere otra válida. **Cancelar edición del PRD** descarta los turnos de esa edición y recupera el estado previo.
5. Añade las preferencias técnicas en la conversación. Revisa **Decisiones técnicas vigentes** y corrige en el chat las interpretaciones que lo necesiten.
6. Pulsa **Generar documento técnico**. Si el índice falta, está incompleto o desactualizado, se preparará automáticamente: la creación de embeddings puede tardar y consumir cuota de Google. Revisa las fuentes y despliega las secciones que quieras consultar. Si el modelo no cita ninguna fuente, se muestra una advertencia con el motivo indicado por el modelo, también en el Markdown. Los botones de descarga están antes de las previsualizaciones.
7. Para exportar las historias, pulsa **Generar CSV de historias** y después descarga el archivo desde el panel de resultados.
8. Con el PRD y el documento técnico vigentes, elige una historia: se abrirá automáticamente su entrevista. Responde a las preguntas del chat, incluidos los casos límite, y pulsa **Generar especificación**. Si no se concretan casos límite, el documento los indica como pendientes y la aplicación muestra una advertencia.
9. Para trabajar con otra historia, selecciónala. Cada historia conserva su propia entrevista y su última especificación válida durante la sesión. Para revisar el documento técnico, usa **Volver a definición técnica**; para regresar a la historia seleccionada, pulsa **Preparar especificación**.
10. Con una especificación vigente, pulsa **Preparar plan**, aclara las decisiones de implementación y pulsa **Generar plan**. Antes de buscar en el corpus, SpecLab interpreta las decisiones vigentes de esa historia mediante una llamada adicional al modelo. Revisa la interpretación mostrada junto al plan: puede equivocarse y, si es necesario, puedes corregirla en la entrevista y volver a generar. Revisa también el plan y sus fuentes antes de descargarlo. Si el modelo no cita ninguna fuente, se muestra una advertencia con el motivo indicado por el modelo, también en el Markdown.
11. Con un plan vigente, pulsa **Preparar tareas**, indica qué existe ya, el nivel de detalle y cuándo se considera terminada una tarea, y pulsa **Generar tareas**. Las tareas siguen las fases del plan e indican los requisitos que cubren, sus dependencias y cómo verificarlas. No se consulta el corpus. Si la lista no es válida (por ejemplo, cita requisitos inexistentes, deja requisitos o fases sin tareas o hace depender una tarea de otra posterior), SpecLab se la devuelve al modelo con los errores para que la corrija, hasta dos veces; esas llamadas adicionales consumen cuota. Si sigue sin ser válida, se rechaza y se conserva la anterior. La comprobación no valora el sentido del texto, así que revisa las cifras y las verificaciones. Para cambiar decisiones de implementación, usa **Volver al plan**.

Si falla una intervención en las entrevistas de producto, técnica, especificación, plan o tareas, debes **reintentar el mensaje** o **descartarlo** antes de generar el documento correspondiente. Un mensaje descartado no se incluye en el documento.

Si el PRD cambia antes de reintentar un mensaje técnico, revisa la pregunta y la respuesta originales y confirma que siguen siendo aplicables. Si ya no lo son, descarta el mensaje y formula otro.
Si cambian los documentos de partida de un mensaje fallido del plan o de las tareas, se solicita la misma confirmación antes de reintentarlo.

Al regenerar una especificación, se rechazan intercambios detectables y la reutilización de identificadores retirados de requisitos funcionales. Si cambia la descripción de un requisito existente o se añade o elimina un requisito, revisa las diferencias y acepta o descarta la propuesta antes de publicarla. La comparación automática no puede determinar por sí sola el significado de todos los cambios.

También puedes descargar toda la documentación generada en un ZIP: incluye el PRD, el documento técnico, las especificaciones, planes y tareas de todas las historias y el CSV, cuando estén disponibles. Para un proyecto llamado «Mi contador», el ZIP se llama `mi_contador.zip`; dentro contiene nombres como `prd.md`, `documento técnico.md`, `001_visualizar_el_contador_spec.md`, `001_visualizar_el_contador_plan.md` y `001_visualizar_el_contador_tasks.md`, iguales a los de las descargas individuales. Si algún archivo corresponde a una revisión incompatible, se bloquea el ZIP y se indica el motivo; las descargas individuales siguen disponibles.

Si eliminas una historia al regenerar el PRD, su última especificación generada se muestra en **Especificaciones archivadas** y puede descargarse individualmente, pero no se incluye en el ZIP vigente. El archivo es temporal: se pierde al vaciar, sustituir o terminar la sesión y no incluye cambios posteriores a su última generación. Para volver a importarlo necesitarás también las versiones compatibles del PRD y del documento técnico. Las especificaciones de historias que siguen en el PRD no se archivan: si están desactualizadas, deben regenerarse para desbloquear el ZIP.
Los planes y las tareas de historias eliminadas se archivan de la misma forma; para importar un plan se necesita además su especificación compatible y, para las tareas, también su plan.

### Retomar un proyecto en otra sesión

No necesitas la API key para cargar los documentos ni para elegir una historia.

1. Abre **Retomar proyecto desde Markdown o ZIP** en la barra lateral.
2. Selecciona **ZIP** y carga el archivo descargado desde SpecLab; o selecciona **Markdown** y carga un único PRD y, opcionalmente, un único documento técnico, varias especificaciones, planes y listas de tareas, como máximo uno de cada tipo por historia. Cada plan necesita su especificación, y cada lista de tareas, su especificación y su plan; todos deben corresponder al mismo proyecto y a las versiones de los documentos de partida.
3. Si la sesión ya tiene trabajo, marca **Sustituir el trabajo de esta sesión**. Después pulsa **Cargar proyecto**. La confirmación se desmarca tras una carga satisfactoria, al cambiar los archivos o el formato y al vaciar la sesión.
4. Con solo el PRD, continúa la definición técnica en el chat. Con ambos documentos, elige una historia para iniciar su entrevista. Si cargas especificaciones, se abre inicialmente la entrevista de la primera; puedes seleccionar otra historia para continuar la suya.

Solo se pueden cargar Markdown compatibles descargados de SpecLab y sin editar: cada archivo incluye, al final, un comentario con los datos necesarios para reconstruirlo. Si se rechaza una carga, se indica el motivo y la sesión actual no cambia. Se recuperan los documentos, las decisiones técnicas y las fuentes usadas. Las especificaciones, los planes y las tareas incluyen los mensajes válidos de sus entrevistas hasta la generación: tenlo en cuenta antes de compartirlos. No se recuperan las conversaciones de producto y técnica.

Algunos planes anteriores incluyen fuentes y, a la vez, un motivo de ausencia de fuentes. En ese caso, revisa los planes y motivos mostrados y confirma su migración para cargarlos. La copia importada conserva las citas y elimina el motivo contradictorio; los archivos originales no se modifican. Si cambias los archivos o el formato, o vacías la sesión, tendrás que confirmar de nuevo.

El nombre se guarda en el PRD y se recupera al importar el proyecto. Los archivos y ZIP anteriores siguen siendo compatibles: si no contienen un nombre, asígnaselo en configuración antes de descargar. Puedes cambiarlo sin regenerar los documentos; el nombre del ZIP se actualizará.

Si una entrevista continúa o cambian los documentos de partida, la aplicación avisa de que la especificación necesita revisión y conserva la última versión válida para descargar. La comprobación de estructura no sustituye la revisión de los requisitos y las cuestiones pendientes.
El plan también necesita revisión cuando cambia su entrevista, la especificación, el PRD o el documento técnico; su última versión válida sigue disponible individualmente.
Las tareas necesitan revisión cuando cambia su entrevista, el plan o alguno de sus documentos de partida, y conservan igualmente su última versión válida.

El ZIP contiene esas mismas últimas versiones descargables, no los cambios pendientes ni las conversaciones posteriores. No incluye la API key. Al importarlo se comprueban todos sus documentos y, si alguno falla, no se sustituye la sesión. El límite es de 1.000 archivos y 50 MiB, tanto para el ZIP como para su contenido descomprimido.

La API key se usa para las llamadas a Gemini y a su modelo de embeddings. Para preparar la búsqueda del plan, se envían a Gemini el documento técnico, la especificación y la entrevista válida; la consulta de embeddings incluye la interpretación de las decisiones, además de datos de la especificación. Para las tareas se envían la especificación, el plan, el documento técnico y su entrevista. No incluyas la clave en el código, en la documentación ni en Git.

## Ejecutar localmente

Desde la carpeta del proyecto, en PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Streamlit indicará la dirección local de la aplicación (normalmente `http://localhost:8501`). El índice se prepara automáticamente cuando se necesita; también puedes reconstruirlo ejecutando `python indexador.py` desde la carpeta del proyecto. El script solicita la clave de forma oculta si no está definida en `GOOGLE_API_KEY`.

Para ejecutar las pruebas locales, instala `requirements-dev.txt` en lugar de `requirements.txt` y ejecuta `python -m unittest discover -s tests`. Las pruebas simulan las llamadas externas.

## Propuesta técnica

Al generar la propuesta técnica o el plan de una historia, SpecLab consulta las fichas de referencia y muestra las fuentes utilizadas. Si el índice falta, está incompleto, es anterior al mecanismo de comprobación actual o cambian las fichas o la configuración de indexación, la aplicación lo reconstruye automáticamente; esta operación puede tardar y consumir cuota de Google. Si falla la reconstrucción, se informa del error y no se utiliza el índice desactualizado para esa generación. También puedes reconstruirlo manualmente con `python indexador.py`.

El corpus incluye fichas sobre ESP32 y BLE, placas de evaluación, firmware, aplicaciones y videojuegos, además de las tecnologías web y de backend. La [guía de esquemas](documentacion/Esquemas_SpecLab.md) complementa las fichas de placas y no se indexa. La búsqueda intenta seleccionar los fragmentos pertinentes, pero puede recuperar otros menos útiles; revisa siempre las fuentes y confirma la placa y su revisión antes de fijar conexiones.

## Importar historias en Jira

El CSV usa UTF-8 y conserva una fila por historia. En el importador CSV de Jira, selecciona el proyecto y asigna las columnas:

| Columna CSV | Campo de Jira |
|---|---|
| `Summary` | Resumen / Summary |
| `Enunciado` | Descripción / Description |
| `Identificador` | Campo de texto personalizado para el identificador de SpecLab |
| `Caso de uso asociado` | Campo de texto personalizado para el caso de uso |
| `Criterios de aceptación` | Campo de texto multilínea para los criterios |

Los campos personalizados deben existir y estar disponibles para el proyecto y el tipo de incidencia seleccionado; sus nombres pueden variar. Los identificadores `HU-01` y `CU-01` son referencias del PRD, **no** claves de incidencia de Jira. Selecciona el tipo «Historia» si está disponible y revisa la vista previa antes de importar. La configuración y los permisos dependen del proyecto; consulta la [guía de importación CSV de Jira](https://support.atlassian.com/jira-software-cloud/docs/create-issues-using-the-csv-importer/).
