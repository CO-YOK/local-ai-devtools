# -*- coding: utf-8 -*-
"""联网增强模块回归：本地 mock API、密钥加密、HTTPS 限制、错误信息。"""
import json
import os
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import online_enhance as oe

nfail = 0


def ck(name, cond, detail=""):
    global nfail
    if not cond:
        nfail += 1
    print(("PASS " if cond else "FAIL ") + name + ((" | " + str(detail)[:180]) if detail and not cond else ""))


seen = []


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n).decode("utf-8"))
        seen.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
        auth = self.headers.get("Authorization", "")
        if auth == "Bearer bad" or body.get("model") == "bad":
            raw = json.dumps({"error": {"message": "Authentication Fails"}}).encode("utf-8")
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        content = body["messages"][-1]["content"]
        if isinstance(content, list) and body.get("model") == "text-only":
            raw = json.dumps({"error": {"message": "image input not supported"}}).encode("utf-8")
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if isinstance(content, list):
            answer = "VISION_ANSWER: 已看到图片和文字"
        else:
            answer = "TEXT_OK: " + content
        if body.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            if "取消" in str(content):
                pieces = ["已经生成的部分", "后面不应显示"]
            else:
                pieces = ["流式", "答案:", "成功"]
            for piece in pieces:
                chunk = {"model": "mock-" + body.get("model", ""),
                         "choices": [{"delta": {"content": piece}}]}
                self.wfile.write(("data: " + json.dumps(chunk, ensure_ascii=False) + "\n\n").encode("utf-8"))
                self.wfile.flush()
            final = {"model": "mock-" + body.get("model", ""), "choices": [],
                     "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18,
                               "prompt_cache_hit_tokens": 3, "prompt_cache_miss_tokens": 8}}
            self.wfile.write(("data: " + json.dumps(final, ensure_ascii=False) + "\n\n").encode("utf-8"))
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
            return
        raw = json.dumps({
            "model": "mock-" + body.get("model", ""),
            "choices": [{"message": {"content": answer}}],
            "usage": {"total_tokens": 12},
        }, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
port = server.server_address[1]
td = tempfile.mkdtemp(prefix="online_enhance_test_")
old_env = os.environ.pop(oe.KEY_ENV, None)
try:
    ck("DeepSeek 默认地址是 HTTPS 官方接口",
       oe.normalize_base_url("") == "https://api.deepseek.com"
       and oe.endpoint_for("https://api.deepseek.com/") == "https://api.deepseek.com/chat/completions")
    ck("只允许 HTTPS（本机测试环回除外）",
       oe.is_allowed_base_url("https://api.deepseek.com")
       and not oe.is_allowed_base_url("http://api.deepseek.com")
       and oe.is_allowed_base_url("http://127.0.0.1:%d" % port))

    oe.save_api_key(td, "sk-secret-1234")
    raw_secret = open(os.path.join(td, oe.KEY_FILENAME), "rb").read()
    ck("API Key 用 Windows 加密保存，不落明文", b"sk-secret-1234" not in raw_secret and len(raw_secret) > 30)
    ck("加密 API Key 能读回", oe.load_api_key(td) == "sk-secret-1234")
    oe.clear_api_key(td)
    ck("清除后没有残留密钥", oe.load_api_key(td) == "" and not os.path.exists(os.path.join(td, oe.KEY_FILENAME)))

    try:
        oe.ask_online("测试问题", {"online_base_url": "http://127.0.0.1:%d/v1" % port}, td)
        ck("没有 API Key 时明确报错", False)
    except oe.OnlineError as exc:
        ck("没有 API Key 时明确报错", "API Key" in str(exc), str(exc))

    cfg = {"online_base_url": "http://127.0.0.1:%d/v1" % port,
           "online_model": "mock-chat", "online_timeout": 10}
    ans, meta = oe.ask_online("什么是离线优先？", cfg, td, api_key_override="sk-test-ok")
    ck("能调用 OpenAI 兼容 /chat/completions 并返回答案",
       "TEXT_OK" in ans and meta["model"] == "mock-mock-chat", (ans, meta))
    ck("请求路径/鉴权/模型/文字正确",
       seen and seen[-1]["path"] == "/v1/chat/completions"
       and seen[-1]["auth"] == "Bearer sk-test-ok"
       and seen[-1]["body"]["model"] == "mock-chat"
       and seen[-1]["body"]["messages"][-1]["content"] == "什么是离线优先？"
       and seen[-1]["body"]["stream"] is False, seen[-1] if seen else "")

    chunks = []
    sans, smeta = oe.ask_online("请用流式回答", cfg, td, api_key_override="sk-test-ok",
                               stream=True, on_delta=chunks.append)
    ck("SSE 流式输出逐块回调并汇总全文",
       chunks == ["流式", "答案:", "成功"] and sans == "流式答案:成功"
       and smeta["usage"].get("total_tokens") == 18 and seen[-1]["body"].get("stream") is True
       and seen[-1]["body"].get("stream_options", {}).get("include_usage") is True,
       (chunks, sans, smeta, seen[-1]["body"] if seen else ""))

    parts = []
    cancelled = None
    try:
        oe.ask_online("取消测试", cfg, td, api_key_override="sk-test-ok", stream=True,
                      on_delta=parts.append, should_cancel=lambda: bool(parts))
        ck("流式请求可取消并保留已生成部分", False)
    except oe.OnlineCancelled as exc:
        cancelled = exc
    ck("流式请求可取消并保留已生成部分",
       cancelled is not None and cancelled.partial == "已经生成的部分" and parts == ["已经生成的部分"],
       (parts, getattr(cancelled, "partial", "")))

    png = os.path.join(td, "shot.png")
    with open(png, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + b"fake-image-body")
    vans, vmeta = oe.ask_online("请看图回答", cfg, td, api_key_override="sk-test-ok",
                                image_path=png)
    last = seen[-1]["body"]["messages"][-1]["content"]
    ck("支持把截图作为 image_url data URL 发给视觉模型",
       "VISION_ANSWER" in vans and vmeta.get("vision") is True
       and isinstance(last, list) and last[0].get("type") == "text"
       and last[1].get("type") == "image_url"
       and last[1]["image_url"]["url"].startswith("data:image/png;base64,"),
       (vans, vmeta, last if isinstance(last, list) else ""))
    before = len(seen)
    tans, tmeta = oe.ask_online("看文字回答", dict(cfg, online_model="text-only"), td,
                                api_key_override="sk-test-ok", image_path=png)
    ck("不支持图片的模型自动退回纯文字重试",
       "TEXT_OK" in tans and tmeta.get("vision") is False and len(seen) == before + 2,
       (tans, tmeta, len(seen) - before))

    try:
        oe.ask_online("测试", dict(cfg, online_model="bad"), td, api_key_override="sk-test-ok")
        ck("401 显示易懂错误", False)
    except oe.OnlineError as exc:
        ck("401 显示易懂错误", "API Key 无效或没有权限" in str(exc), str(exc))

    try:
        oe.ask_online("测试", dict(cfg, online_base_url="http://api.deepseek.com"), td,
                      api_key_override="sk-test-ok")
        ck("公网明文 HTTP 被拒绝", False)
    except oe.OnlineError as exc:
        ck("公网明文 HTTP 被拒绝", "HTTPS" in str(exc), str(exc))

    # 环境变量也能提供 Key，且不应把 Key 写进返回的错误/元数据
    os.environ[oe.KEY_ENV] = "env-key"
    k, src = oe.resolve_api_key({}, td)
    ck("支持 DEEPSEEK_API_KEY 环境变量", k == "env-key" and "环境变量" in src, (k, src))
    os.environ.pop(oe.KEY_ENV, None)
finally:
    if old_env is not None:
        os.environ[oe.KEY_ENV] = old_env
    server.shutdown()
    server.server_close()
    shutil.rmtree(td, ignore_errors=True)

print("=== %s ===" % ("全部通过" if not nfail else "%d 条失败" % nfail))
sys.exit(1 if nfail else 0)
