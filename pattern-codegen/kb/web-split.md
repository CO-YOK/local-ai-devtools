# 外链分文件时类名要两边一致
标签: web, css, js, 分文件
HTML 里只放结构和 class/id 名字，样式进 style.css、交互进 app.js。
JS 里 getElementById('x') 取的 id 必须真在 HTML 上；JS 里 toggle 的类名必须真在 CSS 里有对应规则，否则点了没反应。
