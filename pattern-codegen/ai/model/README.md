# ai/model/ — 模型权重目录（内容不入库）

后端启动时从这里加载权重。仓库只保留本说明，权重与 tokenizer 文件一律不进 git
（见仓库 `.gitignore` 的 `ai/model/*` + `!ai/model/README.md`），克隆后需自行下载放入本目录。

## 要放哪个模型

`ai/runtime_config.json` 的 `model_dir` 决定加载目录，`name` 是名称。首次启动后端会从 `ai/runtime_config.example.json` 创建本机配置，默认配置如下：

- HuggingFace repo id：**`Qwen/Qwen2.5-Coder-0.5B-Instruct`**
- 架构 `Qwen2ForCausalLM`，hidden_size 896、24 层，权重约 **0.94 GB**（bf16）
- 本机 CPU 与 CUDA 两条路都用这一份；换更大模型（1.5B/3B）要同时改 `name` 与 `model_dir`，
  并按显存重评输出上限

## 目录里应有的 7 个文件（本机实测大小，用来核对下没下全）

```
config.json                659 B
generation_config.json     243 B
model.safetensors      988,097,824 B
tokenizer.json           7,031,645 B
tokenizer_config.json        7,305 B
vocab.json               2,776,833 B
merges.txt               1,671,839 B
```

## 下载

```
huggingface-cli download Qwen/Qwen2.5-Coder-0.5B-Instruct --local-dir "<TOOL>\ai\model"
```

国内直连不通时改用 `export HF_ENDPOINT=https://hf-mirror.com` 再跑同一条命令。
装完用这条自查（缺文件会直接报出来）：

```
"<TOOL>\ai\py312\python.exe" -c "import os;d=r'<TOOL>\ai\model';print([f for f in os.listdir(d) if not f.endswith('.py')]);print(os.path.getsize(os.path.join(d,'model.safetensors')))"
```
