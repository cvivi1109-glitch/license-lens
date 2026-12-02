# v0.3.0 — 法条原文内置 + 真实项目扫描

**发布日期**：2026-12-02
**版本类型**：功能增强（Minor）

---

## 为什么有这个版本

老师/审阅意见：

> 「信息必须完全准确，你那些什么法律条款必须是真的内置在项目中，所有扫描必须合规合理，必须能应用到实际，比如让你扫描一个代码文件或者一个项目，给出扫描之后的真实结果。」

v0.2.0 的条款是"转述"，扫描只支持手工标注的依赖清单。
v0.3.0 把这两点做实：

1. **法条原文内置**：12 份 SPDX 官方原文 + 23 条精确条款切片，可逐字核验；
2. **真实扫描**：直接扫描代码文件与项目目录，输出带文件行号的证据。

---

## 一、法条原文内置

### 1.1 内置了什么

| 内容 | 位置 | 数量 |
|------|------|------|
| 许可证完整原文 | `license_lens/data/licenses/*.txt` | 12 份 |
| 条款切片（含偏移量） | `license_lens/data/clauses.json` | 23 条 |
| 原文来源与 SHA-256 | `license_lens/data/sources.json` | 12 条 |
| 可复现构建脚本 | `scripts/build_license_data.py` | 1 个 |

来源：SPDX license-list-data 官方仓库
`https://raw.githubusercontent.com/spdx/license-list-data/main/text/<SPDX-ID>.txt`

### 1.2 可核验

```bash
python -m license_lens citations GPL-3.0 --verify
```

```
✅ 完整性校验通过：12 份原文 SHA-256 与 23 条条款偏移全部一致
```

校验内容：
- 重新计算 12 份原文的 SHA-256，与 `sources.json` 比对；
- 重新读取每条条款的 `text[start:end]`，与 `clauses.json` 的 quote 逐字比对。

测试中也固化了同样的校验（`tests/test_v03_scan.py::TestClauseIntegrity`）。

### 1.3 示例：GPL-3.0 §5(c) 原文

以下是 `citations GPL-3.0` 输出的真实原文片段：

```
c) You must license the entire work, as a whole, under this License to anyone who comes into
   possession of a copy. This License will therefore apply, along with any applicable section 7
   additional terms, to the whole of the work, and all its parts, regardless of how they are packaged.
```

这就是"GPL 衍生作品必须同样 GPL"的法律出处。

---

## 二、真实扫描能力

### 2.1 `scan-file` —— 扫描单个代码文件

```bash
python -m license_lens scan-file examples/demo-project/src/vendor/legacy.py
```

真实输出：

```
# 单文件许可证扫描

- 文件：`examples/demo-project/src/vendor/legacy.py`
- 大小：263 字节 ｜ 行数：9
- 识别结果：**GPL-3.0**

## 证据
| 行号 | 类型 | 值 | 解析许可 |
| 1 | SPDX | GPL-3.0-only | GPL-3.0 |
| 2 | Copyright | Copyright (c) 2020 Legacy Vendor | — |
```

支持三类证据：
- `SPDX-License-Identifier:`（且校验 SPDX 值格式）
- `Copyright (c) YYYY ...`
- 注释区内的许可证原文特征

### 2.2 `scan-project` —— 扫描整个项目

```bash
python -m license_lens scan-project examples/demo-project
```

真实输出（节选）：

```
- 项目许可证：**MIT**（来源：LICENSE 文件 LICENSE）
- 扫描文件：4
- 依赖条目：4
- 冲突：1

## 4. 冲突与风险
- ❌ **some-gpl-tool**（GPL-3.0，requirements.txt:4）：GPL-3.0 具有强传染性，衍生作品必须同样开源；以 MIT 发布违反了这一义务。
- ❌ **源码 src\vendor\legacy.py:1** 声明 GPL-3.0：GPL-3.0 具有强传染性，衍生作品必须同样开源；以 MIT 发布违反了这一义务。
- ⚠️ 1 个依赖的许可证未知，需人工补全（工具不会根据包名猜测）

## 结论
❌ 发现 2 个许可证冲突，当前组合不能直接对外发布。
```

退出码：`2`

### 2.3 支持的依赖清单

`requirements.txt` / `package.json` / `pyproject.toml` / `Cargo.toml` / `go.mod` / `pom.xml`

**不根据包名猜许可证**：清单里没写许可证的依赖，一律显示 `❓ 未知`。

### 2.4 扫描本项目自身

```bash
python -m license_lens scan-project .
```

```
- 扫描文件：14
- 项目许可证：**MIT**
- 冲突：0
```

7 个源码文件的 `SPDX: MIT` 全部被正确识别，**0 条误报**。

---

## 三、准确性修复

### 3.1 LGPL / AGPL 与 GPL 的家族误判

问题：LGPL 原文内嵌了 GPL 正文，关键词匹配会把 LGPL 判成 GPL；GPL 附录又提到 LGPL，反向也会误判。

修复：LICENSE 识别改为与内置原文做 **5-gram Jaccard 相似度**比对。

实测：

```
12 份官方原文 → 12/12 全部正确识别
真实 MIT 文件（换版权人）→ 92-93%，识别为 MIT
BSD-2 变体（删第 3 条）→ 82%，拒绝自动确认，提示人工核对
```

阈值：**≥90% 才确认**；50%–90% 只报"最接近 X，需人工确认"。

### 3.2 自扫描误报

问题：扫描器自己的源码里含有 SPDX 正则和许可证特征字符串，会被当成声明。

修复：
- SPDX 值必须符合 SPDX 表达式格式（排除 `\s` 这类正则片段）；
- 许可证提示只扫描**注释行**（排除代码字符串）。

结果：扫描本项目得到 7 条 MIT SPDX + 7 条版权声明，0 条误报。

### 3.3 SPDX `-only` / `-or-later`

`GPL-3.0-only`、`LGPL-3.0-or-later` 等写法现在能正确归一化。

---

## 四、测试

```
Ran 83 tests in 0.4s

OK
```

从 62 个增加到 83 个，新增 21 个用例覆盖：
- 原文 SHA-256 与条款偏移完整性
- 12 份官方原文的识别准确率
- LGPL/GPL 家族消歧
- BSD-2 不被误判为 BSD-3
- 单文件扫描（SPDX / Copyright）
- 项目扫描（依赖冲突 + 源码冲突）
- 自扫描无误报
- `.license-lens-ignore` 生效
- CLI 退出码

---

## 五、已知限制

- 判定仍为技术辅助，**不构成法律意见**。
- 只内置 12 种许可证，不在库里的显示"未识别"。
- 相似度 <90% 的 LICENSE 文件不自动确认。
- 依赖许可证不猜，清单未声明即"未知"。
- 独立进程/服务是否构成衍生作品存在判例分歧，工具标注"需律师确认"。
- SPDX 表达式（`MIT OR Apache-2.0`）只记录原始表达式，不做完整求值。

---

## 六、升级方式

```bash
git pull
python -m unittest discover -s tests
python -m license_lens citations MIT --verify
python -m license_lens scan-project examples/demo-project
```

---

## 许可证

[MIT](LICENSE)
