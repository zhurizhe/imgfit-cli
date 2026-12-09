import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image, ImageCms
from imgfit.cli import parse_args
from imgfit.codec import encode, prepare


class CodecContract(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.source = Path(self.tmp.name) / "input.png"

    def test_strip_keeps_color_profile(self):
        icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        Image.new("RGB", (64, 40)).save(self.source, icc_profile=icc)
        data = encode(self.source, parse_args([str(self.source), "--format", "jpg"]))
        with Image.open(io.BytesIO(data)) as output:
            self.assertEqual(output.info["icc_profile"], icc)

    def test_prepare_reuses_orientation_and_size_across_quality_attempts(self):
        Image.effect_noise((32, 16), 50).convert("RGB").save(self.source)
        opts = parse_args([str(self.source), "--format", "webp", "--max-width", "16"])
        with prepare(self.source, opts) as prepared:
            images = [prepared.encode(q) for q in (10, 95)]
        self.assertNotEqual(*images)
        for data in images:
            with Image.open(io.BytesIO(data)) as output:
                self.assertEqual(output.size, (16, 8))

    def test_keep_rejects_unrepresentable_description(self):
        from PIL.PngImagePlugin import PngInfo
        info = PngInfo()
        info.add_text("Comment", "retain this field")
        Image.new("RGB", (12, 12)).save(self.source, pnginfo=info)
        opts = parse_args([str(self.source), "--format", "jpg", "--metadata", "keep"])
        with self.assertRaisesRegex(ValueError, "metadata_error"):
            encode(self.source, opts)
