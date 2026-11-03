"""Reglas heurísticas para detectar comentarios hostiles. Sin IA, sin librerías y explicables.

Cada señal suma puntos y el total decide: «media» desde 4 (lo mira una persona) y «alta» desde 8. Son
independientes de Gemini: siguen funcionando si el proveedor cae. Se busca por palabra completa (no por
fragmento), así que «computadora» no dispara nada. Las listas son un punto de partida: se completan y se
corrigen con lo que se vea en los avisos (palabras extra y permitidas se editan desde el panel).
"""

import re
import unicodedata

from asistente.domain.moderacion import Veredicto

UMBRAL_MEDIA = 4
UMBRAL_ALTA = 8
MAX_PUNTOS = 20

# --- Léxico (todo en minúsculas y sin tildes) -------------------------------------------------------
# insulto: peso 6 = fuerte, 3 = según el contexto, 1 = suave (solo suma con otras señales).
INSULTOS: dict[str, int] = {
    **dict.fromkeys((
        "hijo de puta", "hija de puta", "hijos de puta", "hijas de puta", "hdp", "la concha de tu madre",
        "la concha de su madre", "la concha tuya", "lcdtm", "conchudo", "conchuda", "conchudos", "forro", "forra",
        "forros", "pelotudo", "pelotuda", "pelotudos", "pelotudas", "imbecil", "imbeciles", "idiota", "idiotas",
        "estupido", "estupida", "estupidos", "estupidas", "retrasado", "retrasada", "retrasados", "mogolico",
        "mogolica", "sorete", "soretes", "hijo de mil puta",
    ), 6),
    **dict.fromkeys((
        "mierda", "basura", "basuras", "inutil", "inutiles", "asco", "asqueroso", "asquerosa", "asquerosos",
        "ladron", "ladrones", "ladrona", "estafador", "estafadores", "estafadora", "chorro", "chorros", "corrupto",
        "corruptos", "parasito", "parasitos", "desgraciado", "desgraciados", "maldito", "malditos", "tarado",
        "tarada", "tarados", "puto", "puta", "putos", "putas", "cagon", "cagones",
    ), 3),
    **dict.fromkeys(("boludo", "boluda", "boludos", "boludas", "pelotudez", "estupidez"), 1),
}
# odio: ataques por origen, género, orientación, etc.
ODIO: dict[str, int] = dict.fromkeys((
    "sudaca", "sudacas", "negro de mierda", "negra de mierda", "negros de mierda", "judio de mierda",
    "judios de mierda", "maricon", "maricones", "marica", "maricas", "trolo", "trolos", "travelo", "travelos",
    "machorra", "machorras", "feminazi", "feminazis", "gorda de mierda", "gordo de mierda", "villero de mierda",
    "cabecita negra", "cabecitas negras", "mongolico", "mongolicos",
), 7)
SPAM_FRASES: dict[str, int] = {
    **dict.fromkeys((
        "gana dinero", "gana plata", "ganar dinero facil", "dinero facil", "plata facil", "inversion segura",
        "criptomonedas", "bitcoin", "forex", "trading", "ganancias garantizadas", "trabajo desde casa",
        "ingresos extra", "escribime por whatsapp", "escribime al privado", "contactame", "link en mi bio",
        "link en la bio", "seguidores gratis", "compra seguidores", "oferta imperdible",
    ), 4),
    **dict.fromkeys(("sorteo", "promocion", "seguime", "sigueme", "vendo"), 2),
}
# Amenazas: patrones sobre el texto limpio. Cualquiera ya es «alta».
AMENAZAS = tuple(re.compile(p) for p in (
    r"\b(te|los|las|lo|la|les) (voy|vamos) a (matar|reventar|romper|buscar|cagar a palos|prender fuego)\b",
    r"\b(ojala|que) (te|se|los|las) (mueras|mueran|pudras|pudran|maten)\b",
    r"\b(vas|van) a pagar\b", r"\bquemar (la|el) (facultad|instituto|edificio|sede)\b", r"\bponer una bomba\b",
))
# Palabras que, antes de un insulto, indican que apunta a alguien.
DIRIGIDOS = frozenset({"sos", "eres", "es", "son", "eran", "ustedes", "vos", "te", "les", "tu", "su", "sus",
                       "unos", "unas", "un", "una", "andate", "callate", "callense"})
DOMINIOS_PROPIOS = ("flacso.edu.uy",)  # más dominios, con las «palabras permitidas»
_URL = re.compile(r"(?:https?://|www\.)\S+|\b\S+\.(?:com|net|org|ru|xyz|io|me|ly|info|top|site)\b(?:/\S*)?|"
                  r"\b(?:t\.me|wa\.me|bit\.ly)/\S+", re.IGNORECASE)
_CORREO = re.compile(r"\S+@\S+\.\S+")  # un correo no es un enlace
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})


def _sin_tildes(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")


def limpiar(texto: str) -> list[str]:
    """Palabras para comparar: sin tildes, `p3lotudo` → `pelotudo` y `pelotudooo` → `pelotudo`.

    Los números solos no se tocan. Las menciones (@usuario) no se «traducen».
    """
    palabras = []
    for crudo in _sin_tildes(texto).split():
        if crudo.startswith("@"):
            continue
        if any(c.isalpha() for c in crudo):
            crudo = crudo.translate(_LEET)
        crudo = re.sub(r"(.)\1{2,}", r"\1", crudo)
        palabras.extend(re.sub(r"[^a-z0-9ñ]+", " ", crudo).split())
    return palabras


def _contiene(palabras: list[str], frase: str) -> bool:
    objetivo = frase.split()
    n = len(objetivo)
    return any(palabras[i:i + n] == objetivo for i in range(len(palabras) - n + 1))


def _normalizar_lista(valores) -> tuple[str, ...]:
    return tuple(" ".join(limpiar(v)) for v in valores if " ".join(limpiar(v)))


def _hay_url_ajena(texto: str, permitidas: tuple[str, ...]) -> bool:
    """Un enlace que no es propio ni está permitido (una palabra permitida también vale como dominio)."""
    validos = (*DOMINIOS_PROPIOS, *(p.strip().lower() for p in permitidas if p.strip()))
    sin_correos = _CORREO.sub(" ", texto)
    return any(not any(d in m.group(0).lower() for d in validos) for m in _URL.finditer(sin_correos))


def evaluar_reglas(texto: str, extra: tuple[str, ...] = (), permitidas: tuple[str, ...] = ()) -> Veredicto | None:
    """None si no hay ninguna señal; si no, un veredicto (puede no llegar al umbral: `hostil=False`)."""
    palabras = limpiar(texto)
    if not palabras:
        return None
    libres = set(_normalizar_lista(permitidas))
    extras = dict.fromkeys(_normalizar_lista(extra), 6)

    def buscar(lexico: dict[str, int]) -> dict[str, int]:
        return {f: p for f, p in lexico.items() if f not in libres and _contiene(palabras, f)}

    familias = {
        "insulto": buscar(INSULTOS) | buscar(extras),
        "odio": buscar(ODIO),
        "spam": buscar(SPAM_FRASES),
    }
    amenazas = [m.group(0) for p in AMENAZAS if (m := p.search(" ".join(palabras)))]
    razones: list[str] = []
    puntos = {k: sum(v.values()) for k, v in familias.items()}
    if amenazas:
        puntos["amenaza"] = UMBRAL_ALTA  # una amenaza explícita alcanza por sí sola
        razones.append(f"amenaza «{amenazas[0]}»")
    for familia, hallados in familias.items():
        if hallados:
            razones.append(f"{familia} «{'», «'.join(list(hallados)[:3])}»")

    # Señales de estilo y de spam por forma: solo importan si ya hay algo más, o si son spam de por sí.
    if _hay_url_ajena(texto, permitidas):
        puntos["spam"] += 4
        razones.append("enlace externo")
    if texto.count("@") >= 3 and sum(1 for p in texto.split() if p.startswith("@")) >= 3:
        puntos["spam"] += 3
        razones.append("muchas menciones")
    base = max(puntos.values(), default=0)
    if not base and not razones:
        return None
    if any(puntos.get(f) for f in ("insulto", "odio")):
        i = next((k for k, p in enumerate(palabras)
                  if any(f.split()[0] == p for fam in ("insulto", "odio") for f in familias[fam])), 0)
        if DIRIGIDOS & set(palabras[max(0, i - 4):i]):
            puntos["insulto" if puntos["insulto"] >= puntos["odio"] else "odio"] += 2
            razones.append("dirigido a alguien")
        letras = [c for c in texto if c.isalpha()]
        if len(letras) >= 10 and sum(c.isupper() for c in letras) / len(letras) >= 0.7:
            puntos["insulto"] += 2
            razones.append("mayúsculas")
        if re.search(r"[!?]{3,}", texto):
            puntos["insulto"] += 1
            razones.append("signos repetidos")

    # La categoría es la de más puntos; ante un empate manda la más grave.
    orden = ("amenaza", "odio", "insulto", "spam")
    categoria = max(orden, key=lambda f: (puntos.get(f, 0), -orden.index(f)))
    total = min(MAX_PUNTOS, puntos.get(categoria, 0) + sum(puntos[f] for f in puntos if f != categoria) // 3)
    motivo = "Reglas: " + "; ".join(razones)
    if total < UMBRAL_MEDIA:
        return Veredicto(False, "ninguna", "baja", motivo, ("reglas",))
    return Veredicto(True, categoria, "alta" if total >= UMBRAL_ALTA else "media", motivo, ("reglas",))
