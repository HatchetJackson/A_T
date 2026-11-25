"""版本 18.3.2：示範環境的 App 名稱加上「示範」，和正式站一起安裝到主畫面時分得出來。"""
import json
import os
import subprocess
import sys

from tests.test_flow import client  # noqa: F401

DEMO_CHECK = r"""
import json
from fastapi.testclient import TestClient
from app.main import app
from app import config
c = TestClient(app)  # 不進入 lifespan：只測靜態回應，不需要示範資料庫
m = c.get("/manifest.webmanifest")
home = c.get("/")
tactics = c.get("/tactics.html")
print(json.dumps({
    "ctype": m.headers["content-type"], "name": m.json()["name"], "short": m.json()["short_name"],
    "icons": len(m.json()["icons"]), "start": m.json()["start_url"],
    "home_meta": '<meta name="apple-mobile-web-app-title" content="示範・足球系統">' in home.text,
    "page_meta": '<meta name="apple-mobile-web-app-title" content="示範・足球系統">' in tactics.text,
    "csp": "content-security-policy" in home.headers, "push_title": config.APP_TITLE,
}, ensure_ascii=False))
"""


def test_demo_names():
    env = {**os.environ, "APP_ENV": "demo", "SECRET_KEY": "k" * 40, "DEMO_STUDENT_ID": "s1234567",
           "DEMO_DATABASE_URL": "sqlite:///./test_demo_names.db"}
    r = subprocess.run([sys.executable, "-c", DEMO_CHECK], env=env, capture_output=True, text=True, cwd=os.getcwd())
    try:
        assert r.returncode == 0, r.stderr
        out = json.loads(r.stdout.strip().splitlines()[-1])
    finally:
        if os.path.exists("test_demo_names.db"):
            os.remove("test_demo_names.db")
    assert out["name"] == "暨大足球系統（示範）" and out["short"] == "示範・足球系統"
    assert out["ctype"].startswith("application/manifest+json")
    assert out["icons"] == 3 and out["start"] == "./"   # 其他設定沿用原本的 manifest
    assert out["home_meta"] and out["page_meta"]       # iPhone「加入主畫面」的名稱
    assert out["csp"]                                   # 改寫過的頁面仍有安全標頭
    assert out["push_title"] == "暨大足球系統（示範）"   # 推播標題


def test_production_names_unchanged():
    c = client()
    m = c.get("/manifest.webmanifest")
    assert m.status_code == 200 and m.json()["name"] == "暨大足球系統" and m.json()["short_name"] == "暨大足球系統"
    assert '<meta name="apple-mobile-web-app-title" content="暨大足球系統">' in c.get("/").text
