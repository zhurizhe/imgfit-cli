# ImgFit CLI

ImgFit 免费版：离线转换单张图片或同一目录第一层最多 10 张候选图片。支持 JPG、PNG、WebP、HEIC 输入及 JPG、PNG、WebP 输出。保留原图，不覆盖已有成品。

```sh
imgfit photo.heic --format jpg
imgfit ./photos --format webp --max-width 1920 --quality 80 --output ./dist
imgfit ./photos --preset shopify-square --output ./square
```

`imgfit --help` 列出三个预设。未指定输出目录时，结果放在输入目录（单文件则为所在目录）的 `imgfit-out`。默认移除描述性元数据；如用 `--metadata keep`，不支持保留的字段会使单项明确失败。退出码：0 有成品且无失败，1 有单项失败，2 调用或整批错误。

## 从源码试跑

需要 Python 3.10+，以及支持 POSIX 目录描述符和硬链接的输出文件系统。安装阶段需要获取 Python 依赖，转换阶段不联网。当前版本已在 Linux x86_64 验证；请在目标 Mac 复测，Windows 暂不支持。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
imgfit --help
python -m unittest discover -s tests -v
IMGFIT_BIN="$(command -v imgfit)" python -m unittest discover -s acceptance -v
```

- [产品](docs/product.md) · [需求](docs/requirements.md) · [测试](docs/test-plan.md)
- [开发交接与复用核心](docs/development-handoff.md)
