# demo-project

用于演示 `license-lens scan-project` 的最小项目：

- 项目本身：MIT
- `src/vendor/legacy.py`：声明为 GPL-3.0-only（应当被检测为冲突）
- `requirements.txt`：包含一个 GPL-3.0 依赖（应当被检测为冲突）

```bash
python -m license_lens scan-project examples/demo-project
```
