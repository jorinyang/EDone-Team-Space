# 离线视频手册发布检查

在发布前用 Python 3.10 及以上版本检查整套手册。检查器只读取文件，不执行页面脚本，也不解压 ZIP。

```bash
python handbook/check_guide.py ./manual --archive ./manual.zip
```

参数 `--archive` 可省略。传入 `--routes ./routes.json` 可将流程图中内嵌的路线与本次发布的路线源文件逐项比较，防止离线包沿用上一次的流程图。

## 适用的手册格式

此工具适用于每个流程节点均配置视频定位的配套手册。单独的流程图或没有视频的演示包不满足这个条件。仓库中的单页流程图可以继续独立使用。发布素材由维护者另行提供，测试只使用临时构造的数据。

- 根目录包含 `index.html`、`guide.css`、`guide.js`、`chapters.js` 和 `flows.html`。每章在 `media/` 下有同一文件名前缀的 MP4、WebP 和 WebVTT 文件。
- `chapters.js` 的 `CHAPTERS` 记录每章编号、名称、关联流程、时间轴与口播稿。`guide.js` 的 `groups`、`labels`、`maps` 分别描述目录、章名和流程关联。
- 离线图的 `ROUTES` 包含形如 `01.2` 的章节步骤引用，`PAIRED` 为真且 `WORKSPACE` 为假。以上常量各自以行首 `const` 声明并赋值为 JSON。最小样例见 `tests/test_manual_checks.py`。
- 压缩包以手册根目录为起点，只包含文件，不含外层目录或目录条目。可将成品 `EDone-Guide.zip` 放在解压目录旁，也允许在根目录内保存该下载包本身。

成功时程序输出章节、步骤、流程、链接和文件数。失败时返回非零退出码。字幕应与对应步骤逐字一致且时间不越界，压缩包中的路径、大小和文件内容须与目录一致。完整发布还应实际解码媒体，检查声音和画面，并在浏览器中验证跳转、登录和权限。
