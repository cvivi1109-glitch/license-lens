# license-lens

检查项目里用到的开源许可证是否冲突，并说明发布时需要履行哪些义务。

它解决的问题很具体：你在 README 里写了 MIT，但依赖里有 GPL 库，或者静态链接了 LGPL 库，那么这个 MIT 声明可能已经不成立。license-lens 会把项目 LICENSE、源码里的 SPDX 标识和依赖清单放在一起看，给出可以逐条核对的结论。

[![CI](https://github.com/cvivi1109-glitch/license-lens/actions/workflows/ci.yml/badge.svg)](https://github.com/cvivi1109-glitch/license-lens/actions)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

## 功能

- **许可证兼容性判断**：给出两个许可证能否混用，结论附带对应条款。
- **项目扫描**：扫描 LICENSE 文件、源码头部和依赖清单，冲突会标到文件和行号。
- **单文件扫描**：检查一个源文件里的 SPDX、版权声明和许可证提示。
- **适用范围与商用说明**：每种许可证覆盖什么、专利和商标怎么处理、能不能商用。
- **适配建议**：不能混用时，给出改许可、动态链接、替换依赖等具体做法。

## 安装

需要 Python 3.10 或更高版本。项目只使用标准库，不需要安装第三方依赖。

```bash
git clone https://github.com/cvivi1109-glitch/license-lens.git
cd license-lens
python -m license_lens --version
```

```
license-lens 0.3.0
```

也可以用可编辑模式安装，之后可以直接使用 `license-lens` 命令：

```bash
pip install -e .
```

## 快速开始

### 检查两个许可证

```bash
python -m license_lens check GPL-3.0 MIT
```

```
❌ [禁止] 上游 GPL-3.0  →  我的项目 MIT（dynamic）
   依据：GPL-3.0 具有强传染性，衍生作品必须同样开源；以 MIT 发布违反了这一义务。
   提示：改法一：把项目许可改为 GPL-3.0。
   提示：改法二：换掉该依赖（或改用 LGPL / MIT 的等价库）。
   法源（来自上游 GPL-3.0）：
     - GPL-3.0 §5：向下游传递授权，衍生作品必须同样以 GPL 发布
     - §6：分发目标代码时须提供对应源码
     - §11：专利授权
     - FSF 兼容性列表：GPL-3.0 与 MIT / BSD-3 / Apache-2.0 兼容，与 GPL-2.0-only 不兼容
   改法：python -m license_lens adapt GPL-3.0 MIT
```

方向反过来就没问题：

```bash
python -m license_lens check MIT GPL-3.0
# ✅ [允许] 上游 MIT  →  我的项目 GPL-3.0（dynamic）
```

### 扫描一个项目

```bash
python -m license_lens scan-project "D:\path\to\project"
```

下面是对 Flask 仓库的实际扫描结果（截取）：

```
# 项目许可证扫描报告

- 扫描目录：`D:\demo-scans\flask`
- 扫描文件：88
- 项目许可证：**BSD-3-Clause**（来源：清单字段 pyproject.toml）
- 依赖条目：8
- 冲突：0

## 1. 许可证文件

| 文件 | 识别结果 | 置信分 | 命中依据 |
|------|----------|:------:|----------|
| LICENSE.txt | BSD-3-Clause | 97 | 与内置 BSD-3-Clause 原文相似度 97% |

## 3. 依赖清单

| 依赖 | 版本 | 声明许可 | 解析 | 位置 |
|------|------|----------|------|------|
| blinker | — | 未声明 | ❓ 未知 | pyproject.toml:24 |
| click | — | 未声明 | ❓ 未知 | pyproject.toml:25 |
| jinja2 | — | 未声明 | ❓ 未知 | pyproject.toml:27 |
| werkzeug | — | 未声明 | ❓ 未知 | pyproject.toml:29 |

## 结论

⚠️ 未发现明确冲突，但有依赖的许可证未知，补齐后才能给出最终结论。
```

Flask 的 `pyproject.toml` 只写了依赖名，没有写每个依赖的许可证，所以这些依赖会显示为「未知」。工具不会根据包名去猜。

如果项目里确实有冲突，输出会像这样：

```
## 4. 冲突与风险
- ❌ **some-gpl-tool**（GPL-3.0，requirements.txt:4）：GPL-3.0 具有强传染性，
  衍生作品必须同样开源；以 MIT 发布违反了这一义务。
- ❌ **源码 src\vendor\legacy.py:1** 声明 GPL-3.0：GPL-3.0 具有强传染性，
  衍生作品必须同样开源；以 MIT 发布违反了这一义务。

## 结论
❌ 发现 2 个许可证冲突，当前组合不能直接对外发布。
```

### 扫描单个文件

```bash
python -m license_lens scan-file "D:\path\to\file.py"
```

```
# 单文件许可证扫描

- 文件：`D:\path\to\file.py`
- 大小：263 字节 ｜ 行数：9
- 识别结果：**GPL-3.0**

## 证据

| 行号 | 类型 | 值 | 解析许可 |
| 1 | SPDX | GPL-3.0-only | GPL-3.0 |
| 2 | Copyright | Copyright (c) 2020 Legacy Vendor | — |
```

## 命令

| 命令 | 作用 | 示例 |
|------|------|------|
| `list` | 列出支持的许可证 | `python -m license_lens list --all` |
| `show` | 查看一种许可证的详情和义务 | `python -m license_lens show "Apache 2.0"` |
| `scope` | 查看适用范围、专利商标、商用边界和法源 | `python -m license_lens scope GPL-3.0` |
| `commercial` | 评估能否商用、怎么商用 | `python -m license_lens commercial GPL-3.0` |
| `check` | 判断两个许可证能否混用 | `python -m license_lens check GPL-3.0 MIT` |
| `adapt` | 冲突时给出具体改法 | `python -m license_lens adapt LGPL-3.0 MIT --linkage static` |
| `obligations` | 输出义务清单 | `python -m license_lens obligations Apache-2.0` |
| `matrix` | 打印核心许可证兼容性矩阵 | `python -m license_lens matrix` |
| `citations` | 查看许可证原文条款 | `python -m license_lens citations GPL-3.0 --verify` |
| `scan` | 扫描手工标注的依赖清单 | `python -m license_lens scan examples/deps.txt` |
| `scan-file` | 扫描单个代码文件 | `python -m license_lens scan-file src/main.py` |
| `scan-project` | 扫描整个项目 | `python -m license_lens scan-project .` |

`scan-project` 的常用选项：

- `--project-license MIT`：手动指定项目许可证，覆盖自动识别结果。
- `--linkage static`：按静态链接判断，主要影响 LGPL。
- `--all-manifests`：递归扫描 `examples/` 等子目录中的依赖清单。

## 判定依据

判定规则来自许可证原文，项目里内置了 12 份 SPDX 官方许可证文本和 23 条条款切片。每条条款都记录了原文偏移量和 SHA-256，可以逐字核对。

```bash
python -m license_lens citations GPL-3.0 --verify
```

```
✅ 完整性校验通过：12 份原文 SHA-256 与 23 条条款偏移全部一致
```

判定时主要看这几条：

- 宽松许可可以并入传染性许可，反过来不行。MIT 的代码可以放进 GPL 项目，GPL 的代码不能放进 MIT 项目。
- LGPL 看链接方式。动态链接可以闭源，静态链接需要提供重新链接的方式。
- AGPL 看是否通过网络提供服务。SaaS 场景下必须向用户提供源码。
- 非商业许可不能用于商业项目。

## LICENSE 文件是怎么识别的

不是关键词匹配，而是把文件和内置原文做 5-gram Jaccard 相似度比对：

1. 文本转小写，压缩空白，只保留字母和数字。
2. 每连续 5 个词切一片，得到两个集合。
3. 相似度 = 交集大小 ÷ 并集大小。
4. 相似度 ≥ 90% 才确认；50%–90% 只提示「最接近某个许可证，需要人工确认」。

以 Flask 的 `LICENSE.txt` 为例：

```
候选 5-gram 数：207
BSD-3-Clause：交集 204 / 并集 211 = 96.68%
ISC：         交集 5   / 并集 315 = 1.59%
```

这样做的原因是 LGPL 原文里内嵌了 GPL 正文，单纯匹配关键词会把 LGPL 判成 GPL；做全文相似度比对时，LGPL 对 LGPL 原文是 100%，对 GPL 原文是 84.7%，可以正确区分。

相似度低于 90% 时不会强行归类。例如把 BSD-3 的第三条删掉，得到的 BSD-2 变体与 BSD-3 原文相似度是 82%，工具会提示人工确认，而不是直接判成 BSD-3。

## 支持的许可证

- 课堂常用的 5 种：MIT、Apache-2.0、BSD-3-Clause、GPL-3.0、LGPL-3.0
- 扩展 4 种：ISC、MPL-2.0、AGPL-3.0、Unlicense
- 商用受限的 3 种：CC-BY-NC-4.0、PolyForm-Noncommercial-1.0.0、BUSL-1.1

## 退出码

| 退出码 | 含义 |
|--------|------|
| 0 | 允许 |
| 1 | 有条件，或存在未识别的许可证 |
| 2 | 禁止，存在冲突 |
| 3 | 用法错误，或文件无法读取 |

## 项目结构

```
license_lens/
├── licenses.py       # 许可证元数据：类型、义务、适用范围、商用边界、法源
├── clauses.py        # 原文条款的读取与校验
├── core.py           # 归一化、兼容性规则引擎、依赖清单扫描、报告渲染
├── project_scan.py   # 真实项目扫描：LICENSE、源码头部、依赖清单
├── cli.py            # 命令行入口
└── data/
    ├── licenses/     # 12 份 SPDX 官方原文
    ├── clauses.json  # 23 条条款切片
    └── sources.json  # 原文地址与 SHA-256
```

兼容性判断使用策略模式，每条规则是一个实现了 `match()` 的类，按顺序注册在 `RULES` 里：

```python
RULES = (
    SameLicenseRule(),
    NonCommercialInboundRule(),
    PermissiveInboundRule(),
    WeakCopyleftInboundRule(),
    StrongCopyleftInboundRule(),
    FallbackRule(),
)
```

新增一种许可证只需要改 `licenses.py`，新增一条规则只需要加一个类并注册。详细的扩展说明见 [docs/设计说明.md](docs/设计说明.md)。

## 开发

```bash
python -m unittest discover -s tests -v
```

```
Ran 85 tests in 0.5s

OK
```

许可证原文和条款索引可以用脚本重新生成：

```bash
python scripts/build_license_data.py --download
```

CI 会在 Python 3.10、3.11、3.12 上运行全部测试。

## 已知限制

- 结果只作技术参考，不构成法律意见。涉及专利、GPL-2.0-only、AGPL 网络条款或衍生作品认定时，需要咨询律师。
- 目前内置 12 种许可证，不在列表中的许可证会显示「未识别」。
- 依赖清单里没有写许可证的依赖会显示「未知」，工具不会根据包名猜测。
- `--linkage` 是使用者的假设，工具无法自动判断静态链接还是动态链接。
- SPDX 表达式（如 `MIT OR Apache-2.0`）只保留原始写法，不做完整求值。

## 文档

- [docs/使用演示.md](docs/使用演示.md)：拿 Flask 项目一步步演示扫描流程
- [docs/法律依据与扫描方法.md](docs/法律依据与扫描方法.md)：许可证原文来源、校验方式和扫描原理
- [docs/协议的适用范围与商用指南.md](docs/协议的适用范围与商用指南.md)：适用范围、适配手段、商用模型
- [docs/设计说明.md](docs/设计说明.md)：问题定义、架构和扩展点
- [docs/验收记录.md](docs/验收记录.md)：各版本的真实运行输出

## 贡献

欢迎提交 Issue 和 PR。提 Issue 前请先搜索是否已有相同问题。提交代码前请确保：

```bash
python -m unittest discover -s tests -v
```

提交信息使用 `feat:`、`fix:`、`docs:`、`test:` 这类前缀。更多说明见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可证

本项目使用 [MIT License](LICENSE)。
