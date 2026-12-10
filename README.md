# raw-rag-memory

本仓库是 Chasen 认领的社区任务 **Build and Integrate a First-Principles Agent Memory Benchmark** 的工作仓库。

- 任务 Issue：<https://github.com/Prism-Shadow/penguin-harness-community/issues/90>
- 目标仓库：<https://github.com/Prism-Shadow/penguin-harness-benchmark>
- 相关论文：<https://arxiv.org/abs/2610.30755>

## 当前内容

| 目录 / 文件 | 内容 |
| --- | --- |
| `corpus/schema.sql` | 无损原始历史库（`history.sqlite`，含 SQLite `FTS5` 虚拟表与分层图视图表）与独立审计库（`audit.sqlite`）表结构定义 |
| `corpus/build_corpus.py` | 45 会话跨工具（`claude-code`、`codex`、`kimi-code`、`penguin-harness`）确定性语料生成器，输出字节级可复现的 `history.sqlite`、`sessions.jsonl` 和 `data.sha256` |
| `corpus/build_graph_view.py` | 六层 Stratified Graph View（`Trace`、`Unit`、`Entity`、`Evolution`、`Community`、`Crystal`）构建器，含 `replaces`/`enriches`/`confirms`/`challenges` 边与原始记录钻取指针 |
| `corpus/lossy_baselines.py` | 有损记忆基线（`atomic_facts.json`、`rolling_summary.json`）导出器与 Memory Tax / Net Value 对账计算器 |
| `corpus/memctl.py` | 无损原始历史与分层图视图 CLI（`fts`、`grep`、`sql`、`show-session`、`show-message`、`graph-overview`、`graph-walk`、`drill-down`），内置只读保护与 `audit.sqlite` 读取 Token 自动记账 |
| `agent-memory/` | 6 道 Harbor 0.23.0 评测题（`CASE-001` 至 `CASE-006`）、批量运行配置 `job.yaml` 与来源说明 `SOURCE.md` |
| `tests/` | 语料库 Schema 完整性、跨运行 SHA-256 一致性、FTS5 BM25 排序、分层图视图指针与 Token 节省率自动化测试 |
| `paper-original/` | arXiv:2610.30755 的原始 LaTeX 源码（CC BY 4.0） |
| `paper-zh/` | 动机论文 *Is Complex Agentic Memory Always Needed? Naive RAG Is Stronger Than We Thought* 的中文 LaTeX 翻译（正文中文，附录保留英文原文） |

论文翻译的编译方式、翻译范围和许可说明见 [`paper-zh/README.md`](paper-zh/README.md)。

## 快速验证（PR-1：无损原始历史语料与 SQLite FTS5 基线）

```bash
# 1. 生成确定性 45 会话语料与 SHA-256 校验清单
python3 corpus/build_corpus.py --out /tmp/bench_corpus --seed 20261208

# 2. 执行 FTS5 BM25 检索并自动记录读取 Token 到 audit.sqlite
python3 corpus/memctl.py \
  --db /tmp/bench_corpus/history.sqlite \
  --audit-db /tmp/bench_corpus/audit.sqlite \
  fts "FSEvents append"

# 3. 校验只读语料文件未被篡改，并运行单元测试套件
sha256sum --check /tmp/bench_corpus/data.sha256
pytest tests/test_corpus.py
```

## 后续计划

围绕 issue #90 的 benchmark 设计、语料、Harbor 任务、raw-history 基线和 Memory Tax 评测将在后续提交中加入本仓库（或拆分到独立的数据仓库）。当前仓库先保存论文翻译，便于对照原文讨论评测设计。

## 许可

论文原文与中文译文均采用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 许可；详见 [`LICENSE`](LICENSE) 与 [`NOTICE.md`](NOTICE.md)。
