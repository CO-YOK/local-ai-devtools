# 网页·CSS媒体查询 W13
标签: 网页,CSS媒体查询,W13
视口宽度不超过 600px 时改为单列怎么写？
@media (max-width:600px){.grid{grid-template-columns:1fr;}}，前提是容器已设置 display:grid。
