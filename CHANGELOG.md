# 变更记录

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

### 修复
- `scan-file` 扫描 LICENSE 文件时改用全文相似度识别（此前误用源码注释识别，导致 Flask 的 LICENSE.txt 显示"未识别"）
- `scan-project` 默认只扫描根目录依赖清单，避免 `examples/` 子项目污染结果；新增 `--all-manifests`
- 许可证文件只收集根目录与 `vendor/` / `third_party/` / `licenses/` 下的文件，忽略 `docs/license.rst` 这类文档

### 计划中
- 从 `requirements.txt` / `package.json` / `pom.xml` 自动识别依赖，无需手工标注许可证
- 从 PyPI / npm 元数据自动抓取依赖许可（带离线缓存）
- HTML 报告输出，含兼容性矩阵图
- 支持 SPDX 表达式（如 `MIT OR Apache-2.0`）

## [0.3.0] - 2026-12-02

### 新增
- 内置 12 份 SPDX 官方许可证原文（`license_lens/data/licenses/`）
- 内置 23 条精确条款切片，记录原文偏移量与 SHA-256（`license_lens/data/clauses.json`）
- `citations` 命令：查看原文条款；`--verify` 校验全部原文与条款完整性
- `scan-file`：扫描单个代码文件（SPDX / Copyright / 注释区许可证提示）
- `scan-project`：扫描真实项目目录（LICENSE / 源码 / 依赖清单 / 冲突）
- 依赖清单解析：requirements.txt / package.json / pyproject.toml / Cargo.toml / go.mod / pom.xml
- 源码 SPDX 冲突检测（与项目许可证比对）
- `.license-lens-ignore` 忽略机制
- 示例项目 `examples/demo-project`（故意包含 2 个 GPL 冲突）
- `scripts/build_license_data.py`：可复现的原文下载与条款索引构建

### 修复
- LGPL / AGPL 原文内嵌 GPL 正文导致的家族误判（改用 5-gram Jaccard 相似度）
- 扫描器自身代码中的 SPDX 正则与许可特征字符串被误报
- SPDX `-only` / `-or-later` 写法未被归一化

### 变更
- LICENSE 识别改为与内置原文做相似度比对，阈值 90%，低置信度只提示"最接近"
- 测试从 62 个增加到 83 个

## [0.2.0] - 2026-11-11

### 新增
- `scope` 命令：输出适用范围（覆盖 / 不覆盖）、专利与商标授权、链接传染性、网络服务传染、源码义务与法源
- `commercial` 命令：按「销售软件 / SaaS / 内嵌 / 内部使用」分场景评估能否商用
- `adapt` 命令：不能混用时给出 5~6 条具体改法（改许可 / 动态链接 / 进程隔离 / 换依赖 / 买授权 / 仅内部使用）
- `check` 输出新增「判定依据（法源）」，每条判定附许可证条款号
- 知识库扩展：新增 AGPL-3.0、MPL-2.0、ISC、Unlicense，以及非商业许可 CC-BY-NC-4.0、PolyForm-Noncommercial-1.0.0、BUSL-1.1
- 新增 `NonCommercialInboundRule`：非商业许可默认判定为「有条件」
- 新增文档《协议的适用范围、适配与商用指南》
- 新增 24 个测试（总计 62 个）

### 变更
- `list` 输出增加「商用」列
- 适用范围与商用信息以结构化字段写入 `licenses.py`，规则引擎无需改动即可使用

## [0.1.0] - 2026-10-13

### 新增
- 许可证知识库：课堂必记 5 种（MIT / Apache-2.0 / BSD-3-Clause / GPL-3.0 / LGPL-3.0）+ 4 种扩展（ISC / MPL-2.0 / AGPL-3.0 / Unlicense）
- 许可证写法归一化：支持 `MIT License`、`Apache 2.0`、`GPLv3`、`BSD 3-Clause` 等常见别名
- 兼容性规则引擎（策略模式 + 规则注册表），输出 `允许 / 有条件 / 禁止 / 未知` 与判定依据
- 动态链接 / 静态链接对 LGPL 传染性的不同判定
- `scan` 依赖清单扫描，生成 Markdown 合规报告（含逐条判定、冲突详情、义务清单）
- `matrix` 兼容性矩阵输出，可直接粘贴进汇报材料
- 命令行退出码约定，便于接入 CI
- 38 个标准库单元测试，零第三方依赖
- GitHub Actions CI（Python 3.10 / 3.11 / 3.12）
- 贡献指南、Issue 模板、PR 模板

[Unreleased]: https://github.com/cvivi1109-glitch/license-lens/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/cvivi1109-glitch/license-lens/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/cvivi1109-glitch/license-lens/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/cvivi1109-glitch/license-lens/releases/tag/v0.1.0
