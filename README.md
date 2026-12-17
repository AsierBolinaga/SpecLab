# SpecLab

SpecLab es un asistente conversacional que transforma una idea de software en un PRD y una propuesta técnica apoyada por un corpus de fichas Markdown. Permite revisar las fuentes utilizadas y descargar los resultados. Está pensado para ayudar a planificar un producto; no genera el código de ese producto ni se conecta a Jira.

## Funcionalidad

1. Conversar para concretar la idea y los requisitos del producto.
2. Generar un PRD con objetivos, casos de uso e historias de usuario.
3. Recoger preferencias y restricciones técnicas en el mismo hilo.
4. Recuperar fragmentos relevantes del corpus y generar una propuesta técnica con fuentes.
5. Descargar el PRD y el documento técnico en Markdown, y las historias de usuario en CSV.

## Cómo usar SpecLab

La aplicación está disponible en [ab-speclab.streamlit.app](https://ab-speclab.streamlit.app).

1. Introduce una API key de Google en la barra lateral y selecciona el modelo.
2. Describe el producto en el chat y continúa la conversación para concretar sus requisitos.
3. Pulsa **Generar PRD** cuando esté disponible.
4. Si necesitas corregirlo, pulsa **Modificar PRD**, explica el cambio en el chat y vuelve a generar el PRD. La versión anterior permanece disponible hasta que se genere otra válida.
5. Añade las preferencias técnicas en la conversación.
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

## Corpus y recuperación técnica

La carpeta `corpus/` contiene 46 fichas Markdown sobre tecnologías y áreas de desarrollo. Se cargan como texto UTF-8 conservando su formato Markdown y se dividen en fragmentos de hasta 1000 caracteres con 200 caracteres de solapamiento. Cada fragmento conserva la ruta de origen y su posición para poder mostrar las fuentes.

El indexador genera embeddings con `gemini-embedding-001` y los guarda en ChromaDB, en `chroma_db/`. Al crear una propuesta técnica, SpecLab recupera hasta K fragmentos (3 por defecto) relacionados con el PRD y las preferencias del usuario. La consulta al corpus ocurre al pedir el documento técnico, no en cada turno de conversación.

En Streamlit Community Cloud, el índice se guarda en el almacenamiento local del despliegue. Si ese almacenamiento se recrea y el índice desaparece, se volverá a preparar automáticamente al generar el documento técnico. Si cambias el corpus o quieres actualizar un índice creado con el cargador Markdown anterior, es necesario reconstruirlo; la detección de cambios no es automática.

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

## Tecnologías

- **Streamlit**: interfaz web y estado de cada sesión.
- **LangChain**: prompts, cadenas y conexión con los modelos.
- **Google Gemini**: conversación, generación estructurada y embeddings.
- **Pydantic**: validación de la estructura del PRD y la propuesta técnica.
- **ChromaDB**: almacenamiento y búsqueda vectorial del corpus.
- **TextLoader de LangChain Community**: carga de los documentos Markdown en UTF-8.

## Estructura principal

| Ruta | Contenido |
|---|---|
| `app.py` | Aplicación e interfaz Streamlit. |
| `config.py` | Rutas y parámetros compartidos. |
| `prompts.py` | Instrucciones para conversación y generación. |
| `cadenas.py` | Cadenas de LangChain. |
| `esquemas.py` | Modelos de datos para PRD y documento técnico. |
| `indexador.py` | Carga, fragmentación e indexación del corpus. |
| `rag.py` | Recuperación de fragmentos y fuentes. |
| `exportadores.py` | Exportación a Markdown y CSV. |
| `corpus/` | Fichas técnicas de referencia. |
