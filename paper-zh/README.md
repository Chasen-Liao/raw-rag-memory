# 中文翻译：Is Complex Agentic Memory Always Needed?

本目录是 arXiv:2610.30755 的中文 LaTeX 翻译。

- 原文：Zhengye Bao, Shengtao Zhang, Haokai Zhang, Shiqi Lou, Muning Wen, Minnan Luo. *Is Complex Agentic Memory Always Needed? Naive RAG Is Stronger Than We Thought*. arXiv:2610.30755, 2026.
- 原文链接：<https://arxiv.org/abs/2610.30755>
- 原文代码：<https://github.com/Litmeb/RAW-RAG>
- 原文许可：[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

## 文件

| 文件 | 说明 |
| --- | --- |
| `main_zh.tex` | 中文正文 + 英文附录；可直接用 XeLaTeX 编译 |
| `main_zh.pdf` | 已编译版本（72 页） |
| `math_commands.tex` | 原论文的数学宏 |
| `iclr2027_arxiv.bbl` | 原论文的参考文献（BibTeX 生成结果） |
| `figures/` | 原论文图片 |

## 编译

使用 XeLaTeX（在 TeX Live 2026 + Windows 上测试）：

```bash
xelatex main_zh.tex
xelatex main_zh.tex
xelatex main_zh.tex
```

文档使用 `ctexart` 与 `fontset=windows`。如果在非 Windows 平台编译，请把 `main_zh.tex` 中的 `fontset=windows` 改为 `fontset=fandol` 或本机已安装的中文字体集。

## 翻译范围

- 标题、摘要、正文第 1–6 节、致谢、图表标题均已翻译为中文。
- 附录（A–G）保留英文原文，以保证所有 `\ref`、表格、提示词和完整结果都可追溯；如需中文附录，可在此基础上继续翻译。
- 参考文献保持英文（学术惯例）；图片为原论文图片，未做改动。
- 表格中的方法名、指标缩写保留英文；表头和表注已翻译。

## 许可与引用

原文与译文均采用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 许可。转载或复用请保留原作者署名、原文链接和许可说明。译文仅供学习参考；如与原文有出入，以原文为准。

本翻译完成于 2026-12-07。
