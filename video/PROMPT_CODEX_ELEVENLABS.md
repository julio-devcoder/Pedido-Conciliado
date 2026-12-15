# Prompt listo para copiar y pegar en Codex (con integración ElevenLabs)

Copia y pega este prompt exacto en tu sesión de Codex que tiene conectada la herramienta/MCP de ElevenLabs:

```text
Tengo un video demo ya renderizado en 1920x1080 30fps sin audio y un guion cronometrado en español de México. Tu tarea es generar la locución con ElevenLabs y producir el video final con audio y subtítulos listos para entregar al Hackatón México 2026 (Shopify Bounty, máximo 3 minutos).

Archivos exactos en el workspace:
- Video base sin audio: D:\julito\1MIO\pey_connect\video\Pedido_Conciliado_Demo_SinVoz.mp4
- Guion cronometrado por escena: D:\julito\1MIO\pey_connect\video\guion_voz_elevenlabs.json
- Video final de salida: D:\julito\1MIO\pey_connect\video\Pedido_Conciliado_Demo_Hackaton2026.mp4

Instrucciones paso a paso:
1. Lee `D:\julito\1MIO\pey_connect\video\guion_voz_elevenlabs.json`.
2. Usa ElevenLabs (`eleven_multilingual_v2`, voz en español latinoamericano/mexicano clara, natural y profesional; velocidad ~1.0–1.05) para generar un archivo MP3 por cada uno de los 7 segmentos (`s01` a `s07`) dentro de `D:\julito\1MIO\pey_connect\video\audio\`.
3. Mide con `ffprobe` la duración real de cada MP3. Si algún segmento excede `max_duration_sec`, ajusta ligeramente el ritmo (`atempo` <= 1.12) o regenera ese segmento más conciso para que jamás invada la escena siguiente.
4. Genera también un archivo de subtítulos `D:\julito\1MIO\pey_connect\video\subtitulos.srt` sincronizado con los tiempos reales (`start_sec` hasta `start_sec + duration`).
5. Con `ffmpeg`, combina los 7 audios en sus `start_sec` exactos (`adelay` + `amix` normalizado, 48kHz stereo AAC) sobre `Pedido_Conciliado_Demo_SinVoz.mp4` (sin re-codificar el video si usas `-c:v copy`, o con `libopenh264` si quemas subtítulos limpios en la franja inferior).
6. Verifica el video final `D:\julito\1MIO\pey_connect\video\Pedido_Conciliado_Demo_Hackaton2026.mp4` con `ffprobe` (video H.264 1920x1080 + audio AAC, duración total <= 155s) y reporta los resultados reales.
```
