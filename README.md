# SpecLab

SpecLab es un asistente conversacional que transforma una idea de software en un PRD y una propuesta técnica apoyada por un corpus de fichas Markdown. Permite revisar las fuentes utilizadas y descargar los resultados. Está pensado para ayudar a planificar un producto; no genera el código de ese producto ni se conecta a Jira.

## Funcionalidad

1. Conversar para concretar la idea y los requisitos del producto.
2. Generar y modificar un PRD con objetivos, casos de uso e historias de usuario.
3. Definir preferencias y restricciones técnicas para la propuesta.
4. Recuperar fragmentos relevantes del corpus y generar una propuesta técnica con fuentes.
5. Descargar el PRD y el documento técnico en Markdown, y las historias de usuario en CSV.

## Cómo usar SpecLab

La aplicación está disponible en [ab-speclab.streamlit.app](https://ab-speclab.streamlit.app).

1. Introduce una API key de Google en la barra lateral y selecciona el modelo.
2. Describe el producto en el chat y continúa la conversación para concretar sus requisitos.
3. Pulsa **Generar PRD** cuando esté disponible.
4. Si necesitas corregirlo, pulsa **Modificar PRD**, explica el cambio en el chat y vuelve a generar el PRD. La versión anterior permanece disponible hasta que se genere otra válida. **Cancelar edición del PRD** descarta los turnos de esa edición y recupera el estado previo.
5. Añade las preferencias técnicas en la conversación. Revisa **Decisiones técnicas vigentes** y corrige en el chat las interpretaciones que lo necesiten.
6. Pulsa **Generar documento técnico**. Si falta el índice, se preparará automáticamente: la creación de embeddings puede tardar y consumir cuota de Google. Revisa las fuentes y descarga los documentos desde el panel de resultados.
7. Para exportar las historias, pulsa **Generar CSV de historias** y después descarga el archivo desde el panel de resultados.

La API key se usa para las llamadas a Gemini y a su modelo de embeddings. No la incluyas en el código, en la documentación ni en Git.

## Ejecutar localmente

Desde la carpeta del proyecto, en PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Streamlit indicará la dirección local de la aplicación (normalmente `http://localhost:8501`). El índice se prepara automáticamente cuando se necesita; también puedes reconstruirlo ejecutando `python indexador.py` desde la carpeta del proyecto. El script solicita la clave de forma oculta si no está definida en `GOOGLE_API_KEY`.

## Propuesta técnica

Al generar la propuesta técnica, SpecLab consulta las fichas de referencia y muestra las fuentes utilizadas. Si todavía no hay un índice preparado, la aplicación lo crea automáticamente; esta operación puede tardar y consumir cuota de Google. Si cambias las fichas y quieres reflejarlo en el índice existente, reconstrúyelo con `python indexador.py`.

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
