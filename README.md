# ImgFit CLI

本仓库开发 ImgFit 免费版：离线转换单张图片或同一目录第一层最多 10 张候选图片，提供三个平台尺寸预设。以下是目标用法。

```sh
imgfit photo.heic --format jpg
imgfit ./photos --preset shopify-square --output ./dist
```

当前仍是旧开发框架，图片编解码器、数量限制、预设和免费版参数契约待接入。当前 `--help` 仍列有旧参数。免费版的产品范围以需求文档为准。

- [产品文档](docs/product.md) · 使用场景、首版范围与商业假设
- [需求文档](docs/requirements.md) · 命令参数、文件规则与失败行为
- [测试文档](docs/test-plan.md) · 样本、验收步骤与预期结果
- [开发交接](docs/development-handoff.md) · 当前缺口、下一步改动与验收命令

## 本地运行和验证

在仓库根目录用 Python 3.10 及以上版本运行。当前写入层使用 POSIX 目录文件描述符及同目录硬链接，本次在 macOS 验证。

```sh
python3 -m imgfit --help
python3 -m unittest discover -s tests -v
```

要通过安装后的命令运行图片验收，在虚拟环境中执行以下命令。Pillow 仅用于制作测试样本及读取验收产物。详细结果见[测试与验收记录](docs/test-plan.md)。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install '.[acceptance]'
imgfit --help
mkdir -p test-results
IMGFIT_BIN="$(command -v imgfit)" IMGFIT_ACCEPTANCE_LOG=test-results/cli.jsonl \
  python -m unittest discover -s acceptance -v
```

编解码器的接入点为 `imgfit.codec.encode(source, options)`。文件提交层负责保护原图和已有目标。
