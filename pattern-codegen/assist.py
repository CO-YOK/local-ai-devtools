"""浮窗的离线辅助逻辑。静态线索只供复核，不代表功能已通过测试。"""
import difflib
import json
from pathlib import Path
import re

def read_boxes(folder):
    path = Path(folder) / 'boxes.json'
    if not path.is_file():
        raise ValueError('先在盒模型编辑器中保存 boxes.json 到当前 HTML 所在目录')
    if path.stat().st_size > 800000:
        raise ValueError('boxes.json 太大，请在插件里精简布局')
    raw = path.read_text('utf-8-sig')
    if len(raw) > 200000:
        raise ValueError('盒模型超过插件大小限制')
    spec = json.loads(raw)
    if not isinstance(spec, dict) or not spec.get('boxes'):
        raise ValueError('盒模型为空')
    def count(items, depth):
        if not isinstance(items, list) or (depth > 2 and items):
            raise ValueError('盒模型仅支持两层数组')
        total = 0
        for b in items:
            if not isinstance(b, dict):
                raise ValueError('无效的盒模型节点')
            total += 1 + count(b.get('children') if b.get('children') is not None else [], depth+1)
        return total
    if count(spec['boxes'], 1)>300:
        raise ValueError('盒模型超过 300 个节点')
    return spec

def clean_ocr(text):
    lines = []
    for line in text.splitlines():
        # 保留源码缩进、字符串和运算符，避免自动猜测 = 与 ==。
        if not re.search(r'[{};#="<>]|//|/\*', line):
            line = re.sub(r'(?<=[一-龥])[ \t　]+(?=[一-龥])', '', line)
            line = re.sub(r'^\s*(\d{1,2})\s*[·．]\s*(?=[一-龥])', r'\1. ', line)
            line = re.sub(r'^\s*(\d{1,2})\s*([、.）)])\s*(?!\d)', r'\1\2 ', line)
        lines.append(line.rstrip())
    return '\n'.join(lines).strip('\n')

# 只标注能从源码定位的结构，文字、边界与结果仍由使用者确认。
RULES = (
    ('导航', '导航', r'<nav\b|class=["\x27][^"\x27]*nav'),
    ('轮播', '轮播|幻灯', r'carousel|slider|swiper|nextSlide|setInterval'),
    ('表格', '表格', r'<table\b'), ('表单', '表单', r'<form\b'),
    ('外链样式', r'(?:外部|外链|独立)\s*(?:CSS|样式)', r'<link\b[^>]*\.css'),
    ('外链脚本', r'(?:外部|外链|独立)(?:CSS和|样式和)?\s*(?:JS|JavaScript|脚本)', r'<script\b[^>]*\bsrc='),
    ('双向绑定', '双向绑定|v-model', 'v-model'),
    ('列表渲染', '列表渲染|v-for', 'v-for'),
    ('计算属性', '计算属性|computed', r'\bcomputed\b'),
    ('循环', '循环|遍历', r'\b(?:for|while)\s*\('),
    ('数组', '数组', r'\w+\s*\['), ('键盘输入', '键盘输入|读入|输入整数', r'\b(?:scanf_s?|getchar|fgets|cin)\b'),
    ('标准输出', '输出', r'\b(?:printf|puts|putchar|cout)\b'),
)
def carousel_evidence(code):
    """返回轮播实现方式与所在行。只认匹配的动画定义或切图脚本。"""
    code = re.sub(r"<!--.*?-->|/\*.*?\*/",lambda m:"\n"*m[0].count("\n"),code,flags=re.S)
    names = set(re.findall(r"@(?:-webkit-)?keyframes\s+([\w-]+)",code,re.I))
    slider = r"banner|carousel|swiper|slider?|幻灯|轮播|hero|cycle|gallery"
    for m in re.finditer(r"([^{};]+)\{([^{}]*?)\}",code):
        for prop in re.findall(r"animation(?:-name)?\s*:\s*([^;}]+)",m[2],re.I):
            if names.intersection(re.findall(r"[\w-]+",prop)) and re.search(slider,m[1]+prop,re.I):
                return "CSS",code.count("\n",0,m.start(2))+1
    for m in re.finditer(r"\b(?:setInterval|setTimeout|requestAnimationFrame|new\s+Swiper)\s*\(",code):
        if re.search(slider+r"|show\w*\s*\(|\.src\s*=|\.classList|translateX|next\w*\s*\(",code[m.start():m.start()+500],re.I):
            return "JS",code.count("\n",0,m.start())+1
    return "",None


def diagnostic_groups(items):
    groups = {"代码错误":[], "功能缺失或待核对":[], "优化建议":[]}
    for item in dict.fromkeys(items):
        if re.search("语法错误|编译错误|未声明|未定义|标签未闭合|脚本错误|SyntaxError|ReferenceError",item,re.I):
            key = "代码错误"
        elif item.startswith(("样式 ","建议","生成警告","提示","可优化")):
            key = "优化建议"
        else:
            key = "功能缺失或待核对"
        groups[key].append(item)
    return {key:values for key,values in groups.items() if values}


def checklist(topic, code):
    found = []
    for label, need, pattern in RULES:
        if re.search(need,topic,re.I):
            if label == "轮播":
                found.append((label,carousel_evidence(code)[1]))
                continue
            m = re.search(pattern,code,re.I)
            found.append((label,code.count('\n',0,m.start())+1 if m else None))
    return found

def split_tasks(topic):
    parts = re.split(r'\n+|[；;。]|(?<!\d)(?=\d{1,2}[、）)])',topic)
    return list(dict.fromkeys(x.strip() for x in parts if x.strip()))

def diff_text(before, after):
    return '\n'.join(difflib.unified_diff(before.splitlines(),after.splitlines(),
                                         fromfile='修改前',tofile='修改后',lineterm=''))

def repair_c(source, compile_fn):
    """针对 MSVC 给出的诊断尝试单处修复，只返回重新编译成功的结果。"""
    state, errors, warnings = compile_fn(source)
    if state in ('off','timeout'):
        return source, '编译器不可用或超时，保留原文', errors
    if state != 'error':
        return source, '未发现阻止编译的错误，逻辑仍需核对', warnings
    lines = source.splitlines(keepends=True)
    candidates = []
    for error in errors:
        m = re.search(r'\((\d+)(?:,\d+)?\).*?error C(2143|2146|2059|3861|2065)\b',error)
        if not m:
            continue
        at = int(m[1])-1
        for idx in (at-1,at):
            if not 0 <= idx < len(lines):
                continue
            line = lines[idx].rstrip()
            if not re.match(r'^\s*(?:return\b|(?:int|float|double|char)\s+\w+|\w+\s*(?:\(|=))',line):
                continue
            if line.endswith((';','{','}',',')) or '//' in line or '/*' in line:
                continue
            rows = lines.copy()
            rows[idx] = line + ';' + lines[idx][len(line):]
            candidates.append(''.join(rows))
    for result in list(dict.fromkeys(candidates))[:5]:
        st, err, warn = compile_fn(result)
        if st in ('ok','warning') and not err:
            return result,'已补分号并重新编译，仅预览，请核对逻辑',warn
    return source, '未找到可通过编译的局部修复，保留原文', errors

def rewrite_risk(mode, old, new, target, replacement):
    if len(replacement) > max(300, len(target)*5) and len(target)<len(old):
        return '改写范围异常，请缩小任务或增加上下文'
    if mode in ('c','js','css'):
        def strip(s):
            return re.sub(r"""(?s)/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'""", '', s)
        a,b = strip(old),strip(new)
        for l,r in ('{}','()','[]'):
            if abs(b.count(l)-b.count(r)) > abs(a.count(l)-a.count(r)):
                return '修改后括号不匹配，已保留原文'
        if mode=='c':
            signature = r'(?m)^\s*(?:(?:static|inline|const|unsigned|signed|long|short)\s+)*(?:void|int|char|long|float|double)\s*\**\s*\w+\s*\([^;{}]*\)\s*\{'
            def signatures(src):
                return [re.sub(r'\s+','',x) for x in re.findall(signature,src)]
            if signatures(a)!=signatures(b):
                return '修改会改变函数签名，已保留原文'
    return ''
