import { useEffect, useState } from "react";
import { Image } from "antd";
import * as api from "../services/api";

const PLACEHOLDER =
  "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='48' height='48'><rect width='48' height='48' fill='%23f0f0f0'/><text x='24' y='29' font-size='10' text-anchor='middle' fill='%23999'>无图</text></svg>";

function normalizeUrl(u?: string) {
  if (!u) return "";
  if (u.startsWith("//")) return "https:" + u;
  if (u.startsWith("http://")) return "https://" + u.slice(7);
  return u;
}

// alicdn serves resized/transcoded copies via a suffix (also turns .heic into
// jpeg). Originals are often ~1MB, far too big for a 48px thumbnail.
function thumbUrl(u: string) {
  try {
    const h = new URL(u).hostname;
    if (!/(^|\.)alicdn\.com$/.test(h) || /_\d+x\d+[^/]*\.(jpg|webp)$/i.test(u)) return u;
    return `${u}_200x200.jpg`;
  } catch {
    return u;
  }
}

// Direct load first (no Referer, alicdn hotlink check); on error fall back to
// the backend proxy, then to a placeholder.
export default function ItemImage({ url }: { url?: string }) {
  const original = normalizeUrl(url);
  const direct = original ? thumbUrl(original) : "";
  const [src, setSrc] = useState(direct || PLACEHOLDER);
  const [stage, setStage] = useState(0);
  useEffect(() => {
    setSrc(direct || PLACEHOLDER);
    setStage(0);
  }, [direct]);
  return (
    <Image
      src={src}
      width={48}
      height={48}
      style={{ objectFit: "cover" }}
      referrerPolicy="no-referrer"
      fallback={PLACEHOLDER}
      preview={original ? { src: original } : false}
      onError={() => {
        if (stage === 0 && direct) {
          setStage(1);
          setSrc(`${api.API_BASE}/api/media/proxy?url=${encodeURIComponent(direct)}`);
        } else {
          setStage(2);
          setSrc(PLACEHOLDER);
        }
      }}
    />
  );
}

