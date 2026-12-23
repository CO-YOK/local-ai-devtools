# 网页·Vue2列表更新 W23
标签: 网页,Vue2列表更新,W23
Vue 2 直接写 this.items[1]=x 没有刷新怎么办？
使用 this.$set(this.items,1,x) 或 this.items.splice(1,1,x)，让 Vue 2 观察到变化。
