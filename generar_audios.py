import asyncio
import json
import os
import random
import re
import sys

import edge_tts
import edge_tts.communicate as _edge_comm
import edge_tts.constants as _edge_const

_nuevo_wss = (
    "wss://api.msedgeservices.com/tts/cognitiveservices/websocket/v1"
    f"?Ocp-Apim-Subscription-Key={_edge_const.TRUSTED_CLIENT_TOKEN}"
)
if hasattr(_edge_const, "WSS_URL") and "msedgeservices.com" not in str(_edge_const.WSS_URL):
    _edge_const.WSS_URL = _nuevo_wss
    _edge_comm.WSS_URL = _nuevo_wss

VOZ = "es-CR-JuanNeural"
RITMO = "+8%"
MAX_INTENTOS = 6

PRONUNCIACIONES = {
    "like": "laik",
    "likes": "laiks",
    "Wi-Fi": "guai fai",
    "WiFi": "guai fai",
    "CienciaMente": "Ciencia Mente",
    "ADN": "a de ene",
    "ARN": "a erre ene",
    "CO2": "dióxido de carbono",
    "CO₂": "dióxido de carbono",
    "H2O": "hache dos o",
    "UV": "ultravioleta",
}

# Tildes arcaicas que confunden a la voz (ej. "éstas" leido como "estás")
TILDES_ARCAICAS = {
    "éste": "este",
    "ésta": "esta",
    "éstos": "estos",
    "éstas": "estas",
    "ése": "ese",
    "ésa": "esa",
    "ésos": "esos",
    "ésas": "esas",
    "aquél": "aquel",
    "aquélla": "aquella",
    "aquéllos": "aquellos",
    "aquéllas": "aquellas",
    "sólo": "solo",
}

# Unidades sensibles a mayusculas/minusculas o simbolos
UNIDADES_EXACTAS = {
    "°C": " grados Celsius",
    "°F": " grados Fahrenheit",
    "km/h": " kilómetros por hora",
    "km/s": " kilómetros por segundo",
    "m/s": " metros por segundo",
    "km²": " kilómetros cuadrados",
    "cm²": " centímetros cuadrados",
    "m²": " metros cuadrados",
    "km³": " kilómetros cúbicos",
    "m³": " metros cúbicos",
    "MPa": " megapascales",
    "GPa": " gigapascales",
    "kPa": " kilopascales",
    "hPa": " hectopascales",
    "MHz": " megahercios",
    "GHz": " gigahercios",
    "kHz": " kilohercios",
    "Hz": " hercios",
    "GW": " gigavatios",
    "MW": " megavatios",
    "kW": " kilovatios",
    "µm": " micrómetros",
    "nm": " nanómetros",
    "mg": " miligramos",
    "ml": " mililitros",
}

# Unidades cortas que solo se expanden si van pegadas o justo despues de un numero
UNIDADES_TRAS_NUMERO = {
    "Pa": ("pascal", "pascales"),
    "km": ("kilómetro", "kilómetros"),
    "kg": ("kilogramo", "kilogramos"),
    "cm": ("centímetro", "centímetros"),
    "mm": ("milímetro", "milímetros"),
    "um": ("micrómetro", "micrómetros"),
    "m": ("metro", "metros"),
    "g": ("gramo", "gramos"),
    "K": ("kelvin", "kelvin"),
    "W": ("vatio", "vatios"),
    "V": ("voltio", "voltios"),
    "A": ("amperio", "amperios"),
}

ESPACIOS_MILES = " \u00a0\u202f\u2009"

UNIDADES_NUM = [
    "", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve",
    "diez", "once", "doce", "trece", "catorce", "quince", "dieciséis", "diecisiete",
    "dieciocho", "diecinueve", "veinte", "veintiuno", "veintidós", "veintitrés",
    "veinticuatro", "veinticinco", "veintiséis", "veintisiete", "veintiocho", "veintinueve"
]
DECENAS = ["", "", "", "treinta", "cuarenta", "cincuenta", "sesenta", "setenta", "ochenta", "noventa"]
CENTENAS = [
    "", "ciento", "doscientos", "trescientos", "cuatrocientos",
    "quinientos", "seiscientos", "setecientos", "ochocientos", "novecientos"
]


def _menor_1000(n):
    if n == 0:
        return ""
    if n == 100:
        return "cien"
    c = n // 100
    resto = n % 100
    partes = []
    if c > 0:
        partes.append(CENTENAS[c])
    if resto > 0:
        if resto < 30:
            partes.append(UNIDADES_NUM[resto])
        else:
            d = resto // 10
            u = resto % 10
            if u == 0:
                partes.append(DECENAS[d])
            else:
                partes.append(f"{DECENAS[d]} y {UNIDADES_NUM[u]}")
    return " ".join(partes)


def _apocopar_uno(texto):
    if texto == "uno":
        return "un"
    if texto.endswith(" veintiuno"):
        return texto[:-9] + " veintiún"
    if texto == "veintiuno":
        return "veintiún"
    if texto.endswith(" uno"):
        return texto[:-3] + "un"
    return texto


def entero_a_palabras(n):
    if n == 0:
        return "cero"
    if n < 0:
        return "menos " + entero_a_palabras(-n)

    partes = []
    millones = n // 1_000_000
    resto = n % 1_000_000

    if millones == 1:
        partes.append("un millón")
    elif millones > 1:
        partes.append(_apocopar_uno(_menor_1000(millones)) + " millones")

    miles = resto // 1000
    unidades = resto % 1000

    if miles == 1:
        partes.append("mil")
    elif miles > 1:
        partes.append(_apocopar_uno(_menor_1000(miles)) + " mil")

    if unidades > 0:
        partes.append(_menor_1000(unidades))

    return " ".join(partes)


def _convertir_numero(m):
    s = m.group(0)

    # 1.234,56
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d+", s):
        entero_str, dec_str = s.split(",")
        entero = int(entero_str.replace(".", ""))
        dec_txt = entero_a_palabras(int(dec_str)) if len(dec_str) <= 2 else " ".join(entero_a_palabras(int(d)) for d in dec_str)
        return f"{entero_a_palabras(entero)} punto {dec_txt}"

    # 13.000 / 1.250.000 / 13,000
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", s) and not s.startswith("0"):
        return entero_a_palabras(int(re.sub(r"[.,]", "", s)))

    # 1.3 / 1,3 / 0.125
    if re.fullmatch(r"\d+[.,]\d+", s):
        entero_str, dec_str = re.split(r"[.,]", s)
        entero = int(entero_str)
        dec_txt = entero_a_palabras(int(dec_str)) if len(dec_str) <= 2 else " ".join(entero_a_palabras(int(d)) for d in dec_str)
        return f"{entero_a_palabras(entero)} punto {dec_txt}"

    # Entero simple
    if re.fullmatch(r"\d+", s):
        val = int(s)
        if val <= 999_999_999:
            return entero_a_palabras(val)

    return s


def normalizar_para_voz(texto):
    # 0. Corregir tildes arcaicas que confunden acentuacion
    for mala, buena in TILDES_ARCAICAS.items():
        texto = re.sub(r"(?<!\w)" + re.escape(mala) + r"(?!\w)", buena, texto)
        texto = re.sub(r"(?<!\w)" + re.escape(mala.capitalize()) + r"(?!\w)", buena.capitalize(), texto)

    # 1. Miles separados por espacio: "13 000" -> "13000"
    texto = re.sub(
        r"(?<![\d.,])\d{1,3}(?:[" + ESPACIOS_MILES + r"]\d{3})+(?!\d)",
        lambda m: re.sub("[" + ESPACIOS_MILES + "]", "", m.group(0)),
        texto,
    )

    # 2. Unidades exactas (pueden ir pegadas a un numero: "50MPa" -> "50 megapascales")
    for simbolo, lectura in UNIDADES_EXACTAS.items():
        texto = re.sub(r"(\d)\s*" + re.escape(simbolo) + r"(?!\w)", r"\1" + lectura, texto)
        texto = re.sub(r"(?<!\w)" + re.escape(simbolo) + r"(?!\w)", lectura.strip(), texto)

    # 3. Unidades cortas solo cuando siguen a un numero
    def _reemplazar_unidad_num(m):
        num = m.group(1)
        u = m.group(2)
        sing, plur = UNIDADES_TRAS_NUMERO[u]
        es_uno = num.strip() in ("1", "1.0", "1,0")
        return f"{num} {sing if es_uno else plur}"

    patron_u = "|".join(sorted(UNIDADES_TRAS_NUMERO.keys(), key=len, reverse=True))
    texto = re.sub(rf"(\d+(?:[.,]\d+)?)\s*({patron_u})(?![\w/²³])", _reemplazar_unidad_num, texto)

    # 4. Porcentajes
    texto = re.sub(r"\s*%", " por ciento", texto)

    # 5. Todos los numeros restantes a palabras
    texto = re.sub(r"\d+(?:[.,]\d+)*", _convertir_numero, texto)

    # 6. Pronunciacion de palabras/siglas
    for palabra, lectura in PRONUNCIACIONES.items():
        patron = r"(?<!\w)" + re.escape(palabra) + r"(?!\w)"
        texto = re.sub(patron, lectura, texto, flags=re.IGNORECASE if palabra.islower() else 0)

    texto = re.sub(r"[ \t]{2,}", " ", texto).strip()
    return texto


def borrar_archivo_parcial(archivo_salida):
    if os.path.exists(archivo_salida):
        try:
            os.remove(archivo_salida)
        except OSError:
            pass


async def generar_uno(texto, archivo_salida):
    ultimo_error = None
    for intento in range(1, MAX_INTENTOS + 1):
        try:
            communicate = edge_tts.Communicate(texto, VOZ, rate=RITMO)
            await communicate.save(archivo_salida)
            if os.path.exists(archivo_salida) and os.path.getsize(archivo_salida) > 0:
                return
            raise RuntimeError("El archivo de audio quedo vacio")
        except Exception as e:
            ultimo_error = e
            print(f"Intento {intento}/{MAX_INTENTOS} fallo en {archivo_salida}: {e}")
            borrar_archivo_parcial(archivo_salida)
            if intento < MAX_INTENTOS:
                espera = min(60, 5 * 2 ** (intento - 1)) + random.uniform(0, 5)
                await asyncio.sleep(espera)
    raise ultimo_error


async def procesar_todas(carpeta):
    with open(f"{carpeta}/escenas.json", "r", encoding="utf-8") as f:
        escenas = json.load(f)

    print(f"Generando audios para {len(escenas)} escenas...")
    for i, escena in enumerate(escenas):
        archivo_salida = f"{carpeta}/escena_{i}.mp3"
        texto_voz = normalizar_para_voz(escena["texto"])
        print(f"[{i+1}/{len(escenas)}] {texto_voz[:80]}...")
        await generar_uno(texto_voz, archivo_salida)
        await asyncio.sleep(0.45)

    print("Todos los audios generados correctamente.")


if __name__ == "__main__":
    id_ejecucion = sys.argv[1]
    asyncio.run(procesar_todas(id_ejecucion))
