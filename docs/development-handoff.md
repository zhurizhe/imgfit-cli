# ImgFit Free 开发交接

Free 已实现同层 10 张配额、静态 JPG/PNG/WebP/HEIC 输入、手动格式转换和三个预设。开发验证见[测试记录](test-plan.md)。未发布；在 macOS 上请按 README 试跑一批真实图片，特别核对 HEIC、照片朝向、透明区、带 GPS 的 JPEG、APFS 上的大小写同名，以及不可写目录。

## 可复用 Python 核心

`imgfit.codec.encode(source, options)` 返回合格成品字节；`prepare` 可把解码、方向校正、尺寸和元数据处理放在多次编码之前：

```python
from pathlib import Path
from imgfit.batch import Options
from imgfit.codec import prepare

photo = Path("photo.heic")
opts = Options(source=photo, output=None, format="webp", max_width=1920)
with prepare(photo, opts) as img:
    for quality in (85, 80, 75):
        data = img.encode(quality)
        if len(data) <= 200_000:
            break
    else:
        raise ValueError("size_limit")
```

这段示例只演示核心调用。这一层不写盘、不扫描目录、不施加 10 张限制。Free CLI 的预设、格式名与默认值由 `imgfit.presets` 和 CLI 契约确定；复用者仍须负责选择合格的成品、安全提交和报告。如需跨运行时集成，应锁定**通过集成测试**的版本，再设计打包方式，不把 Python 解释器或依赖留给用户临时配置。当前没有改动其他仓库。

## 仍待验证的边界

- 预设按既定规格输出，并未对 Shopify、Pinterest、YouTube 提交测试。
- 元数据 keep 遇到不支持的容器字段、扩展 XMP 或无法安全改写的旧尺寸/方向字段，明确报错；非 JPG 目标不会悄悄丢失 JPEG APP13/IPTC。默认 strip 不以删除 ICC 为代价。极端规格与各种厂商 HEIC 仍应通过真实素材复测。
- WIP 版本仅在 Linux 通过源码和安装后验收；macOS 真机、大小写不敏感文件系统、最终分发和平台声明仍待验证。输出层暂不支持 Windows。
- 还未选择公开发行许可证，当前不替项目所有者决定授权条款。
