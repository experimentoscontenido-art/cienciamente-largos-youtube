import glob
import json
import math
import os
import random
import subprocess
import sys
import urllib.parse
import requests

id_ejecucion = sys.argv[1]
carpeta = id_ejecucion

TRANS_ESCENA = "fade"
DUR_TRANS_ESCENA = 0.25

TRANS_CAPITULOS = ["fadeblack", "smoothleft", "smoothright", "wiperight"]
TRANS_CAPITULO_ELEGIDA = random.choice(TRANS_CAPITULOS)
DUR_TRANS_CAPITULO = 0.45

UA_WIKI = "CienciaMenteBot/1.0 (https://github.com/experimentoscontenido-art/cienciamente-largos-youtube)"
UA_WEB = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"


def duracion_media(ruta):
    resultado = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", ruta],
        capture_output=True, text=True
    )
    if resultado.returncode != 0:
        return None
    datos = json.loads(resultado.stdout)
    dur = datos.get("format", {}).get("duration")
    return float(dur) if dur else None


def dimensiones_imagen(ruta):
    resultado = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "json", ruta],
        capture_output=True, text=True
    )
    if resultado.returncode != 0:
        return 1920, 1080
    try:
        s = json.loads(resultado.stdout)["streams"][0]
        return int(s.get("width", 1920)), int(s.get("height", 1080))
    except Exception:
        return 1920, 1080


def validar_video(ruta):
    resultado = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=codec_type,width,height", "-of", "json", ruta],
        capture_output=True, text=True
    )
    if resultado.returncode != 0:
        return False
    try:
        streams = json.loads(resultado.stdout).get("streams", [])
        return len(streams) > 0 and (duracion_media(ruta) or 0) > 0.5
    except Exception:
        return False


def validar_imagen(ruta):
    if not os.path.exists(ruta) or os.path.getsize(ruta) < 5000:
        return False
    resultado = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=codec_type,width,height", "-of", "json", ruta],
        capture_output=True, text=True
    )
    if resultado.returncode != 0:
        return False
    w, h = dimensiones_imagen(ruta)
    return w >= 300 and h >= 250


def descargar_archivo(url, destino):
    try:
        ua = UA_WIKI if ("wikimedia.org" in url or "wikipedia.org" in url) else UA_WEB
        with requests.get(url, headers={"User-Agent": ua}, stream=True, timeout=60) as r:
            r.raise_for_status()
            with open(destino, "wb") as f:
                for chunk in r.iter_content(chunk_size=65536):
                    if chunk:
                        f.write(chunk)
        return os.path.exists(destino) and os.path.getsize(destino) > 1000
    except Exception as e:
        print(f"Error descargando {url}: {e}", flush=True)
        return False


def buscar_video_local(carpeta_run, i):
    for ext in (".mp4", ".mov", ".webm", ".mkv", ".MP4", ".MOV", ".WEBM", ".MKV"):
        ruta = f"{carpeta_run}/escena_{i}{ext}"
        if os.path.exists(ruta) and validar_video(ruta):
            return ruta
    return None


def buscar_imagen_local(carpeta_run, i):
    for ext in (".jpg", ".jpeg", ".png", ".webp", ".JPG", ".JPEG", ".PNG", ".WEBP"):
        ruta = f"{carpeta_run}/escena_{i}{ext}"
        if os.path.exists(ruta) and validar_imagen(ruta):
            return ruta
    return None


def extension_imagen_desde_url(url):
    lower = (url or "").split("?")[0].lower()
    if lower.endswith(".png"):
        return ".png"
    if lower.endswith(".webp"):
        return ".webp"
    return ".jpg"


def obtener_imagen_respaldo(i, escena):
    local = buscar_imagen_local(carpeta, i)
    if local:
        return local

    ruta_img = f"{carpeta}/medio_{i}.jpg"
    prompt = escena.get("prompt_imagen") or "scientific documentary scene, dramatic cinematic lighting, ultra detailed, no text, no logos"
    url_poll = (
        "https://image.pollinations.ai/prompt/"
        + urllib.parse.quote(prompt)
        + f"?width=1280&height=720&nologo=true&seed={1000 + i}"
    )
    for _ in range(2):
        if descargar_archivo(url_poll, ruta_img) and validar_imagen(ruta_img):
            return ruta_img

    subprocess.run([
        "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=#0b132b:s=1920x1080:d=1",
        "-frames:v", "1", ruta_img
    ], check=True)
    return ruta_img


def preparar_medio_escena(i, escena):
    local_vid = buscar_video_local(carpeta, i)
    if local_vid:
        return "video", local_vid

    local_img = buscar_imagen_local(carpeta, i)
    if local_img:
        return "image", local_img

    ruta_vid = f"{carpeta}/medio_{i}.mp4"
    url = escena.get("url_medio", "")
    ruta_img = f"{carpeta}/medio_{i}{extension_imagen_desde_url(url)}"
    tipo = escena.get("tipo_medio", "image")

    if url:
        if tipo == "video":
            if descargar_archivo(url, ruta_vid) and validar_video(ruta_vid):
                return "video", ruta_vid
            print(f"Escena {i}: fallo video, intentando respaldo...", flush=True)
        else:
            if descargar_archivo(url, ruta_img) and validar_imagen(ruta_img):
                return "image", ruta_img
            print(f"Escena {i}: fallo imagen, intentando respaldo...", flush=True)

    return "image", obtener_imagen_respaldo(i, escena)


def renderizar_imagen_clip(i, ruta_medio, dur_clip, clip_out):
    w, h = dimensiones_imagen(ruta_medio)
    frames = math.ceil(dur_clip * 30) + 5
    den = max(frames, 1)
    modo = i % 4

    if modo == 0:
        zp = (
            f"zoompan=z='1.0+0.14*(on/{den})':d={frames}:"
            f"x='(iw-iw/zoom)*0.65':y='(ih-ih/zoom)*0.45':s=1920x1080:fps=30"
        )
    elif modo == 1:
        zp = (
            f"zoompan=z='1.14-0.14*(on/{den})':d={frames}:"
            f"x='(iw-iw/zoom)*0.35':y='(ih-ih/zoom)*0.50':s=1920x1080:fps=30"
        )
    elif modo == 2:
        zp = (
            f"zoompan=z='1.10+0.06*(on/{den})':d={frames}:"
            f"x='(iw-iw/zoom)*(0.15+0.70*(on/{den}))':y='(ih-ih/zoom)*0.50':s=1920x1080:fps=30"
        )
    else:
        zp = (
            f"zoompan=z='1.16-0.06*(on/{den})':d={frames}:"
            f"x='(iw-iw/zoom)*(0.85-0.70*(on/{den}))':y='(ih-ih/zoom)*0.45':s=1920x1080:fps=30"
        )

    if (w / max(h, 1)) < 0.90:
        filtro_img = (
            f"[0:v]split=2[a][b];"
            f"[a]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=25:5,eq=brightness=-0.12[bg];"
            f"[b]scale=1920:980:force_original_aspect_ratio=decrease[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2,scale=3840:2160,setsar=1,{zp},scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"
        )
        subprocess.run([
            "ffmpeg", "-y", "-i", ruta_medio,
            "-filter_complex", filtro_img,
            "-an", "-t", f"{dur_clip:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-color_range", "tv",
            clip_out
        ], check=True)
    else:
        subprocess.run([
            "ffmpeg", "-y", "-i", ruta_medio,
            "-vf", (
                "scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,setsar=1,"
                f"{zp},scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"
            ),
            "-an", "-t", f"{dur_clip:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-color_range", "tv",
            clip_out
        ], check=True)


def renderizar_video_sin_negro(i, ruta_medio, dur_clip, clip_out, escena):
    dur_vid = duracion_media(ruta_medio) or 0.0

    if dur_vid > 180:
        seeks = [30.0, 95.0, 220.0]
    elif dur_vid > 35:
        seeks = [15.0, 24.0, 0.0]
    else:
        seeks = [0.0]

    for seek in seeks:
        if dur_vid >= (seek + dur_clip + 0.5):
            subprocess.run([
                "ffmpeg", "-y", "-ss", f"{seek:.2f}", "-i", ruta_medio,
                "-vf", "scale=1920:1080:force_original_aspect_ratio=increase:out_color_matrix=bt709:out_range=tv,crop=1920:1080,setsar=1,fps=30,format=yuv420p",
                "-an", "-t", f"{dur_clip:.3f}",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-color_range", "tv",
                clip_out
            ], check=True)
        else:
            subprocess.run([
                "ffmpeg", "-y", "-stream_loop", "-1", "-i", ruta_medio,
                "-vf", "scale=1920:1080:force_original_aspect_ratio=increase:out_color_matrix=bt709:out_range=tv,crop=1920:1080,setsar=1,fps=30,format=yuv420p",
                "-an", "-t", f"{dur_clip:.3f}",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-color_range", "tv",
                clip_out
            ], check=True)

        if os.path.exists(clip_out) and os.path.getsize(clip_out) >= 85000:
            return
        print(f"Escena {i}: clip en seek={seek}s salio en negro ({os.path.getsize(clip_out)} bytes), probando otro punto...", flush=True)

    print(f"Escena {i}: video salio todo negro, cambiando a imagen de respaldo.", flush=True)
    ruta_respaldo = obtener_imagen_respaldo(i, escena)
    renderizar_imagen_clip(i, ruta_respaldo, dur_clip, clip_out)


with open(f"{carpeta}/escenas.json", "r", encoding="utf-8") as f:
    escenas = json.load(f)

n = len(escenas)
print(f"Total de escenas: {n} | Transicion de capitulo: {TRANS_CAPITULO_ELEGIDA}", flush=True)

duraciones = []
for i in range(n):
    dur = duracion_media(f"{carpeta}/escena_{i}.mp3")
    if not dur:
        raise RuntimeError(f"No se pudo leer duracion de escena_{i}.mp3")
    duraciones.append(dur)
    print(f"Escena {i}: {dur:.2f}s | cap={escenas[i].get('es_nuevo_capitulo', False)} | {escenas[i].get('tipo_medio')}", flush=True)

trans_saliente = []
for i in range(n - 1):
    es_cap = escenas[i + 1].get("es_nuevo_capitulo", False)
    trans_saliente.append(DUR_TRANS_CAPITULO if es_cap else DUR_TRANS_ESCENA)

TAM_BLOQUE = 6
bloques = [list(range(start, min(start + TAM_BLOQUE, n))) for start in range(0, n, TAM_BLOQUE)]

clips = []
for i in range(n):
    dur = duraciones[i]
    es_ultimo_de_bloque = any(i == b[-1] for b in bloques)
    extra = 0.0 if es_ultimo_de_bloque else trans_saliente[i]
    dur_clip = dur + extra

    tipo_medio, ruta_medio = preparar_medio_escena(i, escenas[i])
    clip_out = f"{carpeta}/clip_{i}.mp4"

    if tipo_medio == "video":
        renderizar_video_sin_negro(i, ruta_medio, dur_clip, clip_out, escenas[i])
    else:
        renderizar_imagen_clip(i, ruta_medio, dur_clip, clip_out)

    clips.append(clip_out)

archivos_bloque = []
for b_idx, indices in enumerate(bloques):
    bloque_out = f"{carpeta}/bloque_{b_idx}.mp4"
    if len(indices) == 1:
        subprocess.run(["cp", clips[indices[0]], bloque_out], check=True)
    else:
        inputs = []
        for idx in indices:
            inputs += ["-i", clips[idx]]

        filtro = ""
        offset = duraciones[indices[0]]
        salida_actual = "[0:v]"

        for k in range(1, len(indices)):
            idx_actual = indices[k]
            idx_prev = indices[k - 1]
            es_cap = escenas[idx_actual].get("es_nuevo_capitulo", False)
            tipo_t = TRANS_CAPITULO_ELEGIDA if es_cap else TRANS_ESCENA
            dur_t = trans_saliente[idx_prev]

            etiqueta_salida = f"[v{k}]" if k < len(indices) - 1 else "[vout]"
            filtro += f"{salida_actual}[{k}:v]xfade=transition={tipo_t}:duration={dur_t}:offset={offset:.3f}{etiqueta_salida};"
            salida_actual = etiqueta_salida
            if k < len(indices) - 1:
                offset += duraciones[idx_actual]

        filtro = filtro.rstrip(";")
        subprocess.run([
            "ffmpeg", "-y", *inputs,
            "-filter_complex", filtro,
            "-map", "[vout]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-color_range", "tv",
            bloque_out
        ], check=True)

    archivos_bloque.append(bloque_out)

with open(f"{carpeta}/lista_bloques.txt", "w", encoding="utf-8") as f:
    for b in archivos_bloque:
        f.write(f"file '{os.path.basename(b)}'\n")

subprocess.run([
    "ffmpeg", "-y", "-f", "concat", "-safe", "0",
    "-i", f"{carpeta}/lista_bloques.txt",
    "-c", "copy", f"{carpeta}/video_mudo.mp4"
], check=True)

with open(f"{carpeta}/lista_audio.txt", "w", encoding="utf-8") as f:
    for i in range(n):
        f.write(f"file 'escena_{i}.mp3'\n")

subprocess.run([
    "ffmpeg", "-y", "-f", "concat", "-safe", "0",
    "-i", f"{carpeta}/lista_audio.txt",
    f"{carpeta}/narracion_completa.wav"
], check=True)

duracion_total = sum(duraciones)

musicas = sorted(glob.glob("assets/music/*.mp3"))
if musicas:
    musica_elegida = random.choice(musicas)
    print(f"Musica elegida: {musica_elegida}", flush=True)
    fade_inicio = max(0, duracion_total - 3.0)
    subprocess.run([
        "ffmpeg", "-y",
        "-i", f"{carpeta}/narracion_completa.wav",
        "-stream_loop", "-1", "-i", musica_elegida,
        "-filter_complex",
        f"[0:a]volume=1.56[narracion];"
        f"[1:a]volume=0.18,afade=t=in:st=0:d=2,afade=t=out:st={fade_inicio:.2f}:d=3[musica];"
        f"[narracion][musica]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[audio_final]",
        "-map", "[audio_final]",
        f"{carpeta}/audio_con_musica.wav"
    ], check=True)
    audio_base = f"{carpeta}/audio_con_musica.wav"
else:
    audio_base = f"{carpeta}/narracion_completa.wav"

puntos_capitulos = []
acumulado = 0.0
for i in range(n):
    if i > 0 and escenas[i].get("es_nuevo_capitulo", False):
        puntos_capitulos.append(acumulado)
    acumulado += duraciones[i]

efectos = sorted(glob.glob("assets/efectos/*.mp3"))
if efectos and puntos_capitulos:
    efecto_elegido = random.choice(efectos)
    print(f"Efecto de capitulo elegido: {efecto_elegido} en {len(puntos_capitulos)} puntos", flush=True)
    inputs_ef = []
    for _ in puntos_capitulos:
        inputs_ef += ["-i", efecto_elegido]

    filtro_ef = "[0:a]anull[base];"
    mezcla = ["[base]"]
    for idx, punto in enumerate(puntos_capitulos):
        delay_ms = int(punto * 1000)
        et = f"[ef{idx}]"
        filtro_ef += f"[{idx+1}:a]adelay={delay_ms}|{delay_ms},volume=0.45{et};"
        mezcla.append(et)

    filtro_ef += "".join(mezcla) + (
        f"amix=inputs={len(mezcla)}:duration=first:dropout_transition=0:normalize=0[mix];"
        f"[mix]alimiter=limit=0.95[aout]"
    )
    subprocess.run([
        "ffmpeg", "-y", "-i", audio_base, *inputs_ef,
        "-filter_complex", filtro_ef, "-map", "[aout]",
        f"{carpeta}/audio_final.wav"
    ], check=True)
    audio_para_video = f"{carpeta}/audio_final.wav"
else:
    audio_para_video = audio_base

logo_path = "assets/logo.png"
if os.path.exists(logo_path):
    subprocess.run([
        "ffmpeg", "-y",
        "-i", f"{carpeta}/video_mudo.mp4",
        "-i", audio_para_video,
        "-loop", "1", "-i", logo_path,
        "-filter_complex",
        "[0:v]format=yuv420p[base];"
        "[2:v]scale=140:-1,format=rgba,colorchannelmixer=aa=0.75[logo];"
        "[base][logo]overlay=x=W-w-40:y=40:shortest=1[vfinal]",
        "-map", "[vfinal]", "-map", "1:a",
        "-c:v", "libx264", "-preset", "fast", "-crf", "21",
        "-profile:v", "high", "-level", "4.2", "-pix_fmt", "yuv420p", "-color_range", "tv",
        "-r", "30",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart", "-shortest",
        f"{carpeta}/video_final.mp4"
    ], check=True)
else:
    subprocess.run([
        "ffmpeg", "-y",
        "-i", f"{carpeta}/video_mudo.mp4",
        "-i", audio_para_video,
        "-c:v", "libx264", "-preset", "fast", "-crf", "21",
        "-profile:v", "high", "-level", "4.2", "-pix_fmt", "yuv420p", "-color_range", "tv",
        "-r", "30",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart", "-shortest",
        f"{carpeta}/video_final.mp4"
    ], check=True)

print("Video final largo generado correctamente.", flush=True)
