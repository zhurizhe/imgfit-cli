# ImgFit Free 开发交接

交接日期为 2026-12-09。**下一步先改命令行和输入扫描。** 第一个可验收的结果是：Free 帮助能找到三个预设，目录只扫描第一层，11 张候选在调用编码器前整批退出，Pro 参数得到明确提示。这一步可以在图片编码器尚未接入时完成。

## 接手时的状态

当前成果在本地工作区，基于提交 `c174a11`。`imgfit/`、`tests/`、`acceptance/` 和 `pyproject.toml` 在交接时仍未跟踪，单独检出该提交会缺少框架和测试。以[免费版需求](requirements.md)为行为契约，以[T01～T16](test-plan.md)为验收依据。

| 本机源码复跑 | 2026-12-09 结果 | 对开发的意义 |
| --- | --- | --- |
| 框架测试 | 12 个方法，9 过、3 失败 | 三处缺口分别是预设帮助、质量默认值、同层扫描。输出重名、并发写入保护和提交错误清理已有通过的回归测试。 |
| CLI 验收 | 20 个方法，2 过、18 失败 | 通过的是 T12 的非法调用和权限测试。旧解析器也会拒绝未知参数，所以还需 T07 验证合法质量值能生效。当前编码器对每张图都报未实现。 |

## 开发顺序

| 顺序 | 改动位置与操作 | 何时可以进入下一步 |
| --- | --- | --- |
| 1. 接通 Free 命令和批次规则 | 在 [cli.py](../imgfit/cli.py) 解析格式或预设，记录用户显式传入的选项，再应用默认值。这样即使显式传入默认值 `--quality 85`，也能识别它与预设的冲突。在 [batch.py](../imgfit/batch.py) 支持单文件和同层目录、默认 `imgfit-out` 及平铺输出。先判断输入链接再解析真实路径。将旧的目标体积参数改为 Pro 提示，按候选扩展名在解码、规划输出前核对 10 张上限。 | 框架 12 项通过；T15、T16 通过。用已有的 `processor` 注入接口验证 10 张可处理，第 11 张即使损坏也令整批退出 2，处理器调用次数为零。T05、T14 的真实成品在第 2 步复验。 |
| 2. 打通真实图片转换 | 实现 [codec.py](../imgfit/codec.py) 的 `encode(source, options) -> bytes`。沿用 Python，建议先用 Pillow 和 pillow-heif 验证仓库的[真实 HEIC](../tests/fixtures/solid.heic) 到 JPG，再扩到 12 种组合。把实际采用的库列入 [pyproject.toml](../pyproject.toml) 的运行依赖。按内容解码、检查输入格式和帧数、校正方向，再缩放、合成透明区域并编码。批次层统一负责落盘和报告。 | T01～T03、T05～T12、T14 的黑盒测试通过。特别核对 T06 的方向和隐私字段；keep 遇到无法保留的字段须明确报错。T09、T10、T13 的原件保护和写入回归仍通过。 |
| 3. 接通三个预设的成品 | 让帮助信息和编码器共用一份预设定义。Shopify 方图 2048 × 2048、Pinterest 竖图 1000 × 1500、YouTube 横图 3840 × 2160。三者均为 JPG、质量 85、strip。复用第 2 步的方向和透明处理，将画面等比缩小、居中放入白色画布，小图保留原像素。 | T04 的画布、边缘像素、隐私字段及质量对照通过，再运行两个完整套件。 |

文件提交继续复用 [output.py](../imgfit/output.py) 的冲突规划和临时文件提交。检查目标是否存在之后，仍可能有另一个进程创建同名文件，提交操作本身必须保留“不覆盖”的保证。

## 从仓库根目录验证

源码开发使用虚拟环境。以下示例适用于 macOS 的 POSIX shell，安装后的定向测试可多次复跑。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[acceptance]'

# 第 1 步可独立验证的范围
python -m unittest discover -s tests -v
python -m unittest discover -s acceptance -k test_t15 -v
python -m unittest discover -s acceptance -k test_t16 -v

# 完整源码验收；JSONL 记录命令、退出码、终端输出及样本哈希，按次追加
mkdir -p test-results
IMGFIT_ACCEPTANCE_LOG=test-results/free-dev.jsonl python -m unittest discover -s acceptance -v
```

**分发另行验证。** 今天的基线来自 macOS 源码。Windows 当前会在批处理入口被拒绝，输出层还使用 POSIX 目录描述符及硬链接。若下一轮交付 Windows 包，需先适配安全提交，并在 Windows 文件系统复验重名、链接、权限及写入失败。对每个拟支持平台，用 `IMGFIT_BIN` 指向实际安装后的可执行文件复跑 CLI 验收，记录系统、架构、包版本及跳过项。若实现和测试均使用 Pillow，再用另一解码器抽查成品。只有通过的平台和格式组合才能写入支持清单。
