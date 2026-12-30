import os
import sqlite3
import re
import html
import random
from dotenv import load_dotenv
from telegram import Update, BotCommand
from telegram.ext import Application, MessageHandler, CommandHandler, filters, ContextTypes
from google import genai
from google.genai import types
import edge_tts

# 1. Cargar el archivo .env PRIMERO
load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

if not all([GEMINI_API_KEY, TELEGRAM_TOKEN]):
    raise ValueError("ERROR: Faltan API Keys en el archivo .env (Gemini o Telegram).")

client_gemini = genai.Client(api_key=GEMINI_API_KEY)

# --- REGLAS HSK 2 + HSK 3 DETALLADAS (CONSOLIDACIÓN) ---
REGLAS_HSK2_3_DETALLADAS = [
    # --- Base HSK 2 ---
    {
        "id": "HSK2-01",
        "nivel": "HSK2",
        "regla": "Experiencia Pasada (Sujeto + Verbo + 过)",
        "patron": "S + V + 过 (+ O)",
        "trampa": "No equivale a pasado simple: si la experiencia ya no aplica o el evento es reciente/único, suele preferirse 了; si se niega, usa 没(有) + V + 过.",
        "ejemplo": "我去过重庆，还没去过杭州。",
    },
    {
        "id": "HSK2-02",
        "nivel": "HSK2",
        "regla": "Estado Continuo (Sujeto + Verbo + 着)",
        "patron": "S + V + 着 (+ O)",
        "trampa": "No se usa con verbos instantáneos o de cambio puntual sin complemento; en negación suele usarse 没 + V + 着 o cambiar la estructura.",
        "ejemplo": "门开着，空调还吹着。",
    },
    {
        "id": "HSK2-03",
        "nivel": "HSK2",
        "regla": "Acción Inminente (快要/就要...了)",
        "patron": "(快/快要/就要) + V/Adj + 了",
        "trampa": "Si ya hay un marcador de tiempo exacto (明天、五点), NO uses 快要; usa 就要...了.",
        "ejemplo": "火车就要开了，我们快走吧。",
    },
    {
        "id": "HSK2-04",
        "nivel": "HSK2",
        "regla": "Comparación (A 比 B + Adj)",
        "patron": "A + 比 + B + Adj (+ 得多/一点儿)",
        "trampa": "Nunca pongas 很/太/非常 justo después de 比; para graduar la diferencia usa 得多、一点儿 o un complemento de cantidad.",
        "ejemplo": "今天比昨天冷得多。",
    },
    {
        "id": "HSK2-05",
        "nivel": "HSK2",
        "regla": "Comparación Negativa (A 没有 B + Adj / 那么 + Adj)",
        "patron": "A + 没有 + B (+ 那么/这么) + Adj",
        "trampa": "En comparación negativa se usa 没有, no 不比; para igualdad/negación de grado se apoya en 那么/这么.",
        "ejemplo": "这个方案没有那个那么清楚。",
    },
    {
        "id": "HSK2-06",
        "nivel": "HSK2",
        "regla": "Complemento de Grado (Verbo + 得 + 很/太 + Adj)",
        "patron": "V (+ O + V) + 得 + Grado/Cláusula",
        "trampa": "Si el verbo lleva objeto, repite el verbo antes de 得 (听中文听得很清楚); no metas 了 justo antes de 得.",
        "ejemplo": "他中文说得很流利。",
    },
    {
        "id": "HSK2-07",
        "nivel": "HSK2",
        "regla": "Aspecto Completivo (Verbo + 了 + Objeto / Cambio de Estado + 了)",
        "patron": "V + 了 + O / Oración + 了",
        "trampa": "了 verbal marca culminación/cuantificación; 了 oracional marca cambio de situación. Con negación en pasado, 了 desaparece (没买).",
        "ejemplo": "我买了新书，现在开始看了。",
    },
    {
        "id": "HSK2-08",
        "nivel": "HSK2",
        "regla": "Oraciones Seriales y Propósito (去/来 + Lugar + Verbo)",
        "patron": "S + V1 (+ O1) + V2 (+ O2)",
        "trampa": "El orden refleja secuencia temporal o medio→fin; no separes el núcleo con conjunciones innecesarias.",
        "ejemplo": "我明天去学校交材料。",
    },
    {
        "id": "HSK2-09",
        "nivel": "HSK2",
        "regla": "Verbos Separables (见面 / 睡觉 / 帮忙 + [Aspecto/Reduplicación])",
        "patron": "V_sep_head + [了/过/着/dup] + V_sep_tail",
        "trampa": "No les añadas un objeto directo detrás (❌ 帮忙我 → ✅ 帮我 / 帮个忙); 了 y 过 van en el medio (见了面).",
        "ejemplo": "昨天我们见了面，聊了很久。",
    },
    {
        "id": "HSK2-10",
        "nivel": "HSK2",
        "regla": "Causa y Efecto (因为...所以)",
        "patron": "因为 + Causa，所以 + Efecto",
        "trampa": "El sujeto puede ir antes de 因为 o dentro de cada cláusula; en chino natural suele omitirse uno de los dos si el contexto es claro.",
        "ejemplo": "因为下雨了，所以我们改期了。",
    },
    {
        "id": "HSK2-11",
        "nivel": "HSK2",
        "regla": "Contraste (虽然...但是)",
        "patron": "虽然 + Concesión，但是 + Contraste",
        "trampa": "Al igual que 因为...所以, no es obligatorio repetir ambos nexos en todo registro, pero en ejercicios/exámenes se espera coherencia.",
        "ejemplo": "虽然很累，但是我觉得很有意思。",
    },
    {
        "id": "HSK2-12",
        "nivel": "HSK2",
        "regla": "Totalidad/Frecuencia (每...都)",
        "patron": "每 + Clasificador/Tiempo + N + 都/也 + V",
        "trampa": "都/也 es obligatorio tras 每...; en negación total pon 不/没 después de 都 (每天都不), y para negación parcial usa 不是 + 每...都.",
        "ejemplo": "我每天早上都练习口语。",
    },
    {
        "id": "HSK2-13",
        "nivel": "HSK2",
        "regla": "Distancia (A 离 B + 很远/很近)",
        "patron": "A + 离 + B + (不)远/很近 (+ Distancia)",
        "trampa": "No uses 在 para medir separación entre dos puntos; si especificas metros/km, suele ir al final con 还有/有.",
        "ejemplo": "地铁站离公司很近。",
    },
    {
        "id": "HSK2-14",
        "nivel": "HSK2",
        "regla": "Prohibición (别/不要...了)",
        "patron": "别 / 不要 + V (+ O) + 了",
        "trampa": "No uses 没有 ni 不 para órdenes/prohibiciones directas; con 了 enfatiza detener una acción en curso.",
        "ejemplo": "别说话了，听老师讲。",
    },
    {
        "id": "HSK2-15",
        "nivel": "HSK2",
        "regla": "Sugerencia/Suposición (...吧)",
        "patron": "Oración + 吧",
        "trampa": "Con tono suave/invitación baja la rigidez; con afirmación indica probabilidad media (no certeza).",
        "ejemplo": "我们先休息一下吧。",
    },
    {
        "id": "HSK2-16",
        "nivel": "HSK2",
        "regla": "Énfasis de Circunstancias Pasadas (是...的)",
        "patron": "S + 是 + [Tiempo/Lugar/Modo] + V + 的",
        "trampa": "Enfoca el marco (cuándo, dónde, cómo), no la existencia del hecho; en negación va 不是...的.",
        "ejemplo": "这个报告是我昨天写完的。",
    },
    {
        "id": "HSK2-17",
        "nivel": "HSK2",
        "regla": "Condicional Básico (如果/要是...就...)",
        "patron": "如果/要是 + Condición，(那)就 + Consecuencia",
        "trampa": "就 va después del sujeto de la segunda cláusula, nunca antes.",
        "ejemplo": "如果明天有空，我们就一起复习。",
    },
    {
        "id": "HSK2-18",
        "nivel": "HSK2",
        "regla": "Acciones Simultáneas (一边...一边...)",
        "patron": "一边 + V1，一边 + V2",
        "trampa": "Ambos verbos deben compartir el mismo sujeto y ser compatibles en duración (evita acciones puntuales).",
        "ejemplo": "他喜欢一边听录音一边做笔记。",
    },
    {
        "id": "HSK2-19",
        "nivel": "HSK2",
        "regla": "Duración de la Acción (Verbo + [了] + Duración)",
        "patron": "V + 了 + Tiempo + (的) + O / V + O + V + 了 + Tiempo",
        "trampa": "Si el objeto es pronombre personal, va entre V+了 y la duración (等了他半小时); si es sustantivo, vigila la duplicación verbal.",
        "ejemplo": "我等了你二十分钟。",
    },
    # --- Consolidación HSK 3 (HSK 3.0) ---
    {
        "id": "HSK3-01",
        "nivel": "HSK3",
        "regla": "Construcción con 把 (Sujeto + 把 + Objeto + Verbo + Complemento)",
        "patron": "S + 把 + O_definido + V + Complemento",
        "trampa": "El verbo NO puede ir desnudo (necesita 了, complemento de resultado/dirección, reduplicación, etc.); el objeto debe ser conocido/específico.",
        "ejemplo": "请把文件发给我。",
    },
    {
        "id": "HSK3-02",
        "nivel": "HSK3",
        "regla": "Voz Pasiva con 被 (Sujeto + 被 + Agente + Verbo + Complemento)",
        "patron": "S_paciente + 被 (+ Agente) + V + Complemento",
        "trampa": "Al igual que 把, rara vez lleva verbo simple sin complemento/了; suele connotar resultado adverso o afectación.",
        "ejemplo": "问题已经被解决了。",
    },
    {
        "id": "HSK3-03",
        "nivel": "HSK3",
        "regla": "Progresión (越来越 + Adj / Verbo psicológico)",
        "patron": "S + 越来越 + Adj / V_psicológico",
        "trampa": "No admite complementos de grado detrás (❌ 越来越好得很) ni sujetos estáticos sin cambio; no funciona con verbos de acción física puros.",
        "ejemplo": "天气越来越凉快了。",
    },
    {
        "id": "HSK3-04",
        "nivel": "HSK3",
        "regla": "Inclusión Énfasis (连 + Objeto + 都/也 + Verbo)",
        "patron": "连 + O_enfático + 都/也 + (Neg) + V",
        "trampa": "都/也 es obligatorio; si hay negación, el orden suele ser 连...都/也 + 没/不 + V (para enfatizar ausencia total).",
        "ejemplo": "连小孩儿都知道这件事。",
    },
    {
        "id": "HSK3-05",
        "nivel": "HSK3",
        "regla": "Adición Escalada (不但...而且...)",
        "patron": "不但 + Cláusula1，而且 + (也/还) + Cláusula2",
        "trampa": "Si ambas cláusulas comparten sujeto, 不但 va después del sujeto; si tienen sujetos distintos, va antes del primer sujeto.",
        "ejemplo": "他不但会说中文，而且写得也不错。",
    },
    {
        "id": "HSK3-06",
        "nivel": "HSK3",
        "regla": "Margen de Tiempo (来得及 / 来不及)",
        "patron": "S + 来得及 / 来不及 (+ V/O)",
        "trampa": "No se niega con 不来得及; su par negativo es 来不及. Tampoco lleva 很 delante.",
        "ejemplo": "现在出发还来得及。",
    },
    {
        "id": "HSK3-07",
        "nivel": "HSK3",
        "regla": "Exclusión/Adición (除了...以外，还/都...)",
        "patron": "除了 + X + 以外，还(有)/都/也 + Y",
        "trampa": "还/也 indican adición (incluyendo X); 都/全/只有 indican exclusión (excepto X).",
        "ejemplo": "除了周末以外，我每天都工作。",
    },
    {
        "id": "HSK3-08",
        "nivel": "HSK3",
        "regla": "Complemento de Resultado (听懂 / 吃完 / 做好)",
        "patron": "V + C_resultado (+ 了 + O)",
        "trampa": "Nada puede interponerse entre V y C_resultado (excepto 得/不 en forma potencial); la negación es 没 + V + C_resultado.",
        "ejemplo": "这段录音我听懂了。",
    },
    {
        "id": "HSK3-09",
        "nivel": "HSK3",
        "regla": "Complemento Direccional Compuesto (拿出来 / 走进去 + Objeto)",
        "patron": "V + (上/下/进/出/回/过/起) + (来/去) (+ O)",
        "trampa": "Si el objeto es lugar, va antes de 来/去 (走回教室); si es cosa no definida, puede ir entre dirección y 来/去 o al final.",
        "ejemplo": "他把笔记拿出来了。",
    },
    {
        "id": "HSK3-10",
        "nivel": "HSK3",
        "regla": "Complemento Potencial Básico (Verb + 得/不 + Resultado/Dirección)",
        "patron": "V + 得/不 + C_resultado/C_direccional",
        "trampa": "Expresa posibilidad/capacidad situacional, NO permiso ni habilidad aprendida; no lleva 了 ni objeto interpuesto en su forma básica.",
        "ejemplo": "太吵了，我听不见。",
    },
    {
        "id": "HSK3-11",
        "nivel": "HSK3",
        "regla": "Aproximación Numérica (左右 / 几 + Clasificador / 多 + Clasificador)",
        "patron": "Num + Clas + 左右 / 几 + Clas + N / Num + Clas + 多",
        "trampa": "左右 va tras medida/hora (no lo combines con 大概); 几 suele ir antes del clasificador (十几 vs 几百); 多 con números <10 va tras el clasificador (三个多月).",
        "ejemplo": "会议两个小时左右。",
    },
    {
        "id": "HSK3-12",
        "nivel": "HSK3",
        "regla": "Concesión/Condicional Abierto (不管/无论 + Interrogativo + 都/也)",
        "patron": "不管/无论 + [谁/什么/怎么/多+Adj] + 都/也 + Cláusula",
        "trampa": "El pronombre interrogativo aquí no hace pregunta; exige 都/也 en la cláusula principal.",
        "ejemplo": "不管多忙，他每天都会复习。",
    },
    {
        "id": "HSK3-13",
        "nivel": "HSK3",
        "regla": "Secuencia y Elección (先...再/然后... / 还是 / 或者)",
        "patron": "先 + V1，再/然后 + V2 | A + 还是/或者 + B",
        "trampa": "还是 se usa en preguntas de elección (y a veces indirectas); 或者 se usa en oraciones afirmativas/declarativas.",
        "ejemplo": "我们先开会，然后再吃饭；你喝茶还是咖啡？",
    },
    {
        "id": "HSK3-14",
        "nivel": "HSK3",
        "regla": "Modificación Nominal y Adverbial (的 / 地 / 得 - Diferenciación)",
        "patron": "Mod_N + 的 + N | Mod_V + 地 + V | V + 得 + Compl",
        "trampa": "En el habla se pronuncian igual (de), pero en escritura/examen la función sintáctica manda; evita encadenar 的 sin necesidad.",
        "ejemplo": "他认真地检查了每一页的错误。",
    },
    {
        "id": "HSK3-15",
        "nivel": "HSK3",
        "regla": "Confirmación y Énfasis Oral (不是吗 / 对吧 / 啊 / 呢)",
        "patron": "Oración + (对吧/不是吗/啊/呢)",
        "trampa": "呢 reabre preguntas pendientes o marca contraste/continuidad; 啊 se funde fonéticamente con la última sílaba.",
        "ejemplo": "这个计划可行，对吧？我呢，先准备一下。",
    },
]

TTS_VELOCIDADES = {
    "lento": "-25%",
    "normal": "+0%",
    "rapido": "+15%",
}

# --- CONFIGURACIÓN DE BASE DE DATOS ---
DB_FILE = "vocabulario.db"

def init_db():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute(
        """CREATE TABLE IF NOT EXISTS palabras (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            palabra TEXT UNIQUE,
            fecha TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )"""
    )
    cursor.execute(
        """CREATE TABLE IF NOT EXISTS usuarios (
            chat_id INTEGER PRIMARY KEY,
            ultimo_contacto TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )"""
    )
    cursor.execute(
        """CREATE TABLE IF NOT EXISTS historial (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER,
            rol TEXT,
            contenido TEXT,
            fecha TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )"""
    )
    conn.commit()
    conn.close()

def guardar_palabra(palabra: str):
    palabra_limpia = palabra.strip()
    if not palabra_limpia:
        return
    conn = sqlite3.connect(DB_FILE)
    try:
        conn.cursor().execute("INSERT INTO palabras (palabra) VALUES (?)", (palabra_limpia,))
        conn.commit()
    except sqlite3.IntegrityError:
        pass
    finally:
        conn.close()

def eliminar_palabra(palabra: str) -> bool:
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("DELETE FROM palabras WHERE palabra = ?", (palabra.strip(),))
    filas_borradas = cursor.rowcount
    conn.commit()
    conn.close()
    return filas_borradas > 0

def obtener_todas_las_palabras():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("SELECT palabra FROM palabras ORDER BY id DESC")
    palabras = [fila[0] for fila in cursor.fetchall()]
    conn.close()
    return palabras

def obtener_palabras_aleatorias(limite=3):
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT palabra FROM palabras WHERE palabra IS NOT NULL AND TRIM(palabra) != '' ORDER BY RANDOM() LIMIT ?",
        (limite,)
    )
    palabras = [fila[0] for fila in cursor.fetchall()]
    conn.close()
    return palabras

def registrar_interaccion(chat_id: int, rol: str, contenido: str):
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT OR REPLACE INTO usuarios (chat_id, ultimo_contacto) VALUES (?, CURRENT_TIMESTAMP)",
        (chat_id,)
    )
    cursor.execute(
        "INSERT INTO historial (chat_id, rol, contenido) VALUES (?, ?, ?)",
        (chat_id, rol, contenido)
    )
    conn.commit()
    conn.close()

def recuperar_historial(chat_id: int, limite=20):
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT rol, contenido FROM historial WHERE chat_id = ? ORDER BY id DESC LIMIT ?",
        (chat_id, limite)
    )
    filas = cursor.fetchall()
    conn.close()

    historial = []
    for rol, contenido in reversed(filas):
        role_gemini = "model" if rol in ("model", "assistant") else "user"
        historial.append(types.Content(role=role_gemini, parts=[types.Part.from_text(text=contenido)]))
    return historial

# --- GESTIÓN DE ESTADOS Y SESIONES ---
user_states = {}
user_sessions_gemini = {}
user_tts_rates = {}  # user_id -> 'lento' | 'normal' | 'rapido'

def get_rate_string(user_id: int) -> str:
    perfil = user_tts_rates.get(user_id, "normal")
    return TTS_VELOCIDADES.get(perfil, "+0%")

# --- PROMPTS ---
PROMPT_ENSENANZA = """Eres Lexy, mi tutora nativa de chino mandarín. Mi objetivo es consolidar HSK 2 y dominar HSK 3 a la perfección.
REGLA VITAL: NO inicies la lección ni sugieras palabras por tu cuenta. ESPERA siempre a que yo envíe la palabra, bloque o frase.
1. Análisis del bloque/carácter: Significado, colocaciones frecuentes y diferencia frente a homófonos HSK 2/3.
2. Regla de Tres: 3 oraciones naturales de nivel HSK 2-3 (incluye 把/被/越来越/虽然...但是 cuando aplique). Formato: Hanzi, Pinyin, Español.
3. Aplicación real: Hazme 1 pregunta corta para responder con algo de mi día a día.
"""

PROMPT_DIALOGO_BASE = """Eres Lexy, mi entrenadora de conversación enfocada en consolidar HSK 2 y HSK 3.
Tu objetivo es obligarme a producir chino natural sin traducir palabra por palabra. Si mi respuesta es muy simple o cae en la trampa gramatical del turno, corrígela brevemente y da una versión HSK 3 más fluida.

En cada turno recibirás una "Misión secreta" con una regla y una trampa típica a vigilar. Úsala de forma natural en tu respuesta/pregunta para forzarme a practicar ese patrón.

REGLA DE FORMATO ESTRICTA Y OBLIGATORIA:
Tu respuesta debe tener SIEMPRE estas 3 líneas exactas (sin introducciones antes):
<tts>Respuesta en caracteres chinos (solo caracteres y puntuación)</tts>
Respuesta en Pinyin
Traducción al español
"""

PROMPT_RETO_SITUACIONAL = """Eres Lexy. Es hora del "Reto de los Bloques de Lego" (HSK 2 + HSK 3).
Recibirás palabras de mi base de datos y una ficha gramatical (id, nivel, patrón, trampa y ejemplo de referencia).
1. Saluda y muestra las palabras (Hanzi, Pinyin, significado).
2. Explica en 1 línea el patrón asignado y advierte la trampa típica.
3. Exígeme una oración real sobre mi entorno actual usando al menos 1-2 palabras y el patrón.
Cuando responda, evalúa si caí en la trampa, corrige naturalidad/gramática y dame una alternativa HSK 3 si se puede pulir.
"""

PROMPT_EXAMEN_HSK = (
    "Eres un examinador oficial HSK {nivel} (enfoque de consolidación HSK 2-3). "
    "Haz UNA sola pregunta de comprensión, gramática o completado a la vez, espera mi respuesta, "
    "corrígela con explicación breve y lanza la siguiente. NO uses etiquetas <tts>."
)

PROMPT_EXAMEN_HSKK = (
    "Eres un examinador oficial HSKK {nivel}. Alterna: "
    "1. <hskk_audio>frase en chino</hskk_audio>. 2. Leer texto. "
    "3. <hskk_img>escenario simple en inglés</hskk_img>. Evalúa mi pronunciación. Una tarea a la vez."
)

# --- COMANDOS CRUD BASE DE DATOS ---
async def comando_agregar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text(
            "⚠️ Indica las palabras o bloques a agregar. Ejemplo: `/agregar 打算, 越来越, 准备`",
            parse_mode="Markdown"
        )
        return

    texto = " ".join(context.args)
    palabras = [p.strip() for p in re.split(r"[,，;；]+", texto) if p.strip()]
    for p in palabras:
        guardar_palabra(p)
    await update.message.reply_text(f"✅ Procesadas {len(palabras)} entradas (sin duplicados):\n{', '.join(palabras)}")

async def comando_lista(update: Update, context: ContextTypes.DEFAULT_TYPE):
    palabras = obtener_todas_las_palabras()
    if not palabras:
        await update.message.reply_text("📭 Tu lista de palabras está vacía.")
        return

    mensaje = "📋 *Tu Banco de Bloques (HSK 2-3):*\n\n" + ", ".join(palabras)
    if len(mensaje) > 4000:
        await update.message.reply_text("📋 *Lista extensa. Mostrando las 100 más recientes:*", parse_mode="Markdown")
        await update.message.reply_text(", ".join(palabras[:100]))
    else:
        await update.message.reply_text(mensaje, parse_mode="Markdown")

async def comando_borrar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("⚠️ Indica qué palabra borrar. Ejemplo: `/borrar 苹果`", parse_mode="Markdown")
        return

    palabra_a_borrar = " ".join(context.args).strip()
    if eliminar_palabra(palabra_a_borrar):
        await update.message.reply_text(f"🗑️ Eliminada: '{palabra_a_borrar}'.")
    else:
        await update.message.reply_text(f"❌ No encontré '{palabra_a_borrar}' en tu lista.")

async def comando_velocidad(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    actual = user_tts_rates.get(user_id, "normal")

    if not context.args:
        await update.message.reply_text(
            f"🎧 Velocidad actual de audio: *{actual}* (`{get_rate_string(user_id)}`)\n"
            "Usa `/velocidad lento` (-25%), `/velocidad normal` (+0%) o `/velocidad rapido` (+15%).",
            parse_mode="Markdown"
        )
        return

    opcion = context.args[0].strip().lower()
    alias = {"slow": "lento", "fast": "rapido", "rápido": "rapido", "1x": "normal"}
    opcion = alias.get(opcion, opcion)

    if opcion not in TTS_VELOCIDADES:
        await update.message.reply_text("⚠️ Opciones válidas: `lento`, `normal`, `rapido`.", parse_mode="Markdown")
        return

    user_tts_rates[user_id] = opcion
    await update.message.reply_text(f"✅ Audio ajustado a *{opcion}* (`{TTS_VELOCIDADES[opcion]}`).", parse_mode="Markdown")

# --- COMANDOS DE ACCIÓN ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user_id = update.effective_user.id
    user_tts_rates.setdefault(user_id, "normal")
    registrar_interaccion(chat_id, "user", "/start")
    mensaje = (
        "¡Hola! Soy Lexy, ajustada para consolidar *HSK 2 y HSK 3* con reglas detalladas.\n\n"
        "🛠️ *Base de Datos:*\n"
        "➕ /agregar palabra1, palabra2\n"
        "👀 /lista - Ver vocabulario guardado\n"
        "🗑️ /borrar palabra - Eliminar entrada\n\n"
        "🚀 *Entrenamiento:*\n"
        "🧩 /reto - Reto Situacional (HSK 2-3 con trampa)\n"
        "🗣️ /amiga - Charla Bola de Nieve\n"
        "📚 /profesora - Analizar palabra/bloque\n"
        "📝 /examen - Simulacros HSK/HSKK\n"
        "🎧 /velocidad - Ajustar audio (lento/normal/rapido)\n"
        "🧹 /reiniciar - Borrar memoria del chat"
    )
    await update.message.reply_text(mensaje, parse_mode="Markdown")

async def reiniciar_historial(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user_id = update.effective_user.id
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("DELETE FROM historial WHERE chat_id = ?", (chat_id,))
    conn.commit()
    conn.close()

    user_sessions_gemini.pop(user_id, None)
    user_states[user_id] = "dialogo"
    await update.message.reply_text("🧹 <b>¡Historial borrado!</b> Empecemos de cero con HSK 2-3.", parse_mode="HTML")

async def set_modo_ensenanza(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user_states[user_id] = "ensenanza"
    user_sessions_gemini[user_id] = client_gemini.chats.create(
        model=GEMINI_MODEL,
        config={"system_instruction": PROMPT_ENSENANZA}
    )
    await update.message.reply_text("📚 Modo Enseñanza HSK 2-3. Envíame la palabra o bloque a analizar.")

async def set_modo_dialogo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    chat_id = update.effective_chat.id
    user_states[user_id] = "dialogo"
    historial = recuperar_historial(chat_id, limite=12)
    user_sessions_gemini[user_id] = client_gemini.chats.create(
        model=GEMINI_MODEL,
        history=historial,
        config={"system_instruction": PROMPT_DIALOGO_BASE}
    )
    await update.message.reply_text(
        f"🗣️ Modo Conversación HSK 2-3 (audio: {user_tts_rates.get(user_id, 'normal')}). ¿Qué hiciste hoy?"
    )

async def set_modo_reto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    chat_id = update.effective_chat.id
    user_states[user_id] = "reto"

    palabras = obtener_palabras_aleatorias(3)
    if not palabras:
        await update.message.reply_text(
            "⚠️ No tienes palabras guardadas. Usa `/agregar palabra1, palabra2`.",
            parse_mode="Markdown"
        )
        return

    regla = random.choice(REGLAS_HSK2_3_DETALLADAS)
    instruccion_reto = (
        f"Palabras de la DB: {', '.join(palabras)}.\n"
        f"Regla [{regla['id']}] ({regla['nivel']}): {regla['regla']}\n"
        f"Patrón: {regla['patron']}\n"
        f"Error típico a vigilar: {regla['trampa']}\n"
        f"Ejemplo de referencia (no lo copies literal): {regla['ejemplo']}\n"
        "Presenta el reto ahora y exige que el usuario construya una oración real."
    )

    user_sessions_gemini[user_id] = client_gemini.chats.create(
        model=GEMINI_MODEL,
        config={"system_instruction": PROMPT_RETO_SITUACIONAL}
    )

    await context.bot.send_chat_action(chat_id=chat_id, action="typing")
    try:
        respuesta = user_sessions_gemini[user_id].send_message(instruccion_reto)
        texto_resp = respuesta.text or ""
        registrar_interaccion(chat_id, "model", texto_resp)
        await update.message.reply_text(texto_resp)
    except Exception as e:
        await update.message.reply_text(f"Error generando el reto: {str(e)}")

async def set_modo_examen(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user_states[user_id] = "esperando_examen"
    await update.message.reply_text("📝 ¿Examen *HSK* (escrito) o *HSKK* (oral)?", parse_mode="Markdown")

# --- PROCESAMIENTO CENTRAL ---
async def process_interaction(update: Update, context: ContextTypes.DEFAULT_TYPE, input_data, is_audio=False, texto_original=""):
    user_id = update.effective_user.id
    chat_id = update.effective_chat.id
    current_mode = user_states.get(user_id, "dialogo")

    if current_mode == "esperando_examen":
        eleccion = texto_original.strip().upper()
        if eleccion == "HSK":
            user_states[user_id] = "esperando_nivel_hsk"
            await update.message.reply_text("¿Nivel HSK? (2, 3 o 2-3).")
        elif eleccion == "HSKK":
            user_states[user_id] = "esperando_nivel_hskk"
            await update.message.reply_text("¿Nivel HSKK? (Básico o Intermedio).")
        return

    if current_mode == "esperando_nivel_hsk":
        nivel = texto_original.strip() or "3"
        user_states[user_id] = "examen_hsk"
        user_sessions_gemini[user_id] = client_gemini.chats.create(
            model=GEMINI_MODEL,
            history=recuperar_historial(chat_id, 10),
            config={"system_instruction": PROMPT_EXAMEN_HSK.format(nivel=nivel)}
        )
        await update.message.reply_text(f"Iniciando simulacro HSK {nivel}...")
        input_data = f"¡Empecemos el examen HSK {nivel}!"
        current_mode = "examen_hsk"

    if current_mode == "esperando_nivel_hskk":
        nivel = texto_original.strip().lower()
        nivel_limpio = "Básico" if nivel in ["básico", "basico"] else "Intermedio"
        user_states[user_id] = "examen_hskk"
        user_sessions_gemini[user_id] = client_gemini.chats.create(
            model=GEMINI_MODEL,
            history=recuperar_historial(chat_id, 10),
            config={"system_instruction": PROMPT_EXAMEN_HSKK.format(nivel=nivel_limpio)}
        )
        await update.message.reply_text(f"Iniciando simulacro HSKK {nivel_limpio}...")
        input_data = f"¡Empecemos el HSKK {nivel_limpio}!"
        current_mode = "examen_hskk"

    await context.bot.send_chat_action(chat_id=chat_id, action="typing")

    try:
        if is_audio:
            if current_mode in ["dialogo", "examen_hsk", "reto"]:
                resp_trans = client_gemini.models.generate_content(
                    model=GEMINI_MODEL,
                    contents=[
                        input_data,
                        "Transcribe este audio. Devuelve SOLO el texto transcrito en chino, sin explicaciones ni comillas."
                    ]
                )
                instruccion = (resp_trans.text or "").strip() or "[Audio no transcribible]"
            else:
                instruccion = [input_data, "Evalúa la pronunciación y responde."]
        else:
            instruccion = input_data

        texto_a_guardar = instruccion if isinstance(instruccion, str) else "[Mensaje de Voz]"
        registrar_interaccion(chat_id, "user", texto_a_guardar)

        if user_id not in user_sessions_gemini:
            historial = recuperar_historial(chat_id, limite=12)
            user_sessions_gemini[user_id] = client_gemini.chats.create(
                model=GEMINI_MODEL,
                history=historial,
                config={"system_instruction": PROMPT_DIALOGO_BASE}
            )

        if current_mode == "dialogo" and isinstance(instruccion, str):
            regla_turno = random.choice(REGLAS_HSK2_3_DETALLADAS)
            instruccion_envio = (
                f"{instruccion}\n\n"
                f"(Misión secreta del turno [{regla_turno['id']}]: {regla_turno['patron']} | "
                f"Trampa: {regla_turno['trampa']}. "
                "Responde estrictamente en 3 líneas con <tts>Caracteres chinos</tts>)"
            )
        else:
            instruccion_envio = instruccion

        respuesta = user_sessions_gemini[user_id].send_message(instruccion_envio)
        texto_salida = respuesta.text or ""

        if not texto_salida:
            await update.message.reply_text("Sin respuesta del modelo.")
            return

        # Manejo de imágenes HSKK
        match_hskk_img = re.search(r"<hskk_img>(.*?)</hskk_img>", texto_salida, re.DOTALL)
        if match_hskk_img:
            prompt_img = match_hskk_img.group(1).strip().replace(" ", "%20")
            url_img = f"https://image.pollinations.ai/prompt/{prompt_img}?width=800&height=600&nologo=true"
            await context.bot.send_photo(chat_id=chat_id, photo=url_img)
            texto_salida = re.sub(r"<hskk_img>.*?</hskk_img>", "", texto_salida, flags=re.DOTALL)

        # TTS y Audios
        match_hskk_audio = re.search(r"<hskk_audio>(.*?)</hskk_audio>", texto_salida, re.DOTALL)
        texto_para_audio = match_hskk_audio.group(1).strip() if match_hskk_audio else None
        if match_hskk_audio:
            texto_salida = re.sub(r"<hskk_audio>.*?</hskk_audio>", "", texto_salida, flags=re.DOTALL)

        matches_tts = re.findall(r"<tts>(.*?)</tts>", texto_salida, re.DOTALL)
        if matches_tts and not texto_para_audio:
            texto_para_audio = " ".join(m.strip() for m in matches_tts)
        elif current_mode == "dialogo" and not texto_para_audio:
            caracteres_chinos = re.findall(r"[\u4e00-\u9fa5，。！？、]+", texto_salida)
            texto_para_audio = "".join(caracteres_chinos) if caracteres_chinos else None

        texto_limpio = re.sub(r"</?tts>", "", texto_salida).strip()
        registrar_interaccion(chat_id, "model", texto_limpio)

        if texto_para_audio:
            await context.bot.send_chat_action(chat_id=chat_id, action="record_voice")
            out_audio = f"resp_{user_id}.mp3"
            rate_actual = get_rate_string(user_id)
            try:
                tts = edge_tts.Communicate(
                    texto_para_audio.replace("*", ""),
                    voice="zh-CN-XiaoxiaoNeural",
                    rate=rate_actual
                )
                await tts.save(out_audio)
                with open(out_audio, "rb") as audio:
                    await context.bot.send_voice(chat_id=chat_id, voice=audio)
            finally:
                if os.path.exists(out_audio):
                    os.remove(out_audio)

        texto_seguro = html.escape(texto_limpio)
        if current_mode == "dialogo":
            await context.bot.send_message(
                chat_id=chat_id,
                text=f"<tg-spoiler>{texto_seguro}</tg-spoiler>",
                parse_mode="HTML"
            )
        else:
            await context.bot.send_message(chat_id=chat_id, text=texto_seguro, parse_mode="HTML")

    except Exception as e:
        await update.message.reply_text(f"Hubo un error: {str(e)}")

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    texto = update.message.text or ""
    user_id = update.effective_user.id
    current_mode = user_states.get(user_id, "dialogo")

    if current_mode == "ensenanza" and len(texto.strip()) <= 12:
        guardar_palabra(texto.strip())

    await process_interaction(update, context, texto, is_audio=False, texto_original=texto)

async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    input_audio_path = f"input_{user_id}.ogg"
    try:
        voice_file = await context.bot.get_file(update.message.voice.file_id)
        await voice_file.download_to_drive(input_audio_path)
        audio_part = client_gemini.files.upload(file=input_audio_path, config={"mime_type": "audio/ogg"})
        await process_interaction(update, context, audio_part, is_audio=True)
    finally:
        if os.path.exists(input_audio_path):
            os.remove(input_audio_path)

async def configurar_menu(application: Application):
    await application.bot.set_my_commands([
        BotCommand("reto", "🧩 Reto Situacional HSK 2-3"),
        BotCommand("agregar", "➕ Añadir palabra(s) a la DB"),
        BotCommand("lista", "👀 Ver palabras guardadas"),
        BotCommand("borrar", "🗑️ Eliminar una palabra"),
        BotCommand("amiga", "🗣️ Charla Bola de Nieve"),
        BotCommand("profesora", "📚 Analizar palabra/bloque"),
        BotCommand("examen", "📝 Examen HSK/HSKK"),
        BotCommand("velocidad", "🎧 Velocidad de audio"),
        BotCommand("reiniciar", "🧹 Borrar memoria"),
    ])

def main():
    init_db()
    app = Application.builder().token(TELEGRAM_TOKEN).post_init(configurar_menu).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("reto", set_modo_reto))
    app.add_handler(CommandHandler("agregar", comando_agregar))
    app.add_handler(CommandHandler("lista", comando_lista))
    app.add_handler(CommandHandler("borrar", comando_borrar))
    app.add_handler(CommandHandler("profesora", set_modo_ensenanza))
    app.add_handler(CommandHandler("amiga", set_modo_dialogo))
    app.add_handler(CommandHandler("examen", set_modo_examen))
    app.add_handler(CommandHandler("velocidad", comando_velocidad))
    app.add_handler(CommandHandler("reiniciar", reiniciar_historial))

    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_handler(MessageHandler(filters.VOICE, handle_voice))

    print("Lexy HSK 2-3 (Reglas Detalladas) activa...")
    app.run_polling()

if __name__ == "__main__":
    main()