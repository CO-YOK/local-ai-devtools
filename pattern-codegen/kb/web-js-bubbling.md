# JavaScript事件冒泡
标签: 网页,JavaScript,事件,冒泡
多数 DOM 事件会从目标元素向祖先冒泡。父子元素都绑定处理器时可能先后触发；需要阻止传播可调用 event.stopPropagation，但应先确认题目是否需要。
