"""本地推理接口。只在显式加载或推理时导入 PyTorch 和 Transformers。"""
import ctypes
from dataclasses import dataclass
import json
import os
import re
import threading
from typing import Callable, Protocol


@dataclass(frozen=True)
class Completion:
    text: str
    truncated: bool
    reason: str


class ModelProvider(Protocol):
    def load(self) -> dict: ...
    def format_chat(self, system: str, user: str) -> str: ...
    def generate(self, prompt: str, limit: int, *, html: bool = False,
                 emit: Callable[[str], bool | None] | None = None) -> Completion: ...
    def cancel(self) -> None: ...
    def unload(self) -> None: ...


class _Stop:
    """生成期的两个刹车：
    1) 网页出现完整 </html> 就收尾（小模型常在其后刷废话，白花时间还容易撞上限）；
       必须匹配到闭合的 >，且每 4 步查一次——查太稀会正好切在标签中间；
    2) 同一行连续刷 12 次判为死循环，直接停（正常表格行/列表项到不了这个量，
       所以不用 no_repeat_ngram_size——那个会掐断合法的重复行）。"""

    def __init__(self, tok, html=True, step=4, times=12, cancel=None):
        self.cancel = cancel
        self.tok, self.html, self.step, self.times, self.n = tok, html, step, times, 0
        self.reason = ""      # 为什么停: html=写完了 / repeat=在刷重复 / cancel=被取消 / ""=没停

    def __call__(self, input_ids, scores=None, **kw):
        self.n += 1
        if self.cancel and self.cancel["on"]:
            self.reason = "cancel"
            return True
        if self.n % self.step:
            return False
        tail = self.tok.decode(input_ids[0][-400:])
        if self.html and re.search(r"</\s*html\s*>", tail, re.I):
            self.reason = "html"
            return True
        lines = [l.strip() for l in tail.splitlines() if l.strip()]
        if len(lines) >= self.times and len(set(lines[-self.times:])) == 1:
            self.reason = "repeat"
            return True
        return False

    def __len__(self):
        return 1


def free_ram_mb():
    """当前空闲物理内存(MB)，失败日志里用来区分"代码问题"和"内存不够" """
    try:
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        m = MEMORYSTATUSEX()
        m.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return -1
        return m.ullAvailPhys // 1048576
    except Exception:
        return -1


class TransformersProvider:
    def __init__(self, root, runtime, cancel):
        self.root = root
        self.runtime = runtime
        self.cancel_flag = cancel
        self.model = self.tokenizer = None
        self.device = "cpu"

    def load(self):
        cache = os.path.join(self.root, "ai", "hf-cache")
        os.environ.update(HF_HOME=cache, HF_MODULES_CACHE=os.path.join(cache, "modules"),
                          HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", TOKENIZERS_PARALLELISM="false",
                          TQDM_DISABLE="1", HF_HUB_DISABLE_PROGRESS_BARS="1")
        directory = os.path.join(self.root, self.runtime["model_dir"])
        requested = self.runtime["device"]
        info = {"error": ""}
        import torch
        from transformers import AutoTokenizer, AutoModelForCausalLM
        self.tokenizer = AutoTokenizer.from_pretrained(directory)
        self.model = AutoModelForCausalLM.from_pretrained(directory, dtype=torch.bfloat16)
        self.model.eval()
        info["model"] = self.runtime["name"] or os.path.basename(directory)
        if not self.runtime["name"]:
            try:
                with open(os.path.join(directory, "config.json"), encoding="utf-8") as f:
                    info["model"] = json.load(f).get("_name_or_path") or info["model"]
            except Exception:
                pass
        if requested.startswith("cuda") and torch.cuda.is_available():
            try:
                self.model = self.model.to("cuda")
                info["device"] = "cuda"
                print("[ai] model ready on GPU:", torch.cuda.get_device_name(0), "|", info["model"])
            except Exception as e:
                # 显存不够(比如同时在玩游戏)就退回 CPU, 别让整个后端起不来
                torch.cuda.empty_cache()
                self.model = self.model.to("cpu")
                torch.set_num_threads(12)
                info["device"] = "cpu"
                info["error"] = "GPU 加载失败已退回 CPU: " + str(e)[:160]
                print("[ai] GPU 加载失败，退回 CPU:", info["error"])
        else:
            torch.set_num_threads(12)
            info["device"] = "cpu"
            if requested.startswith("cuda"):
                print("[ai] 配置写的是 GPU，但 torch.cuda.is_available()=False，已退回 CPU")
            print("[ai] model ready on CPU (bf16):", info["model"])
        self.device = info["device"]
        return info

    def unload(self):
        self.model = self.tokenizer = None

    def cancel(self):
        self.cancel_flag["on"] = True

    def format_chat(self, system, user):
        return self.tokenizer.apply_chat_template(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            add_generation_prompt=True, tokenize=False)

    def generate(self, prompt, limit, *, html=False, emit=None):
        import torch
        from transformers import StoppingCriteriaList, TextIteratorStreamer

        ids = self.tokenizer(prompt, return_tensors="pt")
        if self.device == "cuda":
            ids = ids.to("cuda")
        stop = _Stop(self.tokenizer, html=html, cancel=self.cancel_flag)
        options = dict(max_new_tokens=limit, do_sample=False,
                       stopping_criteria=StoppingCriteriaList([stop]))
        if emit is None:
            with torch.no_grad():
                out = self.model.generate(**ids, **options)
            text = self.tokenizer.decode(out[0][ids["input_ids"].shape[1]:], skip_special_tokens=True)
        else:
            streamer = TextIteratorStreamer(self.tokenizer, skip_prompt=True, skip_special_tokens=True)
            out, text = self._stream(ids, options, streamer, emit)
        truncated = out.shape[1] - ids["input_ids"].shape[1] >= limit
        return Completion(text, truncated, stop.reason)

    def _stream(self, ids, options, streamer, emit):
        import torch
        box = {}

        def run():
            try:
                with torch.no_grad():
                    box["out"] = self.model.generate(**ids, **options, streamer=streamer)
            except Exception as exc:
                box["error"] = exc
                # 首个 token 前报错时也要唤醒消费线程。
                streamer.on_finalized_text("", stream_end=True)

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        pieces = []
        try:
            for piece in streamer:
                if not piece:
                    continue
                pieces.append(piece)
                if emit(piece) is False:
                    self.cancel()
                    break
        except Exception:
            self.cancel()
            raise
        finally:
            thread.join()
        if "error" in box:
            raise box["error"]
        return box["out"], "".join(pieces)


PROVIDERS = {"transformers": TransformersProvider}


def create_provider(root, runtime, cancel) -> ModelProvider:
    name = runtime.get("provider", "transformers")
    if name not in PROVIDERS:
        raise ValueError("未注册的模型引擎：" + name)
    return PROVIDERS[name](root, runtime, cancel)
