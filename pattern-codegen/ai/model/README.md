# ai/model/ — 模型权重目录（内容不入库）

按 `ai/runtime_config.json` 的 `name` 字段放置模型权重（HuggingFace 格式：
config.json + *.safetensors + tokenizer 文件），默认 Qwen2.5-Coder-0.5B-Instruct。

后端启动时从这里加载；权重文件体积大且不可再分，一律不进 git（见仓库 .gitignore），
克隆后需自行下载放入本目录。
