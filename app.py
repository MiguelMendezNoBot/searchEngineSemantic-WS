import streamlit as st
from owlready2 import *
import os
from dbpedia_connector import DBpediaConnector, DBpediaOffline
from translations import get_translation, get_current_language, set_language, LANGUAGES

try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    requests = None
    REQUESTS_AVAILABLE = False

try:
    from SPARQLWrapper import SPARQLWrapper, JSON
    SPARQL_AVAILABLE = True
except ImportError:
    SPARQLWrapper = None
    SPARQL_AVAILABLE = False

from urllib.parse import quote

# Initialize language in session state
if 'language' not in st.session_state:
    st.session_state['language'] = 'es'

# ==================== CONFIGURACIÓN ====================
st.set_page_config(
    page_title="Buscador Semántico de Criptomonedas",
    page_icon="🔍",
    layout="wide"
)

# ==================== ESTILOS CSS ====================
st.markdown("""
    <style>
    .main {
        padding-top: 2rem;
    }
    .stAlert {
        margin-top: 1rem;
    }
    h1 {
        color: #1f77b4;
    }
    .resultado-box {
        background-color: #f0f2f6;
        padding: 1rem;
        border-radius: 0.5rem;
        margin: 0.5rem 0;
    }
    .dbpedia-box {
        background-color: #e8f4f8;
        padding: 1rem;
        border-radius: 0.5rem;
        margin: 1rem 0;
        border-left: 4px solid #1f77b4;
    }
    </style>
""", unsafe_allow_html=True)

# ==================== TÍTULO ====================
st.title(get_translation("title", get_current_language()))
st.markdown(get_translation("subtitle", get_current_language()))
st.markdown("---")

# ==================== INICIALIZAR CONECTORES ====================
@st.cache_resource
def inicializar_dbpedia():
    """Inicializa el conector de DBpedia"""
    return DBpediaConnector()

@st.cache_resource
def inicializar_cache():
    """Inicializa el cache offline"""
    return DBpediaOffline()

dbpedia = inicializar_dbpedia()
cache_offline = inicializar_cache()

# Verificar conexión
conexion_online = dbpedia.is_online()

# ==================== FUNCIONES ====================

def obtener_archivos_owl():
    """Obtiene lista de archivos OWL disponibles en la carpeta archivos_OWL"""
    carpeta_owl = os.path.join(os.path.dirname(__file__), "archivos_OWL")
    if not os.path.exists(carpeta_owl):
        return []
    
    archivos = [f for f in os.listdir(carpeta_owl) if f.endswith('.owl')]
    return archivos

@st.cache_resource
def cargar_ontologia(archivo):
    """Cargar la ontología OWL"""
    try:
        carpeta_owl = os.path.join(os.path.dirname(__file__), "archivos_OWL")
        ruta_completa = os.path.abspath(os.path.join(carpeta_owl, archivo))
        onto = get_ontology(f"file://{ruta_completa}").load()
        return onto, None
    except Exception as e:
        return None, str(e)

def mostrar_info_individuo(individuo):
    """Mostrar información detallada de un individuo"""
    lang = get_current_language()

    # Get label in current language or default
    labels = individuo.label
    label = None
    for lbl in labels:
        if hasattr(lbl, 'lang') and lbl.lang == lang:
            label = lbl
            break
    if not label and labels:
        label = labels[0]
    display_name = str(label) if label else individuo.name

    st.markdown(f"### 📄 {display_name}")

    # Mostrar tipos/clases
    tipos = [cls.name for cls in individuo.is_a if hasattr(cls, 'name')]
    if tipos:
        st.write(f"{get_translation('type', lang)} {', '.join(tipos)}")

    # Mostrar propiedades
    propiedades_encontradas = False
    for prop in individuo.get_properties():
        valores = prop[individuo]
        if valores:
            propiedades_encontradas = True
            if isinstance(valores, list):
                valores_str = ", ".join([str(v) for v in valores])
            else:
                valores_str = str(valores)
            st.write(f"**{prop.name}:** {valores_str}")

    if not propiedades_encontradas:
        st.info(get_translation("no_properties", lang))

    st.markdown("---")

def buscar_en_dbpedia(termino, limite=10, lang="en"):
    """Buscar entidades relacionadas con criptomonedas en DBpedia usando SPARQL queries"""
    if not SPARQL_AVAILABLE:
        return [], "SPARQLWrapper no está instalado. Instala SPARQLWrapper para usar búsquedas en DBpedia."

    def execute_query(query_lang):
        sparql = SPARQLWrapper("https://dbpedia.org/sparql")
        sparql.setReturnFormat(JSON)

        # Query filtrada para criptomonedas y conceptos relacionados
        query = f"""
        PREFIX dbo: <http://dbpedia.org/ontology/>
        PREFIX dbr: <http://dbpedia.org/resource/>
        PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
        PREFIX dct: <http://purl.org/dc/terms/>

        SELECT DISTINCT ?entity ?label ?comment_lang ?comment_en ?thumbnail
        WHERE {{
            ?entity rdfs:label ?label .
            OPTIONAL {{ ?entity rdfs:comment ?comment_lang . FILTER(LANG(?comment_lang) = "{query_lang}") }}
            OPTIONAL {{ ?entity rdfs:comment ?comment_en . FILTER(LANG(?comment_en) = "en") }}
            OPTIONAL {{ ?entity dbo:thumbnail ?thumbnail }}
            FILTER(LANG(?label) = "{query_lang}")
            FILTER(REGEX(?label, "{termino}", "i"))

            # Filtrar solo conceptos relacionados con criptomonedas
            {{
                ?entity dct:subject ?subject .
                FILTER(
                    REGEX(STR(?subject), "Cryptocurrencies", "i") ||
                    REGEX(STR(?subject), "Blockchain", "i") ||
                    REGEX(STR(?subject), "Digital_currencies", "i") ||
                    REGEX(STR(?subject), "Cryptocurrency_exchanges", "i") ||
                    REGEX(STR(?subject), "Bitcoin", "i") ||
                    REGEX(STR(?subject), "Ethereum", "i")
                )
            }}
            UNION
            {{
                ?entity rdf:type ?type .
                FILTER(
                    REGEX(STR(?type), "Cryptocurrency", "i") ||
                    REGEX(STR(?type), "DigitalCurrency", "i") ||
                    REGEX(STR(?type), "Blockchain", "i")
                )
            }}
        }}
        ORDER BY ?label
        LIMIT {limite}
        """

        sparql.setQuery(query)
        results = sparql.query().convert()

        entidades = []
        for result in results["results"]["bindings"]:
            comment_lang = result.get('comment_lang', {}).get('value', '')
            comment_en = result.get('comment_en', {}).get('value', '')
            comment_value = comment_lang or comment_en or ''
            entidad = {
                'uri': result['entity']['value'],
                'label': result['label']['value'],
                'comment': comment_value[:300] + "..." if len(comment_value) > 300 else comment_value,
                'thumbnail': result.get('thumbnail', {}).get('value', None),
            }
            entidades.append(entidad)

        return entidades

    try:
        # Try with selected language
        entidades = execute_query(lang)
        if entidades:
            return entidades, None

        # Fallback to English if no results
        entidades = execute_query("en")
        return entidades, None

    except Exception as e:
        return [], f"Error connecting to DBpedia: {str(e)}"


# URL DBPEDIA CON IDIOMA
def construir_url_dbpedia(uri: str, lang: str) -> str:
    """
    Convierte:
        http://dbpedia.org/resource/Bitcoin
    en:
        https://dbpedia.org/page/Bitcoin?lang=es (o en, según lang)
    """
    if not uri:
        return ""

    pagina = uri.replace(
        "http://dbpedia.org/resource/",
        "https://dbpedia.org/page/"
    )
    return f"{pagina}?lang={lang}"


# def mostrar_info_dbpedia(entidad, index):
#     """Mostrar información detallada de una entidad DBpedia"""
#     lang = get_current_language()
#     st.markdown(f"### 🌐 {entidad['label']}")

#     # Thumbnail si existe
#     if entidad.get('thumbnail'):
#         try:
#             st.image(entidad['thumbnail'], width=150)
#         except:
#             st.warning("No se pudo cargar la imagen")

#     # Descripción
#     comment = entidad.get('comment', '')
#     if not comment:
#         comment = get_translation("no_description", lang)
#     st.write(f"{get_translation('description', lang)} {comment}")

#     # URI de DBpedia
#     st.write(f"{get_translation('dbpedia_uri', lang)} [{entidad['uri']}]({entidad['uri']})")

#     st.markdown("---")

def mostrar_info_dbpedia(entidad, index):
    """Mostrar información detallada de una entidad DBpedia"""
    lang = get_current_language()
    st.markdown(f"### 🌐 {entidad['label']}")

    # Thumbnail si existe
    if entidad.get('thumbnail'):
        try:
            st.image(entidad['thumbnail'], width=150)
        except:
            st.warning("No se pudo cargar la imagen")

    # Descripción
    comment = entidad.get('comment', '')
    if not comment:
        comment = get_translation("no_description", lang)
    st.write(f"{get_translation('description', lang)} {comment}")

    # URI de DBpedia (versión vieja sin idioma)
    # st.write(f"{get_translation('dbpedia_uri', lang)} [{entidad['uri']}]({entidad['uri']})")

    # 🔗 Nueva versión: link adaptado al idioma actual
    url_dbpedia = construir_url_dbpedia(entidad['uri'], lang)
    st.write(f"{get_translation('dbpedia_uri', lang)} [{entidad['uri']}]({url_dbpedia})")

    st.markdown("---")


# ==================== SIDEBAR ====================
lang = get_current_language()
st.sidebar.header(get_translation("config", lang))

# Estado de conexión
if conexion_online:
    st.sidebar.success(get_translation("connected", lang))
else:
    st.sidebar.warning(get_translation("offline", lang))

# Obtener archivos OWL disponibles
archivos_disponibles = obtener_archivos_owl()

if not archivos_disponibles:
    st.sidebar.error(get_translation("no_owl_files", lang))
    st.error(f"""
    ### ⚠️ {get_translation("no_owl_files", lang)}

    {get_translation("solution", lang)}
    1. {get_translation("solution1", lang)}
    2. {get_translation("solution2", lang)}
    3. {get_translation("solution3", lang)}
    """)
    st.stop()

# Selector de archivo OWL
archivo_owl = st.sidebar.selectbox(
    get_translation("select_owl", lang),
    archivos_disponibles,
    help=get_translation("owl_help", lang)
)

# Botón para recargar
if st.sidebar.button(get_translation("reload", lang)):
    st.cache_resource.clear()

# Intentar cargar
onto, error = cargar_ontologia(archivo_owl)

if error:
    st.sidebar.error(f"❌ {get_translation('error_loading', lang)} {error}")
    st.error(f"""
    ### ⚠️ {get_translation("loading_error", lang)}

    {get_translation("error", lang)} {error}

    {get_translation("solutions", lang)}
    1. {get_translation("solution1_load", lang)}
    2. {get_translation("solution2_load", lang)}
    3. {get_translation("solution3_load", lang)}
    """)
    st.stop()
else:
    st.sidebar.success(get_translation("loaded", lang))

    # Estadísticas
    num_clases = len(list(onto.classes()))
    num_propiedades = len(list(onto.properties()))
    num_individuos = len(list(onto.individuals()))

    st.sidebar.markdown(get_translation("statistics", lang))
    st.sidebar.metric(get_translation("classes", lang), num_clases)
    st.sidebar.metric(get_translation("properties", lang), num_propiedades)
    st.sidebar.metric(get_translation("individuals", lang), num_individuos)

# Modo de búsqueda
st.sidebar.markdown("---")
modo_busqueda = st.sidebar.radio(
    get_translation("search_mode", lang),
    [get_translation("local", lang), get_translation("dbpedia", lang), get_translation("hybrid", lang)],
    help=get_translation("mode_help", lang)
)

st.sidebar.markdown("---")
st.sidebar.markdown(get_translation("help", lang))
st.sidebar.info(get_translation("help_text", lang))

# ==================== TIPO DE BÚSQUEDA ====================
tipo_busqueda = st.radio(
    get_translation("search_type", lang),
    [get_translation("by_name", lang), get_translation("by_class", lang), get_translation("explore", lang)],
    horizontal=True
)

st.markdown("---")

# ==================== BÚSQUEDA POR NOMBRE ====================
if tipo_busqueda == get_translation("by_name", lang):
    st.subheader(get_translation("search_subheader", lang))

    col1, col2 = st.columns([3, 1])
    with col1:
        termino = st.text_input(
            get_translation("enter_term", lang),
            placeholder=get_translation("placeholder", lang),
            key="busqueda_nombre"
        )
    with col2:
        st.write("")
        st.write("")
        buscar_btn = st.button(get_translation("search", lang), type="primary", use_container_width=True)

    if buscar_btn and termino:
        with st.spinner(get_translation("searching", lang)):
            resultados_locales = []
            resultados_dbpedia = []

            # Búsqueda local (si no es modo DBpedia-only)
            if modo_busqueda != get_translation("dbpedia", lang):
                for individuo in onto.individuals():
                    if termino.lower() in individuo.name.lower():
                        resultados_locales.append(individuo)

            # Búsqueda en DBpedia (si no es modo local-only)
            if modo_busqueda != get_translation("local", lang):
                entidades_dbpedia, error_dbpedia = buscar_en_dbpedia(termino, lang=get_current_language())
                if error_dbpedia:
                    st.warning(f"⚠️ Error al buscar en DBpedia: {error_dbpedia}")
                resultados_dbpedia = entidades_dbpedia

            # Mostrar resultados
            total_resultados = len(resultados_locales) + len(resultados_dbpedia)

            if total_resultados > 0:
                st.success(get_translation("results_for", lang, count=total_resultados, term=termino))
                st.markdown("---")

                # Resultados locales
                if resultados_locales:
                    st.markdown(get_translation("local_results", lang))
                    for ind in resultados_locales:
                        with st.container():
                            mostrar_info_individuo(ind)

                # Resultados DBpedia
                if resultados_dbpedia:
                    st.markdown(get_translation("dbpedia_results", lang))
                    for idx, entidad in enumerate(resultados_dbpedia):
                        with st.container():
                            mostrar_info_dbpedia(entidad, idx)

            else:
                st.warning(get_translation("no_results", lang, term=termino))
                if modo_busqueda == get_translation("local", lang):
                    st.info(get_translation("try_other", lang))
                elif modo_busqueda == get_translation("dbpedia", lang):
                    st.info(get_translation("try_crypto", lang))
                else:
                    st.info(get_translation("try_both", lang))

# ==================== BÚSQUEDA POR CLASE ====================
elif tipo_busqueda == get_translation("by_class", lang):
    st.subheader(get_translation("class_subheader", lang))

    if modo_busqueda == get_translation("local", lang) or modo_busqueda == get_translation("hybrid", lang):
        # Obtener lista de clases locales
        clases = sorted([cls.name for cls in onto.classes() if hasattr(cls, 'name')])

        if not clases:
            st.warning(get_translation("no_classes", lang))
            if modo_busqueda == get_translation("local", lang):
                st.stop()

        col1, col2 = st.columns([3, 1])
        with col1:
            clase_seleccionada = st.selectbox(
                get_translation("select_class", lang),
                clases,
                key="clase_select"
            )
        with col2:
            st.write("")
            st.write("")
            buscar_clase_btn = st.button(get_translation("list_instances", lang), type="primary", use_container_width=True)

        if buscar_clase_btn and clase_seleccionada:
            with st.spinner(f"Buscando instancias de {clase_seleccionada}..."):
                try:
                    clase = onto.search_one(iri=f"*{clase_seleccionada}")
                    if clase is None:
                        clase = onto.search_one(label=clase_seleccionada)
                    if clase is None:
                        for c in onto.classes():
                            if c.name == clase_seleccionada:
                                clase = c
                                break

                    if clase:
                        instancias = list(clase.instances())
                    else:
                        st.error(f"No se pudo encontrar la clase '{clase_seleccionada}'")
                        instancias = []

                    if instancias:
                        st.success(f"✅ Se encontraron **{len(instancias)}** instancias de la clase '{clase_seleccionada}':")
                        st.markdown("---")

                        # Mostrar en columnas si hay muchas
                        if len(instancias) > 3:
                            cols = st.columns(2)
                            for idx, inst in enumerate(instancias):
                                with cols[idx % 2]:
                                    with st.container():
                                        mostrar_info_individuo(inst)
                        else:
                            for inst in instancias:
                                mostrar_info_individuo(inst)
                    else:
                        st.info(f"ℹ️ No hay instancias definidas para la clase '{clase_seleccionada}'")
                        st.markdown("""
                        **Esto puede significar:**
                        - La clase existe pero aún no tiene individuos
                        - Necesitas poblar tu ontología con más datos
                        """)

                except Exception as e:
                    st.error(f"❌ Error al buscar instancias: {e}")

    if modo_busqueda == "🌐 DBpedia" or modo_busqueda == "🔄 Híbrido (Local + DBpedia)":
        if modo_busqueda == "🌐 DBpedia":
            st.markdown("---")

        # Búsqueda por tipo en DBpedia
        tipos_dbpedia = [
            "Cryptocurrency", "Blockchain", "Digital_currency",
            "Cryptocurrency_exchange"
        ]

        col1, col2 = st.columns([3, 1])
        with col1:
            tipo_seleccionado = st.selectbox(
                "Seleccione un tipo en DBpedia:",
                tipos_dbpedia,
                key="tipo_dbpedia_select"
            )
        with col2:
            st.write("")
            st.write("")
            buscar_tipo_btn = st.button("🌐 Buscar en DBpedia", type="primary", use_container_width=True)

        if buscar_tipo_btn and tipo_seleccionado:
            if not SPARQL_AVAILABLE:
                st.error("SPARQLWrapper no está instalado. Instala SPARQLWrapper para buscar en DBpedia.")
            else:
                with st.spinner(f"Buscando entidades de tipo '{tipo_seleccionado}' en DBpedia..."):
                    try:
                        # Usar SPARQL query para buscar por tipo
                        sparql = SPARQLWrapper("https://dbpedia.org/sparql")
                        sparql.setReturnFormat(JSON)

                        query = f"""
                        PREFIX dbo: <http://dbpedia.org/ontology/>
                        PREFIX dbr: <http://dbpedia.org/resource/>
                        PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
                        PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>

                        SELECT DISTINCT ?entity ?label ?comment_lang ?comment_en ?thumbnail
                        WHERE {{
                            ?entity rdf:type dbo:{tipo_seleccionado} .
                            ?entity rdfs:label ?label .
                            OPTIONAL {{ ?entity rdfs:comment ?comment_lang . FILTER(LANG(?comment_lang) = "{get_current_language()}") }}
                            OPTIONAL {{ ?entity rdfs:comment ?comment_en . FILTER(LANG(?comment_en) = "en") }}
                            OPTIONAL {{ ?entity dbo:thumbnail ?thumbnail }}
                            FILTER(LANG(?label) = "{get_current_language()}")
                        }}
                        ORDER BY ?label
                        LIMIT 20
                        """

                        sparql.setQuery(query)
                        results = sparql.query().convert()

                        entidades = []
                        for result in results["results"]["bindings"]:
                            comment_lang = result.get('comment_lang', {}).get('value', '')
                            comment_en = result.get('comment_en', {}).get('value', '')
                            comment_value = comment_lang or comment_en or ''
                            entidad = {
                                'uri': result['entity']['value'],
                                'label': result['label']['value'],
                                'comment': comment_value[:300] + "..." if len(comment_value) > 300 else comment_value,
                                'thumbnail': result.get('thumbnail', {}).get('value', None),
                            }
                            entidades.append(entidad)

                        if entidades:
                            st.success(f"✅ Se encontraron **{len(entidades)}** entidades de tipo '{tipo_seleccionado}' en DBpedia:")
                            st.markdown("---")

                            for idx, entidad in enumerate(entidades):
                                with st.container():
                                    mostrar_info_dbpedia(entidad, idx)
                        else:
                            st.info(f"ℹ️ No se encontraron entidades de tipo '{tipo_seleccionado}' en DBpedia")

                    except requests.exceptions.Timeout:
                        st.error("La consulta excedió el tiempo límite.")
                    except requests.exceptions.RequestException as e:
                        st.error(f"❌ Error de conexión con DBpedia: {str(e)}")
                    except Exception as e:
                        st.error(f"❌ Error al buscar en DBpedia: {e}")

# ==================== EXPLORAR ONTOLOGÍA ====================
else:  # Explorar ontología
    st.subheader("🗂️ Explorar datos")

    if modo_busqueda == "🏠 Local (Ontología)":
        # Tabs para organizar ontología local
        tab1, tab2, tab3 = st.tabs(["📚 Clases", "🔗 Propiedades", "📄 Todos los individuos"])

        with tab1:
            st.markdown("### 📚 Clases disponibles en la ontología")
            clases = sorted([cls.name for cls in onto.classes() if hasattr(cls, 'name')])

            if clases:
                # Mostrar en columnas
                cols = st.columns(3)
                for idx, cls_name in enumerate(clases):
                    with cols[idx % 3]:
                        st.markdown(f"- **{cls_name}**")
            else:
                st.info("No hay clases definidas")

        with tab2:
            st.markdown("### 🔗 Propiedades definidas")

            data_props = [p.name for p in onto.data_properties() if hasattr(p, 'name')]
            object_props = [p.name for p in onto.object_properties() if hasattr(p, 'name')]

            col1, col2 = st.columns(2)

            with col1:
                st.markdown("#### 📊 Data Properties")
                if data_props:
                    for prop in sorted(data_props):
                        st.markdown(f"- {prop}")
                else:
                    st.info("No hay data properties definidas")

            with col2:
                st.markdown("#### 🔗 Object Properties")
                if object_props:
                    for prop in sorted(object_props):
                        st.markdown(f"- {prop}")
                else:
                    st.info("No hay object properties definidas")

        with tab3:
            st.markdown("### 📄 Todos los individuos")
            individuos = list(onto.individuals())

            if individuos:
                st.info(f"Total de individuos: {len(individuos)}")

                # Búsqueda rápida dentro de individuos
                filtro = st.text_input("🔍 Filtrar individuos:", placeholder="Escribe para filtrar...")

                individuos_filtrados = individuos
                if filtro:
                    individuos_filtrados = [ind for ind in individuos if filtro.lower() in ind.name.lower()]

                if individuos_filtrados:
                    # Mostrar en columnas
                    if len(individuos_filtrados) > 4:
                        cols = st.columns(2)
                        for idx, ind in enumerate(sorted(individuos_filtrados, key=lambda x: x.name)):
                            with cols[idx % 2]:
                                with st.container():
                                    mostrar_info_individuo(ind)
                    else:
                        for ind in sorted(individuos_filtrados, key=lambda x: x.name):
                            mostrar_info_individuo(ind)
                else:
                    st.warning("No se encontraron individuos con ese filtro")
            else:
                st.warning("⚠️ No hay individuos en la ontología")
                st.markdown("""
                ### ¿Qué hacer?

                Tu ontología tiene clases pero no tiene instancias (individuos). Para poblarla:

                1. **Opción 1:** Agregar individuos manualmente en Protégé
                2. **Opción 2:** Usar scripts para generar instancias automáticamente
                """)

    elif modo_busqueda == "🌐 DBpedia":
        st.markdown("### 🌐 Explorar DBpedia - Entidades relacionadas con criptomonedas")

        # Categorías para explorar
        categorias = {
            "Cryptocurrency": "Criptomonedas",
            "Blockchain": "Tecnología Blockchain",
            "Digital_currency": "Monedas digitales",
            "Cryptocurrency_exchange": "Exchanges de Criptomonedas"
        }

        # Tabs para diferentes categorías
        tabs = st.tabs(list(categorias.values()))

        for idx, (tipo, nombre) in enumerate(categorias.items()):
            with tabs[idx]:
                st.markdown(f"### {nombre}")

                if st.button(f"🔍 Explorar {nombre.lower()}", key=f"explore_{tipo}"):
                    if not SPARQL_AVAILABLE:
                        st.error("SPARQLWrapper no está instalado. Instala SPARQLWrapper para explorar DBpedia.")
                    else:
                        with st.spinner(f"Buscando entidades de tipo {nombre.lower()}..."):
                            try:
                                # Usar SPARQL query para explorar por tipo
                                sparql = SPARQLWrapper("https://dbpedia.org/sparql")
                                sparql.setReturnFormat(JSON)

                                query = f"""
                                PREFIX dbo: <http://dbpedia.org/ontology/>
                                PREFIX dbr: <http://dbpedia.org/resource/>
                                PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
                                PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>

                                SELECT DISTINCT ?entity ?label ?comment_lang ?comment_en
                                WHERE {{
                                    ?entity rdf:type dbo:{tipo} .
                                    ?entity rdfs:label ?label .
                                    OPTIONAL {{ ?entity rdfs:comment ?comment_lang . FILTER(LANG(?comment_lang) = "{get_current_language()}") }}
                                    OPTIONAL {{ ?entity rdfs:comment ?comment_en . FILTER(LANG(?comment_en) = "en") }}
                                    FILTER(LANG(?label) = "{get_current_language()}")
                                }}
                                ORDER BY ?label
                                LIMIT 15
                                """

                                sparql.setQuery(query)
                                results = sparql.query().convert()

                                entidades = []
                                for result in results["results"]["bindings"]:
                                    comment_lang = result.get('comment_lang', {}).get('value', '')
                                    comment_en = result.get('comment_en', {}).get('value', '')
                                    comment_value = comment_lang or comment_en or ''
                                    entidad = {
                                        'uri': result['entity']['value'],
                                        'label': result['label']['value'],
                                        'comment': comment_value[:200] + "..." if len(comment_value) > 200 else comment_value
                                    }
                                    entidades.append(entidad)

                                if entidades:
                                    for entidad in entidades:
                                        with st.container():
                                            st.markdown(f"**{entidad['label']}**")
                                            st.write(entidad['comment'])
                                            #st.markdown(f"[🔗 Ver en DBpedia]({entidad['uri']})")
                                            url_dbpedia = construir_url_dbpedia(entidad['uri'], get_current_language())
                                            st.markdown(f"[🔗 Ver en DBpedia]({url_dbpedia})")
                                            st.markdown("---")
                                else:
                                    st.info(f"No se encontraron entidades de tipo {nombre.lower()}")

                            except requests.exceptions.Timeout:
                                st.error("La consulta excedió el tiempo límite.")
                            except requests.exceptions.RequestException as e:
                                st.error(f"❌ Error de conexión con DBpedia: {str(e)}")
                            except Exception as e:
                                st.error(f"❌ Error al explorar DBpedia: {e}")

    else:  # Híbrido
        col1, col2 = st.columns(2)

        with col1:
            st.markdown("### 🏠 Ontología Local")
            num_clases = len(list(onto.classes()))
            num_individuos = len(list(onto.individuals()))
            st.metric("Clases", num_clases)
            st.metric("Individuos", num_individuos)

        with col2:
            st.markdown("### 🌐 DBpedia")
            st.metric("Fuente", "Online")

        st.markdown("---")
        st.info("💡 Usa los otros tipos de búsqueda para explorar datos específicos de ambos orígenes")

# ==================== LANGUAGE SWITCHER ====================
st.markdown("---")
col1, col2, col3 = st.columns([1, 1, 1])
with col3:
    st.markdown("### 🌐 " + get_translation("language", get_current_language()))
    def change_language():
        lang = st.session_state.floating_lang_selector
        set_language(lang)
        st.rerun()

    floating_lang = st.selectbox(
        get_translation("select_language", get_current_language()),
        options=list(LANGUAGES.keys()),
        format_func=lambda x: LANGUAGES[x],
        index=list(LANGUAGES.keys()).index(get_current_language()),
        key="floating_lang_selector",
        on_change=change_language,
        label_visibility="collapsed"
    )

# ==================== FOOTER ====================
st.markdown("---")
st.markdown(get_translation("footer", get_current_language()), unsafe_allow_html=True)