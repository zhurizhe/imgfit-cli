# ImgFit CLI

给定一个图片目录、目标格式、尺寸和体积上限，一次处理整批图片。成功项可直接交付，失败项列出原文件和原因。

当前阶段为 v0.1 产品设计，仓库尚无可运行的 CLI。以下为目标用法。

```sh
imgfit ./photos --format webp --max-size 200KB --max-width 1920 --output ./dist
```

- [产品文档](docs/product.md) · 使用场景、首版范围与商业假设
- [需求文档](docs/requirements.md) · 命令参数、文件规则与失败行为
- [测试文档](docs/test-plan.md) · 样本、验收步骤与预期结果
