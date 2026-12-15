import { useEffect, useRef } from "react";
import QRCode from "qrcode";

interface Props {
  value: string;
  size?: number;
  label?: string;
}

export function QrCodeCanvas({ value, size = 220, label = "Código QR CoDi Banxico" }: Props) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    if (!canvasRef.current || !value) return;
    QRCode.toCanvas(canvasRef.current, value, {
      width: size,
      margin: 2,
      errorCorrectionLevel: "M",
      color: { dark: "#111827", light: "#ffffff" },
    }).catch(() => {
      // Fallback handled by accessible text below
    });
  }, [value, size]);

  return (
    <div className="qr-box">
      <canvas ref={canvasRef} aria-label={label} role="img" />
      <p className="muted" style={{ marginTop: 8, marginBottom: 0, textAlign: "center" }}>
        Escanea desde la sección <strong>CoDi</strong> de tu app bancaria en México.
      </p>
    </div>
  );
}
