import re
import shutil
import subprocess
from html.parser import HTMLParser


def _run_tool(mode, source):
    if mode == "c":
        exe = shutil.which("gcc")
        if not exe:
            import glob
            import os
            pats = [os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet",
                                 "Packages", "BrechtSanders.WinLibs.POSIX.UCRT_*",
                                 "mingw64", "bin", "gcc.exe"),
                    r"C:\msys64\ucrt64\bin\gcc.exe",
                    r"C:\msys64\mingw64\bin\gcc.exe", r"C:\mingw64\bin\gcc.exe",
                    r"C:\Program Files\CodeBlocks\MinGW\bin\gcc.exe"]
            exe = next((p for pat in pats for p in glob.glob(pat)), None)
        args = ["-std=c11", "-Wall", "-Wextra", "-fsyntax-only",
                "-fmax-errors=5", "-x", "c", "-"]
        name = "GCC"
    else:
        exe = shutil.which("node")
        if not exe:
            import os
            exe = shutil.which("node", path=os.path.join(
                os.path.expanduser("~"), ".cache", "codex-runtimes",
                "codex-primary-runtime", "dependencies", "node"))
        args = ["--check", "-"]
        name = "Node.js"
    if not exe:
        return f"未找到本机 {name}，无法进行语法检查。"
    try:
        proc = subprocess.run([exe] + args, input=source.encode("utf-8"),
                              capture_output=True, timeout=10,
                              creationflags=0x08000000)
    except subprocess.TimeoutExpired:
        return f"{name} 检查超时（10 秒）。"
    except Exception as exc:
        return f"{name} 检查启动失败：{exc}"
    raw = proc.stderr.decode("utf-8", "replace").replace("\r", "").strip()
    if proc.returncode == 0 and not raw:
        return ""
    lines = source.splitlines()
    if mode == "js":
        match = re.search(r"\[stdin\]:(\d+)", raw)
        if not match:
            return raw[:1000]
        number = int(match.group(1))
        detail = next((line.split(":", 1)[1].strip()
                       for line in raw.splitlines() if "SyntaxError:" in line),
                      "JavaScript 语法错误")
        result = [f"错误 · 第 {number} 行 · {detail}"]
        if 1 <= number <= len(lines):
            result.append(f"  {number} | {lines[number - 1][:180]}")
            caret = next((line.strip() for line in raw.splitlines()
                          if "^" in line), "")
            if caret:
                result.append("      " + caret)
        return "\n".join(result)
    found = []
    for line in raw.splitlines():
        match = re.search(r"<stdin>:(\d+):(\d+):\s*(warning|error):\s*(.*)", line)
        if match:
            number, column, level, detail = match.groups()
            label = "警告" if level == "warning" else "错误"
            found.append(f"{label} · 第 {number} 行第 {column} 列 · {detail}")
            number = int(number)
            if 1 <= number <= len(lines):
                found.append(f"  {number} | {lines[number - 1][:180]}")
    if not found:
        found = [line.strip() for line in raw.splitlines()
                 if line.strip() and not line.lstrip().startswith(("|", "^"))][:8]
    msg = "\n".join(found) or f"GCC 返回错误码 {proc.returncode}"
    if "expected ';'" in raw:
        msg = "可能缺少分号，请查看编译器指出的位置。\n" + msg
    if "undeclared" in raw:
        msg = "变量可能未声明或拼写有误。\n" + msg
    return msg[:2000]


def check(mode, source):
    if mode == "c":
        return _run_tool("c", source)
    if mode == "js":
        return _run_tool("js", source)
    issues = []
    if mode == "css":
        stack = []
        quote = None
        comment = False
        escaped = False
        line = 1
        i = 0
        while i < len(source):
            ch = source[i]
            nxt = source[i + 1] if i + 1 < len(source) else ""
            if ch == "\n":
                line += 1
            if comment:
                if ch == "*" and nxt == "/":
                    comment = False
                    i += 2
                    continue
            elif quote:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == quote:
                    quote = None
            elif ch == "/" and nxt == "*":
                comment = True
                i += 2
                continue
            elif ch in ("'", '"'):
                quote = ch
            elif ch == "{":
                stack.append(line)
            elif ch == "}":
                if stack:
                    stack.pop()
                else:
                    issues.append(f"第 {line} 行多出右花括号")
            i += 1
        issues.extend(f"第 {number} 行缺少对应的右花括号" for number in stack)
        if quote:
            issues.append("字符串引号未闭合")
        return "\n".join(issues[:10])

    stack = []
    void = set("area base br col embed hr img input link meta param source track wbr".split())

    class Parser(HTMLParser):
        def handle_starttag(self, tag, attrs):
            if tag not in void:
                stack.append((tag, self.getpos()[0]))

        def handle_startendtag(self, tag, attrs):
            pass

        def handle_endtag(self, tag):
            if tag in void:
                return
            if stack and stack[-1][0] == tag:
                stack.pop()
            else:
                issues.append(f"第 {self.getpos()[0]} 行 </{tag}> 没有匹配的开始标签")

        def handle_data(self, data):
            if stack and stack[-1][0] in ("script", "style") and data.strip():
                tag, start_line = stack[-1]
                result = check("js" if tag == "script" else "css", data)
                if result:
                    shifted = result
                    issues.append(f"第 {start_line} 行起的 {tag} 内容有问题\n{shifted}")

    try:
        Parser().feed(source)
    except Exception as exc:
        issues.append(f"HTML 解析失败：{exc}")
    issues.extend(f"第 {number} 行 <{tag}> 未闭合" for tag, number in stack)
    return "\n".join(issues[:10])
