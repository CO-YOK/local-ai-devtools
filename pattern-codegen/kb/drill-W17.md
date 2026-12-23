# 网页·JS事件绑定 W17
标签: 网页,JS事件绑定,W17
点击时才执行 save，如何改正 addEventListener("click",save())？
将第二个参数改为 save，传入函数本身。写 save() 会立即调用。
