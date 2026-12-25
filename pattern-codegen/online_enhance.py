# -*- coding: utf-8 -*-
"""可选的联网增强问答：直接把文字发送到用户配置的 OpenAI 兼容接口（默认 DeepSeek）。

设计约束：
- 默认关闭；只有浮窗里的「联网增强」打开后，问答 / 截屏 OCR 问答才会调用这里；
- 只发送问题文字（截屏时是 OCR 出来的文字），不上传网站文件或原始截图；
- 只能是 HTTPS 接口（本机 127.0.0.1 测试除外）；API Key 用 Windows DPAPI 加密保存；
- 失败由浮窗回退到本地离线问答，不把错误密钥写进日志。
"""
import base64
import ctypes
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from ctypes import wintypes


DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-chat"
KEY_FILENAME = "ai浮窗_online_key.dat"
KEY_ENV = "DEEPSEEK_API_KEY"
DEFAULT_TIMEOUT = 45

DEFAULT_SYSTEM_PROMPT = (
    "你是一个严谨的中文学习辅导助手。请先理解题目，再给出清晰、准确、可执行的回答；"
    "编程题给出关键思路和必要代码；不确定的地方要明确说明，不要编造。"
    "只用于正常学习与查资料，不协助规避考试或监考规则。"
)

VISION_SYSTEM_PROMPT = (
    "你是一个严谨的多模态学习辅导助手。用户发来的是屏幕截图，可能包含题目、代码、表格、图表、公式或界面。"
    "请优先依据原始截图理解完整题意与上下文；OCR 文字只作辅助，可能有错别字、乱码、漏字或格式错误，不能替代图片。"
    "先判断用户真正要解决的问题，再直接给出准确答案或可执行步骤。选择题请说明选项；编程题请保留代码和符号的正确性；"
    "看不清、被截断或缺少关键条件时，请明确说明缺什么，不要编造。用中文回答。"
    "只用于正常学习与查资料，不协助规避考试或监考规则。"
)


class OnlineError(Exception):
    """可以直接展示给用户的中文联网错误。"""


def normalize_base_url(value):
    u = str(value or DEFAULT_BASE_URL).strip().rstrip("/")
    if not u:
        u = DEFAULT_BASE_URL
    if u.lower().endswith("/chat/completions"):
        u = u[:-len("/chat/completions")].rstrip("/")
    return u


def endpoint_for(base_url):
    return normalize_base_url(base_url) + "/chat/completions"


def is_allowed_base_url(base_url):
    u = normalize_base_url(base_url)
    p = urllib.parse.urlsplit(u)
    if p.scheme == "https" and p.hostname:
        return True
    # 只允许本机环回测试地址走 HTTP
    return p.scheme == "http" and p.hostname in ("127.0.0.1", "localhost", "::1")


# Windows DPAPI：密文只有当前 Windows 用户能解密，不把 Key 明文写进 config/日志。
class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi_call(data, protect):
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(data, len(data))
    label = "AI浮窗联网增强APIKey" if protect else None
    in_blob = _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out_blob = _DATA_BLOB()
    if protect:
        crypt32.CryptProtectData.argtypes = [
            ctypes.POINTER(_DATA_BLOB), wintypes.LPCWSTR, ctypes.c_void_p,
            ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DATA_BLOB)]
        crypt32.CryptProtectData.restype = wintypes.BOOL
        ok = crypt32.CryptProtectData(ctypes.byref(in_blob), label, None, None, None, 0,
                                      ctypes.byref(out_blob))
    else:
        crypt32.CryptUnprotectData.argtypes = [
            ctypes.POINTER(_DATA_BLOB), ctypes.c_void_p, ctypes.c_void_p,
            ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DATA_BLOB)]
        crypt32.CryptUnprotectData.restype = wintypes.BOOL
        ok = crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0,
                                        ctypes.byref(out_blob))
    if not ok:
        raise OSError("Windows 凭据加密接口调用失败")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p
        kernel32.LocalFree(out_blob.pbData)


def protect_secret(text):
    return _dpapi_call(("ai-floater:" + str(text)).encode("utf-8"), True)


def unprotect_secret(blob):
    raw = _dpapi_call(blob, False).decode("utf-8")
    prefix = "ai-floater:"
    if not raw.startswith(prefix):
        raise ValueError("密钥文件格式不正确")
    return raw[len(prefix):]


def key_file(tool_dir):
    return os.path.join(tool_dir, KEY_FILENAME)


def save_api_key(tool_dir, key):
    key = str(key or "").strip()
    if not key:
        raise ValueError("API Key 不能为空")
    if any(ch in key for ch in "\r\n"):
        raise ValueError("API Key 不能包含换行")
    blob = protect_secret(key)
    tmp = key_file(tool_dir) + ".tmp"
    with open(tmp, "wb") as f:
        f.write(blob)
    os.replace(tmp, key_file(tool_dir))
    try:
        os.chmod(key_file(tool_dir), 0o600)
    except OSError:
        pass


def load_api_key(tool_dir):
    fp = key_file(tool_dir)
    if not os.path.isfile(fp):
        return ""
    try:
        with open(fp, "rb") as f:
            return unprotect_secret(f.read()).strip()
    except Exception:
        return ""


def clear_api_key(tool_dir):
    fp = key_file(tool_dir)
    if os.path.isfile(fp):
        os.remove(fp)


def resolve_api_key(cfg, tool_dir, override=None):
    override = str(override or "").strip()
    if override:
        return override, "本次运行"
    saved = load_api_key(tool_dir)
    if saved:
        return saved, "Windows 加密保存"
    env_key = str(os.environ.get(KEY_ENV, "") or "").strip()
    if env_key:
        return env_key, "环境变量 DEEPSEEK_API_KEY"
    return "", ""


def is_configured(cfg, tool_dir, override=None):
    key, _src = resolve_api_key(cfg, tool_dir, override)
    return bool(key) and is_allowed_base_url(cfg.get("online_base_url") or DEFAULT_BASE_URL)


def _timeout(cfg):
    try:
        n = int(float(cfg.get("online_timeout") or DEFAULT_TIMEOUT))
    except Exception:
        n = DEFAULT_TIMEOUT
    return max(5, min(120, n))


def _friendly_http_error(code, detail):
    if code in (401, 403):
        msg = "API Key 无效或没有权限"
    elif code == 402:
        msg = "API 账户余额不足"
    elif code == 429:
        msg = "请求太频繁或额度受限"
    elif code >= 500:
        msg = "在线模型服务暂时不可用"
    else:
        msg = "在线接口返回错误"
    detail = (detail or "").strip().replace("\n", " ")[:160]
    return msg + ("（%s）" % detail if detail else "")


class _HttpFailure(Exception):
    def __init__(self, code, detail):
        self.code = code
        self.detail = detail


class OnlineCancelled(OnlineError):
    """用户点了取消：抛给浮窗显示已生成的部分内容。"""
    def __init__(self, partial="", model="", usage=None):
        super().__init__("已取消联网回答")
        self.partial = partial or ""
        self.model = model or ""
        self.usage = usage or {}


def _image_data_url(image_path):
    """把本地截图编码成 OpenAI 兼容 image_url 所需的 base64 data URL。"""
    ext = os.path.splitext(str(image_path or ""))[1].lower()
    mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".webp": "image/webp", ".gif": "image/gif"}.get(ext, "image/png")
    size = os.path.getsize(image_path)
    if size <= 0:
        raise OnlineError("截图文件是空的，无法看图")
    if size > 25 * 1024 * 1024:
        raise OnlineError("截图太大（超过 25MB），请截小一点")
    with open(image_path, "rb") as f:
        raw = f.read()
    return "data:%s;base64,%s" % (mime, base64.b64encode(raw).decode("ascii"))


def ask_online(question, cfg, tool_dir, api_key_override=None, timeout=None,
               system_prompt=None, opener=urllib.request.urlopen, image_path=None,
               history=None, stream=False, on_delta=None, should_cancel=None):
    """同步请求联网模型，返回 (回答文字, meta)。失败抛 OnlineError。

    给了 image_path 时会把截图作为 OpenAI 兼容的 image_url 内容块随问题发送，
    让支持视觉的模型（如 DeepSeek deepseek-flash）直接看图；若接口拒绝图片，自动退回纯文字再试一次。
    """
    cfg = cfg or {}
    base = normalize_base_url(cfg.get("online_base_url") or DEFAULT_BASE_URL)
    if not is_allowed_base_url(base):
        raise OnlineError("联网接口地址必须是 HTTPS（本机 127.0.0.1 除外）")
    model = str(cfg.get("online_model") or DEFAULT_MODEL).strip() or DEFAULT_MODEL
    key, key_source = resolve_api_key(cfg, tool_dir, api_key_override)
    if not key:
        raise OnlineError("还没有配置 API Key，请点「联网设置」")
    prompt = str(question or "").strip()
    if not prompt:
        raise OnlineError("发送给联网模型的问题为空")
    wait = timeout or _timeout(cfg)
    hist = [h for h in (history or []) if isinstance(h, dict)]
    has_image = bool(image_path and os.path.isfile(image_path))
    has_history_image = any(h.get("role") != "assistant" and h.get("image_path")
                            and os.path.isfile(str(h.get("image_path"))) for h in hist)
    sys_prompt = system_prompt or (
        VISION_SYSTEM_PROMPT if (has_image or has_history_image) else DEFAULT_SYSTEM_PROMPT)
    image_cache = {}

    def image_url(path):
        path = str(path)
        if path not in image_cache:
            image_cache[path] = _image_data_url(path)
        return image_cache[path]

    def build_messages(include_images):
        messages = [{"role": "system", "content": sys_prompt}]
        seen_images = set()
        for turn in hist[-8:]:
            role = "assistant" if turn.get("role") == "assistant" else "user"
            text = str(turn.get("content") or "").strip()
            if not text:
                continue
            img = str(turn.get("image_path") or "")
            if include_images and role == "user" and img and os.path.isfile(img) \
                    and img not in seen_images:
                seen_images.add(img)
                messages.append({"role": "user", "content": [
                    {"type": "text", "text": text},
                    {"type": "image_url", "image_url": {"url": image_url(img), "detail": "high"}},
                ]})
            else:
                messages.append({"role": role, "content": text})
        if include_images and has_image and str(image_path) not in seen_images:
            user_content = [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": image_url(image_path), "detail": "high"}},
            ]
        else:
            user_content = prompt
        messages.append({"role": "user", "content": user_content})
        return messages

    def send(messages):
        payload = {"model": model, "messages": messages, "stream": bool(stream), "temperature": 0.2}
        if stream:
            # OpenAI 兼容流式尾部会附带 usage；若服务商不支持该字段会忽略
            payload["stream_options"] = {"include_usage": True}
        req = urllib.request.Request(
            endpoint_for(base),
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json",
                     "Authorization": "Bearer " + key},
            method="POST")
        try:
            with opener(req, timeout=wait) as resp:
                if should_cancel and should_cancel():
                    raise OnlineCancelled("", model, {})
                ctype = ""
                try:
                    ctype = (resp.headers.get("Content-Type") or "").lower()
                except Exception:
                    pass
                if not stream or "json" in ctype:
                    raw = resp.read()
                    try:
                        data = json.loads(raw.decode("utf-8"))
                    except Exception:
                        raise OnlineError("在线接口返回格式不对（不是有效 JSON）")
                    choices = data.get("choices") if isinstance(data, dict) else None
                    answer = ""
                    if choices:
                        msg = (choices[0] or {}).get("message") or {}
                        answer = str(msg.get("content") or "").strip()
                    if not answer:
                        raise OnlineError("在线模型返回了空答案")
                    if on_delta:
                        try:
                            on_delta(answer)
                        except Exception:
                            pass
                    return answer, data.get("model") or model, data.get("usage") or {}
                # text/event-stream：逐行读 data: {...}
                parts = []
                usage = {}
                resp_model = model
                for raw_line in resp:
                    if should_cancel and should_cancel():
                        raise OnlineCancelled("".join(parts), resp_model, usage)
                    line = raw_line.decode("utf-8", "replace").strip()
                    if not line:
                        continue
                    if line.startswith("data:"):
                        line = line[5:].strip()
                    if line == "[DONE]":
                        break
                    try:
                        chunk = json.loads(line)
                    except Exception:
                        continue
                    if chunk.get("model"):
                        resp_model = str(chunk.get("model"))
                    if chunk.get("usage"):
                        usage = chunk.get("usage") or {}
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    c0 = choices[0] or {}
                    delta = c0.get("delta") or {}
                    piece = delta.get("content")
                    if piece is None:
                        piece = (c0.get("message") or {}).get("content")
                    if piece:
                        text_piece = str(piece)
                        parts.append(text_piece)
                        if on_delta:
                            try:
                                on_delta(text_piece)
                            except Exception:
                                pass
                answer = "".join(parts).strip()
                if not answer:
                    raise OnlineError("在线模型返回了空答案")
                return answer, resp_model, usage
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read().decode("utf-8", "replace")
                err = json.loads(body).get("error") or {}
                detail = err.get("message") if isinstance(err, dict) else str(err)
            except Exception:
                detail = ""
            raise _HttpFailure(exc.code, detail)
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            raise OnlineError("无法连接在线模型，请检查网络或接口地址：" + str(reason)[:100])
        except (TimeoutError, OSError) as exc:
            raise OnlineError("联网请求超时或网络不可用：" + str(exc)[:100])

    t0 = time.time()
    vision_used = False
    try:
        answer, resp_model, usage = send(build_messages(bool(has_image or has_history_image)))
        vision_used = bool(has_image or has_history_image)
    except _HttpFailure as fail:
        if (has_image or has_history_image) and fail.code in (400, 404, 413, 415, 422):
            try:
                # 某些文本/旧模型不支持图片内容块：退回纯文字再试一次，不影响离线降级
                answer, resp_model, usage = send(build_messages(False))
                vision_used = False
            except _HttpFailure as fail2:
                raise OnlineError(_friendly_http_error(fail2.code, fail2.detail))
        else:
            raise OnlineError(_friendly_http_error(fail.code, fail.detail))
    return answer, {
        "model": resp_model or model,
        "usage": usage or {},
        "endpoint": endpoint_for(base),
        "latency": round(time.time() - t0, 2),
        "key_source": key_source,
        "vision": vision_used,
    }
