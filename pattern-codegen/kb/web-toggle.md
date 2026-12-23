# 状态切换用 classList.toggle，样式写在 <style> 里
标签: web, js, 交互
被切换的状态写成独立类规则（.dark-theme { background:#222; }），JS 里用 element.classList.toggle('dark-theme')。
两个坑：① 不要在 JS 里逐条写 document.body.style.xxx（模型会刷个没完）；② 不要用 element.style.backgroundColor == '...' 判断当前状态——初值恒为空串，点了没反应。
「再次点击恢复」这类要求必须两个分支都能走到，toggle 天然满足。
