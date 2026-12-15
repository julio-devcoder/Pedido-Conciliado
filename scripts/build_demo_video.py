#!/usr/bin/env python3
"""Render the 1920x1080 30fps demo video for Pedido Conciliado (Shopify Bounty).

Matches the dark-slate editorial style and smooth crossfade pacing of the
reference hackathon demo, using real live screenshots from Shopify and CloudFront.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FRAMES_DIR = ROOT / "video" / "frames"
OUT_VIDEO = ROOT / "video" / "Pedido_Conciliado_Demo_SinVoz.mp4"

# Real screenshots captured from live deployment (zero secrets, zero PII)
SS_STOREFRONT = Path(
    r"C:\Users\july2\.gemini\antigravity\brain\f9213a54-836a-4f8f-9c25-7718289202fc\.system_generated\steps\936\media_0.png"
)
SS_LIVE_QR = Path(
    r"C:\Users\july2\.gemini\antigravity\brain\ed18067d-cbd1-498f-9b3a-40a4c81724ee\.user_uploaded\media_1797370956403_7b514b1e.png"
)
SS_SHOPIFY_PAID = Path(
    r"C:\Users\july2\.gemini\antigravity\brain\f9213a54-836a-4f8f-9c25-7718289202fc\.system_generated\steps\1032\media_0.png"
)

W, H = 1920, 1080
BG = (11, 18, 32)
CARD = (17, 28, 48)
CARD_ALT = (21, 35, 58)
BORDER = (34, 52, 82)
EMERALD = (16, 185, 129)
EMERALD_DARK = (11, 56, 48)
AMBER = (245, 158, 11)
AMBER_DARK = (58, 42, 20)
SKY = (56, 189, 248)
SKY_DARK = (16, 48, 72)
WHITE = (248, 250, 252)
MUTED = (148, 163, 184)
SOFT = (203, 213, 225)

FONT_REG = r"C:\Windows\Fonts\segoeui.ttf"
FONT_BOLD = r"C:\Windows\Fonts\segoeuib.ttf"
FONT_SEMI = r"C:\Windows\Fonts\seguisb.ttf"
FONT_MONO = r"C:\Windows\Fonts\consola.ttf"


def font(size: int, weight: str = "reg") -> ImageFont.FreeTypeFont:
    path = {
        "bold": FONT_BOLD,
        "semi": FONT_SEMI if Path(FONT_SEMI).exists() else FONT_BOLD,
        "mono": FONT_MONO,
        "reg": FONT_REG,
    }[weight]
    return ImageFont.truetype(path, size)


def wrap_text(draw: ImageDraw.ImageDraw, text: str, fnt: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if draw.textlength(cand, font=fnt) <= max_w:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def draw_wrapped(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    fnt: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int],
    max_w: int,
    line_gap: int = 8,
) -> int:
    x, y = xy
    for line in wrap_text(draw, text, fnt, max_w):
        draw.text((x, y), line, font=fnt, fill=fill)
        bbox = draw.textbbox((x, y), line, font=fnt)
        y = bbox[3] + line_gap
    return y


def draw_pill(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    bg: tuple[int, int, int],
    fg: tuple[int, int, int],
    border: tuple[int, int, int] | None = None,
    size: int = 20,
) -> tuple[int, int, int, int]:
    f = font(size, "bold")
    x, y = xy
    tw = int(draw.textlength(text, font=f))
    pw, ph = tw + 36, size + 22
    draw.rounded_rectangle([x, y, x + pw, y + ph], radius=ph // 2, fill=bg, outline=border or bg, width=2)
    draw.text((x + 18, y + 9), text, font=f, fill=fg)
    return (x, y, x + pw, y + ph)


def base_canvas(eyebrow: str, eyebrow_color: tuple[int, int, int] = EMERALD) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)
    # Subtle top-right & bottom-left glow accents
    draw.ellipse([1420, -240, 2120, 460], fill=(16, 40, 56))
    draw.ellipse([-260, 720, 440, 1420], fill=(14, 34, 44))
    # Eyebrow pill
    bg_pill = EMERALD_DARK if eyebrow_color == EMERALD else (AMBER_DARK if eyebrow_color == AMBER else SKY_DARK)
    draw_pill(draw, (88, 56), eyebrow, bg_pill, eyebrow_color, border=eyebrow_color, size=18)
    # Top-right brand mark
    f_brand = font(22, "bold")
    f_sub = font(18, "reg")
    brand = "Pedido Conciliado"
    sub = "CoDi® vía API de pey · Shopify"
    bw = int(draw.textlength(brand, font=f_brand))
    sw = int(draw.textlength(sub, font=f_sub))
    draw.text((W - 88 - bw, 56), brand, font=f_brand, fill=WHITE)
    draw.text((W - 88 - sw, 86), sub, font=f_sub, fill=MUTED)
    return img, draw


def paste_rounded_frame(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    src_path: Path,
    box: tuple[int, int, int, int],
    title_bar: str,
    crop_box: tuple[int, int, int, int] | None = None,
) -> None:
    x1, y1, x2, y2 = box
    fw, fh = x2 - x1, y2 - y1
    bar_h = 44
    # Outer card
    draw.rounded_rectangle([x1, y1, x2, y2], radius=18, fill=(22, 32, 52), outline=BORDER, width=2)
    # Window dots + URL bar
    for idx, col in enumerate([(239, 68, 68), (245, 158, 11), (16, 185, 129)]):
        cx = x1 + 22 + idx * 20
        cy = y1 + 22
        draw.ellipse([cx - 5, cy - 5, cx + 5, cy + 5], fill=col)
    draw.text((x1 + 92, y1 + 11), title_bar, font=font(17, "mono"), fill=MUTED)

    im = Image.open(src_path).convert("RGB")
    if crop_box:
        im = im.crop(crop_box)
    avail_w = fw - 16
    avail_h = fh - bar_h - 12
    scale = min(avail_w / im.width, avail_h / im.height)
    nw, nh = int(im.width * scale), int(im.height * scale)
    resized = im.resize((nw, nh), Image.Resampling.LANCZOS)
    px = x1 + 8 + (avail_w - nw) // 2
    py = y1 + bar_h + (avail_h - nh) // 2
    # Rounded mask
    mask = Image.new("L", (nw, nh), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, nw, nh], radius=10, fill=255)
    canvas.paste(resized, (px, py), mask)


def draw_footer(draw: ImageDraw.ImageDraw, left: str, right: str) -> None:
    draw.line([(88, H - 72), (W - 88, H - 72)], fill=BORDER, width=1)
    draw.text((88, H - 52), left, font=font(19, "reg"), fill=MUTED)
    rw = int(draw.textlength(right, font=font(19, "mono")))
    draw.text((W - 88 - rw, H - 52), right, font=font(19, "mono"), fill=EMERALD)


def render_s01() -> Image.Image:
    img, draw = base_canvas("01 · EL PROBLEMA REAL EN MÉXICO", AMBER)
    draw_wrapped(
        draw,
        (88, 140),
        "Conciliar transferencias manuales en Shopify no debería tomar horas.",
        font(56, "bold"),
        WHITE,
        1520,
        line_gap=10,
    )
    draw_wrapped(
        draw,
        (88, 300),
        "Miles de comercios en México aceptan pagos manuales para vender más, pero pierden tiempo y control operativo al confirmar cada depósito.",
        font(27, "reg"),
        SOFT,
        1420,
    )

    cards = [
        (
            "CAPTURAS POR WHATSAPP",
            AMBER,
            "Validación manual lenta",
            "Revisar comprobantes uno por uno, buscar referencias bancarias y marcar pedidos a mano retrasa los envíos.",
        ),
        (
            "RIESGO DE ERRORES Y DUPLICADOS",
            (248, 113, 113),
            "Montos distintos o pagos dobles",
            "Sin verificación criptográfica bancaria, un importe incompleto o un pago repetido puede acreditarse por error.",
        ),
        (
            "PEDIDOS PENDIENTES SIN SEGUIMIENTO",
            SKY,
            "Ventas creadas sin cobro ágil",
            "Cuando un cliente elige pago manual o compra por redes sociales, no recibe un QR CoDi de monto exacto al instante.",
        ),
    ]
    cw, ch = 550, 420
    gap = 47
    y0 = 440
    for i, (tag, col, title, desc) in enumerate(cards):
        x0 = 88 + i * (cw + gap)
        draw.rounded_rectangle([x0, y0, x0 + cw, y0 + ch], radius=22, fill=CARD, outline=BORDER, width=2)
        draw.ellipse([x0 + 32, y0 + 36, x0 + 48, y0 + 52], fill=col)
        draw.text((x0 + 60, y0 + 30), tag, font=font(18, "bold"), fill=col)
        y_next = draw_wrapped(draw, (x0 + 32, y0 + 96), title, font(32, "bold"), WHITE, cw - 64)
        draw_wrapped(draw, (x0 + 32, y_next + 18), desc, font(23, "reg"), SOFT, cw - 64, line_gap=10)

    draw_footer(draw, "Hackatón México 2026 · Shopify Bounty", "Problema -> Conciliación CoDi automática")
    return img


def render_s02() -> Image.Image:
    img, draw = base_canvas("02 · PRESENTACIÓN", EMERALD)
    draw.text((88, 145), "Pedido Conciliado", font=font(76, "bold"), fill=WHITE)
    draw_wrapped(
        draw,
        (88, 250),
        "Aplicación independiente para Shopify que integra CoDi® mediante el API de pey, desplegada 100% con AWS CDK.",
        font(30, "reg"),
        SOFT,
        1560,
    )

    cards = [
        (
            "01",
            EMERALD,
            "Commerce (Cobro y conciliación)",
            "Lee pedidos manuales elegibles en MXN, genera QR CoDi de monto exacto vía POST /codi/qr y marca pagado en Shopify con orderMarkAsPaid.",
        ),
        (
            "02",
            SKY,
            "Recover y Social (Motor común)",
            "Clasifica pedidos por etiquetas/origen y genera enlaces opacos temporales /pay/{token} con Push CoDi (POST /codi/pn) y mensaje manual para WhatsApp.",
        ),
        (
            "03",
            AMBER,
            "Rigor Financiero + AWS CDK",
            "Centavos enteros, Standard Webhooks, Outbox en DynamoDB + SQS/DLQ y bloqueo atómico con lease contra carreras y duplicados.",
        ),
    ]
    cw, ch = 550, 460
    gap = 47
    y0 = 395
    for i, (num, col, title, desc) in enumerate(cards):
        x0 = 88 + i * (cw + gap)
        draw.rounded_rectangle([x0, y0, x0 + cw, y0 + ch], radius=22, fill=CARD, outline=BORDER, width=2)
        draw_pill(draw, (x0 + 32, y0 + 32), num, CARD_ALT, col, border=col, size=22)
        y_next = draw_wrapped(draw, (x0 + 32, y0 + 108), title, font(32, "bold"), WHITE, cw - 64)
        draw_wrapped(draw, (x0 + 32, y_next + 18), desc, font(23, "reg"), SOFT, cw - 64, line_gap=10)

    draw_footer(draw, "Un solo motor serverless en Python 3.12 · Sin tocar el checkout nativo de Shopify", "https://d5hqpo34lt85t.cloudfront.net")
    return img


def render_s03() -> Image.Image:
    img, draw = base_canvas("03 · TIENDA SHOPIFY EN VIVO", EMERALD)
    draw.text((88, 132), "Tienda real conectada: Café Monte Albán", font=font(48, "bold"), fill=WHITE)
    draw.text((88, 198), "pey-connect-demo.myshopify.com · País: México · Moneda: MXN", font=font(24, "mono"), fill=EMERALD)

    # Left: real storefront screenshot
    paste_rounded_frame(
        img,
        draw,
        SS_STOREFRONT,
        (88, 254, 980, 965),
        "https://pey-connect-demo.myshopify.com/",
        crop_box=(0, 0, 948, 865),
    )

    # Right: 4 verified integration points
    items = [
        ("Catálogo real en MXN", "Productos listos incluyendo 'Prueba CoDi $0.01 MXN — Postal Digital' para pruebas reales en producción.", EMERALD),
        ("Método manual nativo: CoDi", "Activado en Settings -> Payments sin inyectar opciones no autorizadas en el checkout de Shopify.", SKY),
        ("Webhook orders/create (HMAC-SHA256)", "Al confirmar el pedido en Shopify, el backend genera automáticamente la intención CoDi y su QR de Banxico.", AMBER),
        ("Protected Customer Data Nivel 1", "Acceso aprobado para consultar pedidos (GraphQL 2026-10) sin solicitar datos PII innecesarios.", EMERALD),
    ]
    x0 = 1020
    cw = 812
    ch = 158
    for i, (t, d, col) in enumerate(items):
        y0 = 254 + i * 180
        draw.rounded_rectangle([x0, y0, x0 + cw, y0 + ch], radius=18, fill=CARD, outline=BORDER, width=2)
        draw.rounded_rectangle([x0, y0 + 24, x0 + 6, y0 + ch - 24], radius=3, fill=col)
        draw.text((x0 + 28, y0 + 20), t, font=font(25, "bold"), fill=WHITE)
        draw_wrapped(draw, (x0 + 28, y0 + 62), d, font(21, "reg"), SOFT, cw - 52, line_gap=6)

    draw_footer(draw, "Integración oficial Shopify Admin GraphQL 2026-10 + API pey", "orders/create -> POST /codi/qr")
    return img


def render_s04() -> Image.Image:
    img, draw = base_canvas("04 · PRUEBA REAL EN VIVO ($0.01 MXN)", EMERALD)
    draw.text((88, 128), "Pago real CoDi ($0.01 MXN) conciliado automáticamente en ~3 s", font=font(44, "bold"), fill=WHITE)

    # Left: Real Pedido Conciliado screenshot with Banxico QR
    paste_rounded_frame(
        img,
        draw,
        SS_LIVE_QR,
        (88, 206, 980, 965),
        "https://d5hqpo34lt85t.cloudfront.net/ · codiQrId: 35ad3d16e1",
    )

    # Top-right: Real Shopify Admin #1001 Pagado (cropped cleanly to hide personal address/email/phone)
    paste_rounded_frame(
        img,
        draw,
        SS_SHOPIFY_PAID,
        (1015, 206, 1832, 620),
        "https://admin.shopify.com/store/pey-connect-demo/orders/19074815000736",
        crop_box=(220, 0, 958, 465),
    )

    # Bottom-right: Real verified AWS CloudWatch + DynamoDB trace
    y_box = 644
    draw.rounded_rectangle([1015, y_box, 1832, 965], radius=18, fill=CARD, outline=EMERALD, width=2)
    draw.text((1042, y_box + 20), "Evidencia verificada en AWS (15/12/2026)", font=font(24, "bold"), fill=EMERALD)
    steps = [
        ("21:42:05Z", "Webhook codi.qr.payment_received verificado (Standard Webhooks)"),
        ("21:42:06Z", "EVENT# + TXN# 01M9XTFHHS3DNJTGG9SB77MB14 + OUTBOX# -> SQS"),
        ("21:42:09Z", "Lock atómico + monto exacto 1 cts -> orderMarkAsPaid en Shopify"),
        ("RESULTADO", "Shopify #1001 = PAID (0,01 $ MXN) · Auto-refresh UI cada 3 s"),
    ]
    for idx, (ts, msg) in enumerate(steps):
        sy = y_box + 68 + idx * 60
        draw.text((1042, sy), ts, font=font(19, "mono"), fill=AMBER if idx < 3 else EMERALD)
        draw.text((1175, sy), msg, font=font(19, "reg"), fill=WHITE if idx == 3 else SOFT)

    draw_footer(draw, "TrackingKey: 2026121540014CODI0000493239840 · Banco real vía api.pey.mx", "PENDING -> PAID en 3.5s")
    return img


def render_s05() -> Image.Image:
    img, draw = base_canvas("05 · RECOVER, SOCIAL Y VISTA MÓVIL /pay/{token}", SKY)
    draw.text((88, 132), "Un mismo motor para pedidos pendientes y canal social", font=font(48, "bold"), fill=WHITE)
    draw.text((88, 198), "Enlaces temporales opacos sin exponer datos del cliente ni historial de pedidos", font=font(24, "reg"), fill=SOFT)

    # Left: Sleek mobile preview mockup of /pay/{token}
    mx1, my1, mx2, my2 = 120, 260, 620, 965
    draw.rounded_rectangle([mx1, my1, mx2, my2], radius=38, fill=(24, 34, 54), outline=(71, 85, 105), width=4)
    # Inner white mobile card
    ix1, iy1, ix2, iy2 = mx1 + 22, my1 + 36, mx2 - 22, my2 - 28
    draw.rounded_rectangle([ix1, iy1, ix2, iy2], radius=24, fill=(255, 255, 255))
    draw.text((ix1 + 26, iy1 + 26), "Café Monte Albán", font=font(20, "reg"), fill=(100, 116, 139))
    draw_pill(draw, (ix2 - 165, iy1 + 18), "Pedido #1001", (238, 246, 255), (0, 76, 151), size=16)
    draw.text((ix1 + 26, iy1 + 72), "$0.01 MXN", font=font(44, "bold"), fill=(15, 23, 42))
    draw.text((ix1 + 26, iy1 + 132), "Referencia numérica CoDi: 1001", font=font(18, "reg"), fill=(71, 85, 105))

    # Paste cropped real QR from SS_LIVE_QR into the mobile frame (pure QR square)
    qr_im = Image.open(SS_LIVE_QR).convert("RGB").crop((162, 578, 368, 784))
    qr_size = 225
    qr_res = qr_im.resize((qr_size, qr_size), Image.Resampling.NEAREST)
    qx = ix1 + ((ix2 - ix1) - qr_size) // 2
    img.paste(qr_res, (qx, iy1 + 174))

    draw.text((ix1 + 42, iy1 + 414), "Escanea desde CoDi® de tu banco", font=font(18, "bold"), fill=(15, 23, 42))
    # Push CoDi consent box preview
    draw.rounded_rectangle([ix1 + 22, iy1 + 455, ix2 - 22, iy1 + 598], radius=12, fill=(248, 250, 252), outline=(203, 213, 225), width=1)
    draw.text((ix1 + 36, iy1 + 468), "O solicita Push CoDi a tu celular:", font=font(17, "bold"), fill=(15, 23, 42))
    draw.rounded_rectangle([ix1 + 36, iy1 + 500, ix2 - 36, iy1 + 538], radius=8, fill=(255, 255, 255), outline=(203, 213, 225), width=1)
    draw.text((ix1 + 48, iy1 + 508), "10 dígitos + consentimiento explícito", font=font(16, "reg"), fill=(100, 116, 139))
    draw.rounded_rectangle([ix1 + 36, iy1 + 548, ix2 - 36, iy1 + 584], radius=8, fill=(0, 128, 96))
    draw.text((ix1 + 106, iy1 + 554), "Enviar cobro Push CoDi", font=font(16, "bold"), fill=WHITE)

    # Right: 4 Recover/Social/Security cards
    cards = [
        ("Enlaces opacos de alta entropía", "Token secrets.token_urlsafe(32) almacenado solo como SHA-256 en DynamoDB + cabecera Referrer-Policy: no-referrer.", SKY),
        ("Flujo Recover y Social sobre etiquetas reales", "Orders con tags 'recover' o 'social' / sourceName de redes reutilizan el mismo motor y enlace temporal.", EMERALD),
        ("Push CoDi con consentimiento y Rate Limit", "POST /codi/pn limitado por token (3/10m) e IP (10/10m). Los teléfonos jamás se persisten y se redactan en auditoría.", AMBER),
        ("WhatsApp manual asistido (sin spam)", "Plantilla editable para que el operador humano comparta el enlace de pago en 1 clic.", SKY),
    ]
    rx0, rw = 700, 1132
    for idx, (t, d, col) in enumerate(cards):
        ry0 = 260 + idx * 182
        draw.rounded_rectangle([rx0, ry0, rx0 + rw, ry0 + 160], radius=18, fill=CARD, outline=BORDER, width=2)
        draw.rounded_rectangle([rx0, ry0 + 22, rx0 + 6, ry0 + 138], radius=3, fill=col)
        draw.text((rx0 + 28, ry0 + 22), t, font=font(26, "bold"), fill=WHITE)
        draw_wrapped(draw, (rx0 + 28, ry0 + 64), d, font(21, "reg"), SOFT, rw - 56, line_gap=6)

    draw_footer(draw, "Sin exponer email, dirección ni lista de pedidos al comprador", "GET /api/public/pay/{token}")
    return img


def render_s06() -> Image.Image:
    img, draw = base_canvas("06 · ARQUITECTURA AWS CDK Y EXCEPCIONES", EMERALD)
    draw.text((88, 132), "100% Serverless en AWS CDK · 18/18 Pruebas", font=font(48, "bold"), fill=WHITE)
    draw.text((88, 198), "Despliegue reproducible con un solo comando cdk deploy (backend + Layer + BucketDeployment)", font=font(24, "reg"), fill=SOFT)

    # Architecture blocks
    nodes = [
        (88, 280, 470, 460, "Shopify Admin & Comprador", "CloudFront OAC + S3 Privado\nSPA React + runtime config.json", SKY),
        (540, 280, 910, 460, "API Gateway HTTP API", "Rutas Admin JWT / Token\n/api/public/pay y /webhooks/*", EMERALD),
        (980, 280, 1410, 460, "4 Lambdas Python 3.12", "ApiHandler · WebhookHandler\nReconciliationWorker · Outbox", EMERALD),
        (1480, 280, 1832, 460, "Pey CoDi & Shopify", "POST /codi/qr y /codi/pn\nGraphQL orderMarkAsPaid", AMBER),
        (540, 520, 1150, 720, "DynamoDB Single-Table + Lease Lock", "Centavos int · EVENT# dedup · LOCK#orderGid condicional\nImpide acreditar dos veces ante carreras o reenvíos", EMERALD),
        (1210, 520, 1832, 720, "SQS + DLQ + EventBridge + Secrets Manager", "Outbox durable cada 1 min · Alarmas CloudWatch\nSecretos aislados (nunca en código ni repositorio)", SKY),
    ]
    for x1, y1, x2, y2, title, body, col in nodes:
        draw.rounded_rectangle([x1, y1, x2, y2], radius=18, fill=CARD, outline=col, width=2)
        draw.text((x1 + 24, y1 + 22), title, font=font(24, "bold"), fill=col)
        draw_wrapped(draw, (x1 + 24, y1 + 66), body, font(20, "reg"), SOFT, x2 - x1 - 48, line_gap=8)

    # Horizontal arrows
    for ax1, ay, ax2 in [(478, 370, 532), (918, 370, 972), (1418, 370, 1472)]:
        draw.line([(ax1, ay), (ax2, ay)], fill=EMERALD, width=3)
        draw.polygon([(ax2, ay), (ax2 - 12, ay - 7), (ax2 - 12, ay + 7)], fill=EMERALD)
    # Vertical arrows to DynamoDB & SQS
    for vx in (1080, 1300):
        draw.line([(vx, 466), (vx, 512)], fill=EMERALD, width=3)
        draw.polygon([(vx, 516), (vx - 7, 504), (vx + 7, 504)], fill=EMERALD)

    # Bottom verification bar
    draw.rounded_rectangle([88, 765, 1832, 955], radius=20, fill=CARD_ALT, outline=EMERALD, width=2)
    draw_pill(draw, (118, 795), "pytest: 18/18 PASSED (0.75s)", EMERALD_DARK, EMERALD, border=EMERALD, size=22)
    draw_pill(draw, (530, 795), "cdk synth & deploy: REPRODUCIBLE", SKY_DARK, SKY, border=SKY, size=22)
    draw_pill(draw, (1060, 795), "Excepciones explícitas (sin auto-crédito)", AMBER_DARK, AMBER, border=AMBER, size=22)
    draw_wrapped(
        draw,
        (118, 868),
        "Validado contra: firma/timestamp inválido (401), pago paralelo duplicado (EXCEPTION_DUPLICATE), mismo transactionId en 2 workers (1 mutación), monto distinto, pago tardío, timeout Shopify antes/después de efecto y recuperación Outbox.",
        font(21, "reg"),
        SOFT,
        1680,
    )

    draw_footer(draw, "Stack obligatorio del Shopify Bounty: AWS CDK + API Gateway + Lambda Python + DynamoDB", "PeyConnect-dev · us-east-2")
    return img


def render_s07() -> Image.Image:
    img, draw = base_canvas("07 · CIERRE · SHOPIFY BOUNTY", EMERALD)
    draw.text((88, 175), "Pedido Conciliado", font=font(78, "bold"), fill=WHITE)
    draw_wrapped(
        draw,
        (88, 285),
        "Menos tiempo revisando capturas. Cero cobros duplicados. Integración real de CoDi® mediante el API de pey para comercios mexicanos en Shopify.",
        font(32, "reg"),
        SOFT,
        1540,
        line_gap=10,
    )

    info = [
        ("Demo en vivo (CloudFront)", "https://d5hqpo34lt85t.cloudfront.net", EMERALD),
        ("Tienda Shopify de prueba", "https://pey-connect-demo.myshopify.com  (clave: tighao)", SKY),
        ("Repositorio público (CDK + Python + React)", "https://github.com/julio-devcoder/Pedido-Conciliado", AMBER),
    ]
    for i, (lbl, val, col) in enumerate(info):
        y0 = 460 + i * 124
        draw.rounded_rectangle([88, y0, 1832, y0 + 98], radius=16, fill=CARD, outline=BORDER, width=2)
        draw.text((120, y0 + 18), lbl, font=font(20, "bold"), fill=col)
        draw.text((120, y0 + 50), val, font=font(26, "mono"), fill=WHITE)

    draw_pill(draw, (88, 865), "Candidatura: Shopify Bounty · Hackatón México 2026", EMERALD_DARK, EMERALD, border=EMERALD, size=24)
    draw_footer(draw, "Aplicación independiente — integra CoDi® mediante el API de pey", "Gracias")
    return img


def main() -> int:
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)
    OUT_VIDEO.parent.mkdir(parents=True, exist_ok=True)

    scenes = [
        ("s01.png", 20.0, render_s01),
        ("s02.png", 21.0, render_s02),
        ("s03.png", 22.0, render_s03),
        ("s04.png", 27.0, render_s04),
        ("s05.png", 20.0, render_s05),
        ("s06.png", 22.0, render_s06),
        ("s07.png", 16.0, render_s07),
    ]

    for fname, _, fn in scenes:
        im = fn()
        out_p = FRAMES_DIR / fname
        im.save(out_p, quality=95)
        print("Rendered:", out_p.name)

    fade = 0.6
    inputs: list[str] = []
    for fname, dur, _ in scenes:
        inputs.extend(["-loop", "1", "-t", f"{dur:.2f}", "-i", str(FRAMES_DIR / fname)])

    # Build xfade filter chain in a script file
    filter_lines: list[str] = []
    for i in range(len(scenes)):
        filter_lines.append(f"[{i}:v]fps=30,scale=1920:1080,format=yuv420p,setsar=1[v{i}];")

    cur_label = "v0"
    acc = scenes[0][1]
    for i in range(1, len(scenes)):
        offset = acc - fade
        next_label = f"xf{i}" if i < len(scenes) - 1 else "vout"
        filter_lines.append(
            f"[{cur_label}][v{i}]xfade=transition=fade:duration={fade:.2f}:offset={offset:.2f}[{next_label}];"
        )
        cur_label = next_label
        acc = offset + scenes[i][1]

    filter_script = FRAMES_DIR / "xfade.txt"
    filter_script.write_text("\n".join(filter_lines).rstrip(";"), encoding="utf-8")

    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "warning",
        *inputs,
        "-/filter_complex",
        str(filter_script),
        "-map",
        "[vout]",
        "-c:v",
        "libopenh264",
        "-b:v",
        "4500k",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(OUT_VIDEO),
    ]
    print("Running ffmpeg...")
    res = subprocess.run(cmd, check=False)
    if res.returncode != 0:
        return res.returncode

    print(f"Video built: {OUT_VIDEO} (expected ~{acc:.1f}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
