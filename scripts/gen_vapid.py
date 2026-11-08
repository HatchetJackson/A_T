"""產生推播用的 VAPID 金鑰（只需要做一次）。

在自己的電腦執行：
    python scripts/gen_vapid.py

把印出來的三行貼到 .env，以及 Render 的 Environment（環境變數）。
私鑰（VAPID_PRIVATE_KEY）等同密碼：不要傳到聊天室、不要放進 GitHub、不要寫在前端。
如果私鑰外洩，重新執行一次產生新金鑰並更新；所有人需要在通知頁重新開啟推播。
"""
import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


key = ec.generate_private_key(ec.SECP256R1())
private_raw = key.private_numbers().private_value.to_bytes(32, "big")
public_raw = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)

print("VAPID_PUBLIC_KEY=" + b64url(public_raw))
print("VAPID_PRIVATE_KEY=" + b64url(private_raw))
print("VAPID_SUBJECT=mailto:請改成你的信箱")
