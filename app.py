# -*- coding: utf-8 -*-
"""KARDS 卡组图片生成器 —— 本地网页版。

启动后浏览器打开 http://127.0.0.1:8765 ，粘贴卡组文本即可出图。
"""
import hashlib
import json
import os
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

import kards_lib as K

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "data")
IMAGES_DIR = os.path.join(HERE, "images")
OUTPUT_DIR = os.path.join(HERE, "output")
CARDS_JSON = os.path.join(DATA_DIR, "cards.json")

PORT = 8765
ACCESS_PASSWORD = os.environ.get("ACCESS_PASSWORD", "").strip()
AUTH_TOKEN = hashlib.sha256(ACCESS_PASSWORD.encode("utf-8")).hexdigest() if ACCESS_PASSWORD else ""

# 并发限制：同时最多处理 MAX_CONCURRENT 个渲染/同步请求；排队超过 QUEUE_TIMEOUT 秒就返回 429
MAX_CONCURRENT = max(1, int(os.environ.get("MAX_CONCURRENT", "1")))
QUEUE_TIMEOUT = float(os.environ.get("QUEUE_TIMEOUT", "30"))
RENDER_SEM = threading.BoundedSemaphore(MAX_CONCURRENT)

HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>KARDS 卡组图片生成器</title>
<style>
  :root { color-scheme: dark; }
  body { margin:0; font-family: "Microsoft YaHei","PingFang SC",system-ui,sans-serif;
         background:#16171c; color:#e8e8ea; }
  header { padding:22px 28px; border-bottom:1px solid #2a2c34; }
  header h1 { margin:0; font-size:20px; }
  header p { margin:6px 0 0; color:#9aa0ad; font-size:13px; }
  .wrap { max-width:1180px; margin:0 auto; padding:24px 28px; }
  textarea { width:100%; min-height:240px; box-sizing:border-box; resize:vertical;
             background:#0f1013; color:#e8e8ea; border:1px solid #33363f;
             border-radius:10px; padding:14px; font-family:Consolas,monospace; font-size:14px; }
  .row { display:flex; gap:12px; align-items:center; margin-top:14px; flex-wrap:wrap; }
  button { background:#c2393a; color:#fff; border:0; border-radius:8px;
           padding:11px 22px; font-size:15px; cursor:pointer; }
  button.ghost { background:#2a2c34; color:#c8cbd2; }
  button:disabled { opacity:.55; cursor:not-allowed; }
  #status { margin-top:12px; font-size:13px; color:#9aa0ad; white-space:pre-wrap; }
  #result { margin-top:20px; display:none; }
  #result img { max-width:100%; border-radius:10px; border:1px solid #33363f; }
  .warn { color:#e0b34a; }
  .err { color:#e0605a; }
</style>
</head>
<body>
<header>
  <h1>KARDS 卡组图片生成器</h1>
  <p>把游戏里「复制卡组」得到的整段多行文本，或只贴 %% 开头的那行卡组编码，粘贴进来点生成即可得到卡组网格图。</p>
</header>
<div class="wrap">
  <textarea id="deck" placeholder="粘贴卡组文本，例如：&#10;我的卡组&#10;Major power: soviet&#10;Ally: usa&#10;&#10;soviet:&#10;1x (1K) 步兵第 554 团&#10;2x (3K) T-34&#10;&#10;usa:&#10;1x (4K) M4 SHERMAN"></textarea>
  <div class="row">
    <button id="go">生成图片</button>
    <button id="sync" class="ghost">同步卡牌库</button>
    <button id="download" class="ghost" style="display:none">下载图片</button>
  </div>
  <div id="status"></div>
  <div id="result"><img id="outimg" alt="卡组图"></div>
</div>
<script>
const $ = id => document.getElementById(id);
const statusEl = $('status');
function setStatus(msg, cls) { statusEl.className = cls || ''; statusEl.textContent = msg; }

async function sync() {
  $('sync').disabled = true;
  setStatus('正在同步卡牌库…');
  try {
    const r = await fetch('/sync', {method:'POST'});
    const j = await r.json();
    setStatus(j.ok ? ('同步完成：共 ' + j.count + ' 张卡') : j.error, j.ok ? '' : 'err');
  } catch(e) { setStatus('同步失败：' + e, 'err'); }
  $('sync').disabled = false;
}

$('go').onclick = async () => {
  const deck = $('deck').value;
  if (!deck.trim()) { setStatus('请先粘贴卡组文本', 'err'); return; }
  $('go').disabled = true;
  setStatus('正在解析并生成图片（首次会下载所需卡图，可能稍慢）…');
  try {
    const r = await fetch('/render', {method:'POST', body: deck,
        headers:{'Content-Type':'text/plain;charset=utf-8'}});
    const j = await r.json();
    if (j.ok) {
      $('outimg').src = j.img + '?t=' + Date.now();
      $('result').style.display = 'block';
      $('download').style.display = '';
      $('download').onclick = () => { const a = document.createElement('a');
        a.href = j.img; a.download = 'deck.png'; a.click(); };
      let msg = '生成成功：' + j.cards + ' 种卡';
      if (j.warnings && j.warnings.length) {
        msg += '\\n⚠ ' + j.warnings.length + ' 张卡未匹配：' + j.warnings.join('、');
        setStatus(msg, 'warn');
      } else setStatus(msg);
    } else {
      setStatus(j.error, 'err');
    }
  } catch(e) { setStatus('生成失败：' + e, 'err'); }
  $('go').disabled = false;
};
$('sync').onclick = sync;
</script>
</body>
</html>"""

LOGIN_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>KARDS 卡组图片生成器 · 登录</title>
<style>
  body{margin:0;font-family:"Microsoft YaHei","PingFang SC",system-ui,sans-serif;
       background:#16171c;color:#e8e8ea;display:flex;align-items:center;
       justify-content:center;min-height:100vh}
  .box{background:#1e2026;border:1px solid #33363f;border-radius:12px;
       padding:28px 32px;width:320px;max-width:90vw;box-sizing:border-box}
  h1{font-size:18px;margin:0 0 6px}
  p{color:#9aa0ad;font-size:13px;margin:0 0 18px}
  input{width:100%;box-sizing:border-box;padding:11px 12px;border-radius:8px;
        border:1px solid #33363f;background:#0f1013;color:#e8e8ea;font-size:15px;margin-bottom:14px}
  button{width:100%;background:#c2393a;color:#fff;border:0;border-radius:8px;
         padding:11px;font-size:15px;cursor:pointer}
  .err{color:#e0605a;font-size:13px;margin-bottom:12px}
</style>
</head>
<body>
<form class="box" method="POST" action="/login">
  <h1>KARDS 卡组图片生成器</h1>
  <p>请输入访问口令</p>
  <!--ERR-->
  <input type="password" name="password" placeholder="访问口令" autofocus>
  <button type="submit">进入</button>
</form>
</body>
</html>"""


class Handler(BaseHTTPRequestHandler):
    server_version = "KardsDeckImage/1.0"

    def log_message(self, fmt, *args):  # 静音默认日志
        pass

    def _send(self, code, body, ctype="text/html; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _authed(self) -> bool:
        if not ACCESS_PASSWORD:
            return True
        cookie = self.headers.get("Cookie", "")
        for part in cookie.split(";"):
            part = part.strip()
            if part.startswith("kards_auth=") and part[len("kards_auth="):] == AUTH_TOKEN:
                return True
        return False

    def _set_auth_cookie(self, value: str, max_age: int = 2592000) -> None:
        self.send_header(
            "Set-Cookie",
            f"kards_auth={value}; Path=/; HttpOnly; SameSite=Lax; Max-Age={max_age}",
        )

    def do_GET(self):
        if self.path == "/logout":
            self.send_response(302)
            self.send_header("Location", "/")
            self._set_auth_cookie("", 0)
            self.end_headers()
            return
        if not self._authed():
            if self.path.startswith("/output/"):
                self._send(401, b"unauthorized", "text/plain")
            else:
                self._send(200, LOGIN_HTML.encode("utf-8"))
            return
        if self.path == "/" or self.path == "/index.html":
            self._send(200, HTML.encode("utf-8"))
            return
        if self.path.startswith("/output/"):
            name = os.path.basename(self.path)
            fp = os.path.join(OUTPUT_DIR, name)
            if os.path.exists(fp):
                with open(fp, "rb") as f:
                    self._send(200, f.read(), "image/png")
            else:
                self._send(404, b"not found", "text/plain")
            return
        self._send(404, b"not found", "text/plain")

    def do_POST(self):
        if self.path == "/login":
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length).decode("utf-8")
            pw = (parse_qs(body).get("password", [""]) or [""])[0]
            if ACCESS_PASSWORD and pw == ACCESS_PASSWORD:
                self.send_response(302)
                self.send_header("Location", "/")
                self._set_auth_cookie(AUTH_TOKEN)
                self.end_headers()
                return
            html = LOGIN_HTML.replace("<!--ERR-->", '<div class="err">口令不对，请重试</div>')
            self._send(200, html.encode("utf-8"))
            return
        if not self._authed():
            self._json({"ok": False, "error": "未授权，请先登录"}, 401)
            return
        if self.path == "/sync":
            if not RENDER_SEM.acquire(timeout=QUEUE_TIMEOUT):
                self._json({"ok": False, "error": "当前生成的人较多，请稍等几秒再试"}, 429)
                return
            try:
                n = K.sync_cards(CARDS_JSON)
                self._json({"ok": True, "count": n})
            except Exception as e:  # noqa: BLE001
                self._json({"ok": False, "error": str(e)}, 500)
            finally:
                RENDER_SEM.release()
            return
        if self.path == "/render":
            if not RENDER_SEM.acquire(timeout=QUEUE_TIMEOUT):
                self._json({"ok": False, "error": "当前生成的人较多，请稍等几秒再试"}, 429)
                return
            try:
                length = int(self.headers.get("Content-Length", 0))
                text = self.rfile.read(length).decode("utf-8")
                self._handle_render(text)
            except Exception as e:  # noqa: BLE001
                self._json({"ok": False, "error": str(e)}, 500)
            finally:
                RENDER_SEM.release()
            return
        self._json({"ok": False, "error": "unknown endpoint"}, 404)

    def _handle_render(self, text: str):
        if not text.strip():
            self._json({"ok": False, "error": "卡组文本为空"})
            return
        if not os.path.exists(CARDS_JSON):
            K.sync_cards(CARDS_JSON)
        _, name_index, card_by_id = K.load_cards(CARDS_JSON)
        deck = K.parse_deck(text)
        resolved, missing = K.resolve_deck_cards(deck, name_index, card_by_id)
        if not resolved:
            self._json({"ok": False,
                        "error": "未能解析出任何卡牌，请确认粘贴的是游戏里「复制卡组」的整段文本，或 %% 开头的卡组编码"})
            return
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        out_name = f"deck_{int(time.time() * 1000)}.png"
        out_path = os.path.join(OUTPUT_DIR, out_name)
        K.render_deck_image(deck, resolved, IMAGES_DIR, out_path)
        self._json({
            "ok": True,
            "img": "/output/" + out_name,
            "cards": len(resolved),
            "warnings": [m["name"] for m in missing],
        })


def _port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        try:
            return s.connect_ex(("127.0.0.1", port)) == 0
        except OSError:
            return False


def main() -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(IMAGES_DIR, exist_ok=True)
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    if "PORT" in os.environ:  # 云端平台会自动注入 PORT，需绑定 0.0.0.0
        host, port = "0.0.0.0", int(os.environ["PORT"])
    else:
        host = "127.0.0.1"
        port = int(sys.argv[1]) if len(sys.argv) > 1 else PORT
        if _port_in_use(port):
            print(f"端口 {port} 已被占用（可能已有实例在运行）。")
            print(f"请先关掉旧实例，或换端口启动：python app.py {port + 1}")
            return
    srv = ThreadingHTTPServer((host, port), Handler)
    print(f"KARDS 卡组图片生成器已启动：http://{host}:{port}")
    print("按 Ctrl+C 停止。")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")


if __name__ == "__main__":
    main()
