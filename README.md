# SpecLab

SpecLab es un asistente conversacional para convertir una idea de producto de software en documentación útil para planificar su desarrollo. El proyecto forma parte de una práctica de Procesamiento del Lenguaje Natural: combina una conversación guiada con generación de documentos y, en la versión completa, consulta de un corpus técnico.

## Qué permitirá hacer

1. Aclarar la idea del producto mediante una conversación.
2. Generar un PRD con objetivos, casos de uso e historias de usuario.
3. Recoger preferencias técnicas en el mismo hilo.
4. Proponer un documento técnico apoyado por las fichas del corpus y mostrar sus fuentes.
5. Descargar el PRD y el documento técnico en Markdown, y las historias de usuario en CSV.

El objetivo es producir documentación para que una persona o un equipo implemente el producto. SpecLab no genera el código de ese producto ni se conecta a Jira.

## Estado actual

La aplicación está en desarrollo por fases. La conversación ya está conectada con Gemini; permite generar y validar un PRD estructurado y, después, recoger preferencias técnicas en el mismo hilo. Al solicitar el documento técnico, recupera fragmentos del corpus, genera una propuesta estructurada y muestra las fuentes utilizadas. El panel de resultados permite descargar el PRD y el documento técnico como Markdown, además de exportar las historias de usuario a CSV.

## Ejecutar localmente

Desde la carpeta del proyecto, en PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

La aplicación se abrirá en la dirección local que indique Streamlit (normalmente `http://localhost:8501`). En la barra lateral se puede introducir la API key de Google y elegir el modelo. El campo de clave la oculta visualmente, pero no la guarda en un lugar seguro: no la incluyas en el código ni en Git. Para un despliegue habrá que configurarla mediante el mecanismo de secretos del proveedor.

## Tecnologías previstas

- **Streamlit** para la interfaz web y el estado temporal de cada sesión.
- **LangChain** para las cadenas de conversación, prompts y conexión con Gemini.
- **Google Gemini** como modelo de lenguaje y proveedor de embeddings.
- **Pydantic** para validar la estructura de los documentos generados.
- **ChromaDB** para almacenar y consultar los embeddings del corpus.
- **Unstructured** para cargar los documentos Markdown.

## Corpus técnico

La carpeta `corpus/` contiene 46 fichas Markdown sobre tecnologías y áreas de desarrollo. Para preparar el índice local, ejecuta `python indexador.py` desde la carpeta del proyecto. El programa solicita la API key de Google de forma oculta en la terminal si no está definida en `GOOGLE_API_KEY`. La colección persistente se guarda en `chroma_db/`; cada reindexación se prepara y comprueba antes de sustituir la colección vigente.

Los documentos se cargan como Markdown, se fragmentan en bloques de hasta 1000 caracteres con 200 caracteres de solapamiento y cada fragmento conserva la ruta relativa de origen y su posición dentro del archivo. Estos tamaños son parámetros de implementación, no valores fijados por el enunciado de la práctica. La consulta del corpus se hace al generar el documento técnico, no en cada turno de conversación. Las fuentes recuperadas fundamentan la propuesta; si el corpus no aporta evidencia suficiente, las decisiones pendientes deben quedar explícitas.

## Estructura principal

| Ruta | Contenido |
|---|---|
| `app.py` | Aplicación e interfaz Streamlit. |
| `config.py` | Rutas y parámetros compartidos. |
| `prompts.py` | Prompts de conversación y generación. |
| `cadenas.py` | Cadenas de LangChain. |
| `esquemas.py` | Modelos de datos para PRD y documento técnico. |
| `indexador.py` | Preparación e indexación del corpus. |
| `rag.py` | Recuperación de fragmentos y fuentes. |
| `exportadores.py` | Exportación a Markdown y CSV. |
| `corpus/` | Fichas técnicas de referencia. |

Los módulos se completarán progresivamente. Consulta el historial de cambios y la guía de desarrollo situada fuera del repositorio para conocer las fases, las decisiones y su relación con los contenidos de la asignatura.
