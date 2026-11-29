import base64
import hashlib
import io
import json
from pathlib import Path

from PIL import Image, ImageOps
from PyQt5.QtCore import QBuffer, QByteArray, QIODevice, QUrl


IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}


def dropped_paths(mime):
    urls = mime.urls()
    if not urls:
        for fmt in ("x-special/gnome-icon-list", "x-special/gnome-copied-files"):
            if mime.hasFormat(fmt):
                urls = [QUrl.fromEncoded(line) for line in bytes(mime.data(fmt)).splitlines()
                        if line.startswith(b"file:")]
                break
    return [url.toLocalFile() for url in urls if url.isLocalFile()]


def pasted_image(image, folder):
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise ValueError("截图无法保存。")
    raw = bytes(data)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / ("截图-" + hashlib.sha256(raw).hexdigest()[:20] + ".png")
    if not path.exists():
        path.write_bytes(raw)
    return str(path)


def transcript_text(prompt, files):
    if not files:
        return prompt
    return "\n\n".join(filter(None, (prompt, "\n".join("附件  " + p for p in files))))


def prepare_content(prompt, files):
    if not files:
        return prompt
    blocks = []
    docs = []
    for name in files:
        path = Path(name)
        if path.is_dir():
            docs.append(str(path) + "/")
            continue
        if not path.is_file():
            raise ValueError("找不到附件：" + name)
        if path.suffix.lower() not in IMAGE_TYPES:
            docs.append(name)
            continue
        # Preserve the original on disk. Bound the image sent in this request.
        with Image.open(path) as source:
            image = ImageOps.exif_transpose(source)
            image.thumbnail((2048, 2048))
            buffer = io.BytesIO()
            image.save(buffer, "PNG")
            mime = "image/png"
            if buffer.tell() > 3_500_000:
                buffer = io.BytesIO()
                image.convert("RGB").save(buffer, "JPEG", quality=88)
                mime = "image/jpeg"
        blocks.append({"type": "text", "text": "图片：" + path.name})
        blocks.append({"type": "image", "source": {"type": "base64", "media_type": mime,
                                                    "data": base64.b64encode(buffer.getvalue()).decode("ascii")}})
    if docs:
        blocks.append({"type": "text", "text": "我附上了这些本地路径，请按任务需要使用工具查看：\n" +
                       "\n".join(json.dumps(p, ensure_ascii=False) for p in docs)})
    blocks.append({"type": "text", "text": prompt or "请查看附件。"})
    return blocks
