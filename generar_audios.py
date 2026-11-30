import asyncio
import json
import os
import random
import re
import sys

import edge_tts
import edge_tts.communicate as _edge_comm
import edge_tts.constants as _edge_const

# Compatibilidad con el host de Edge TTS si una version anterior usa el endpoint viejo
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
}

UNIDADES = {
    "°C": " grados Celsius",
    "°F": " grados Fahrenheit",
    "km/h": " kilómetros por hora",
    "km²": " kilómetros cuadrados",
    "cm²": " centímetros cuadrados",
    "m²": " metros cuadrados",
}

MEDIDAS = {
    "km": ("kilómetro", "kilómetros"),
    "kg": ("kilogramo", "kilómetros" if False else "kilogramos"),
    "cm": ("centímetro", "centímetros"),
    "mm": ("milímetro", "milímetros"),
}

ESPACIOS_MILES = " \u00a0\u202f\u2009"


def _convertir_numero(m):
    s = m.group(0)

    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d+", s):
        entero, dec = s.split(",")
        entero = entero.replace(".", "")
        return f"{entero} punto {' '.join(dec) if len(dec) > 2 else dec}"

    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", s) and not s.startswith("0"):
        return re.sub(r"[.,]", "", s)

    if re.fullmatch(r"\d+[.,]\d+", s):
        entero, dec = re.split(r"[.,]", s)
        if len(dec) > 2:
            dec = " ".join(dec)
        return f"{entero} punto {dec}"

    return s


def _medida_singular(m):
    return "1 " + MEDIDAS[m.group(1).lower()][0]


def _medida_plural(m):
    return MEDIDAS[m.group(1).lower()][1]


def normalizar_para_voz(texto):
    texto = re.sub(
        r"(?<![\d.,])\d{1,3}(?:[" + ESPACIOS_MILES + r"]\d{3})+(?!\d)",
        lambda m: re.sub("[" + ESPACIOS_MILES + "]", "", m.group(0)),
        texto,
    )
    texto = re.sub(r"\d+(?:[.,]\d+)*", _convertir_numero, texto)
    texto = re.sub(r"\s*%", " por ciento", texto)

    for simbolo, lectura in UNIDADES.items():
        texto = re.sub(re.escape(simbolo), lectura, texto, flags=re.IGNORECASE)

    texto = re.sub(r"(\d)(km|kg|cm|mm)(?![\w/²])", r"\1 \2", texto, flags=re.IGNORECASE)
    texto = re.sub(r"(?<![\w.,])1\s*(km|kg|cm|mm)(?![\w/²])", _medida_singular, texto, flags=re.IGNORECASE)
    texto = re.sub(r"(?<![^\W\d_])(km|kg|cm|mm)(?![\w/²])", _medida_plural, texto, flags=re.IGNORECASE)

    for palabra, lectura in PRONUNCIACIONES.items():
        patron = r"(?<!\w)" + re.escape(palabra) + r"(?!\w)"
        texto = re.sub(patron, lectura, texto, flags=re.IGNORECASE)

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
        print(f"[{i+1}/{len(escenas)}] Generando {archivo_salida}...")
        await generar_uno(texto_voz, archivo_salida)
        await asyncio.sleep(0.8)

    print("Todos los audios generados correctamente.")


if __name__ == "__main__":
    id_ejecucion = sys.argv[1]
    asyncio.run(procesar_todas(id_ejecucion))
