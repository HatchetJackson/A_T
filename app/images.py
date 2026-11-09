"""球衣圖片的檢查與重新壓縮（17.3）。

安全考量：
- 不相信瀏覽器送來的檔名或 Content-Type，一律由 Pillow 依檔案內容判斷格式，只接受 JPEG、PNG、WebP。
- 限制上傳大小（5 MB）與像素數，避免「解壓縮炸彈」耗盡記憶體。
- 重新繪製後輸出成 WebP：去掉 EXIF（可能含拍照地點）等中繼資料，也讓偽裝成圖片的其他內容失效。
"""
import io
import warnings

from PIL import Image, ImageOps

MAX_UPLOAD = 5 * 1024 * 1024
MAX_PIXELS = 40_000_000
MAX_SIDE = 1200
ALLOWED = {"JPEG", "PNG", "WEBP"}


class BadImage(ValueError):
    pass


def to_webp(raw: bytes) -> bytes:
    if not raw:
        raise BadImage("沒有收到圖片 / No image")
    if len(raw) > MAX_UPLOAD:
        raise BadImage("圖片太大，請小於 5 MB / Image must be under 5 MB")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as img:
                if img.format not in ALLOWED:
                    raise BadImage("只接受 JPG、PNG、WebP 圖片 / JPG, PNG or WebP only")
                if img.width * img.height > MAX_PIXELS:
                    raise BadImage("圖片解析度太高 / Image resolution too large")
                img.load()
                img = ImageOps.exif_transpose(img)
                img = img.convert("RGBA" if "A" in img.getbands() or img.mode == "P" else "RGB")
                img.thumbnail((MAX_SIDE, MAX_SIDE))
                out = io.BytesIO()
                img.save(out, "WEBP", quality=82, method=4)
                return out.getvalue()
    except BadImage:
        raise
    except Exception:  # 壞檔、不是圖片、解壓縮炸彈……一律同一個訊息
        raise BadImage("無法讀取這張圖片，請換一張 JPG 或 PNG / Cannot read this image")
