"""Black-box Free v0.1 acceptance tests. Run against a checkout or IMGFIT_BIN."""
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageChops, ImageDraw, ImageStat, IptcImagePlugin, UnidentifiedImageError, features

PROJECT = Path(__file__).resolve().parents[1]
HEIC = PROJECT / "tests/fixtures/solid.heic"
CLI = [os.environ["IMGFIT_BIN"]] if "IMGFIT_BIN" in os.environ else [sys.executable, "-m", "imgfit"]
FORMATS = {"jpg": "JPEG", "png": "PNG", "webp": "WEBP"}


def snapshot(directory):
    return {p.relative_to(directory): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in directory.rglob("*") if not p.is_symlink() and p.is_file()}


def marked_jpeg(path):
    # The top edge becomes the right edge after applying EXIF orientation 6.
    im = Image.new("RGB", (1200, 800), "white")
    ImageDraw.Draw(im).rectangle((0, 0, 1199, 199), fill="red")
    exif = Image.Exif()
    exif[274] = 6
    exif[315] = "Fixture Author"
    exif[34853] = {1: "N", 2: (1, 2, 3)}
    exif[34665] = {36867: "2020:01:02 03:04:05", 40962: 1200, 40963: 800}
    xmp = (b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
           b'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
           b'<rdf:Description xmlns:dc="http://purl.org/dc/elements/1.1/" '
           b'dc:title="Fixture Title"/></rdf:RDF></x:xmpmeta>')
    im.save(path, exif=exif, xmp=xmp)
    # JPEG APP13 Photoshop resource 0x0404 with IPTC record 2:80 (by-line).
    record = b"\x1c\x02\x50\x00\x06Tester"
    block = (b"Photoshop 3.0\0" + b"8BIM\x04\x04\0\0" +
             struct.pack(">I", len(record)) + record + b"\0")
    data = path.read_bytes()
    path.write_bytes(data[:2] + b"\xff\xed" + struct.pack(">H", len(block) + 2) + block + data[2:])


class Delivery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.src = self.base / "输入 photos"
        self.src.mkdir()
        self.out = self.base / "dist"

    def pic(self, name, size=(256, 192), color="teal"):
        path = self.src / name
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", size, color).save(path)
        return path

    def invoke(self, command, output_dir):
        log = os.environ.get("IMGFIT_ACCEPTANCE_LOG")
        if log:
            inputs = []
            if os.access(self.src, os.R_OK):
                for name, digest in snapshot(self.src).items():
                    path = self.src / name
                    sample = dict(name=str(name), bytes=path.stat().st_size, sha256=digest)
                    try:
                        with Image.open(path) as im:
                            sample.update(format=im.format, pixels=im.size)
                    except (UnidentifiedImageError, OSError):
                        if digest == hashlib.sha256(HEIC.read_bytes()).hexdigest():
                            sample.update(format="HEIC", pixels=[256, 192])
                    inputs.append(sample)
        run = subprocess.run(command, cwd=PROJECT, capture_output=True, text=True, timeout=60)
        if log:
            record = dict(test=self.id(), command=command, exit=run.returncode,
                          stdout=run.stdout, stderr=run.stderr, inputs=inputs,
                          outputs={str(p): h for p, h in snapshot(output_dir).items()},
                          platform=platform.platform(), python=platform.python_version(),
                          pillow=Image.__version__, jpeg=features.version("jpg"),
                          webp=features.version("webp"))
            with Path(log).open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        return run

    def cli(self, *args, fmt="webp", out=None, source=None, code=0):
        command = [*CLI, str(source or self.src)]
        if fmt is not None:
            command.extend(["--format", fmt])
        command.extend(["--output", str(out or self.out), *args])
        previous = snapshot(self.src) if os.access(self.src, os.R_OK) else None
        run = self.invoke(command, out or self.out)
        report = run.stdout + run.stderr
        self.assertEqual(run.returncode, code, f"{command}\n{report}")
        if previous is not None and not (out or self.out).is_relative_to(self.src):
            self.assertEqual(snapshot(self.src), previous)
        return report

    def product(self, name, fmt, size, out=None):
        path = (out or self.out) / Path(name).with_suffix("." + fmt)
        with Image.open(path) as im:
            im.load()
            self.assertEqual((im.format, im.size), (FORMATS[fmt], size))
        return path

    def mixed(self):
        self.pic("相 片.JPEG")
        self.pic("p.png")
        self.pic("old.webp")
        shutil.copyfile(HEIC, self.src / "手机.HEIC")
        return ["相 片.JPEG", "p.png", "old.webp", "手机.HEIC"]

    def test_t01_mixed_delivery(self):
        names = self.mixed()
        self.pic("sub/ignored.png")
        report = self.cli("--max-width", "1920")
        self.assertIn("success=4 failed=0 skipped=0", report)
        self.assertEqual(len(snapshot(self.out)), 4)
        for name in names:
            self.product(name, "webp", (256, 192))
            self.assertIn(name, report)
            self.assertIn(str(Path(name).with_suffix(".webp")), report)

    def test_t02_format_matrix(self):
        names = self.mixed()
        # Run each pair in isolation so one missing codec cannot mask other pairs.
        pool = self.src.rename(self.base / "samples")
        self.src.mkdir()
        for fmt in FORMATS:
            for name in names:
                with self.subTest(source=name, target=fmt):
                    source = self.src / Path(name).name
                    shutil.copyfile(pool / name, source)
                    try:
                        out = self.base / (fmt + source.suffix)
                        self.cli(fmt=fmt, out=out, source=source)
                        self.product(source.name, fmt, (256, 192), out)
                    finally:
                        source.unlink()

    def test_t03_resize(self):
        cases = [((4000, 2000), ["--max-width", "1000"], (1000, 500)),
                 ((4000, 2000), ["--max-height", "600"], (1200, 600)),
                 ((4000, 2000), ["--max-width", "1000", "--max-height", "600"], (1000, 500)),
                 ((400, 200), ["--max-width", "1000"], (400, 200)),
                 ((500, 1500), ["--max-height", "600"], (200, 600)),
                 ((600, 300), ["--max-width", "600"], (600, 300)),
                 ((1, 1000), ["--max-height", "1"], (1, 1))]
        for i, (size, flags, expected) in enumerate(cases):
            with self.subTest(size=size, flags=flags):
                self.pic("a.png", size)
                out = self.base / str(i)
                self.cli(*flags, out=out)
                self.product("a.png", "webp", expected, out)

    def test_t04_presets(self):
        # An asymmetric image detects silent cropping, scaling, or incorrect centering.
        src = self.src / "marked.jpg"
        marked_jpeg(src)
        for preset, size in [("shopify-square", (2048, 2048)),
                             ("pinterest-pin", (1000, 1500)),
                             ("youtube-thumbnail", (3840, 2160))]:
            with self.subTest(preset=preset):
                out = self.base / preset
                self.cli("--preset", preset, fmt=None, out=out)
                with Image.open(self.product(src.name, "jpg", size, out)) as im:
                    # The 800 x 1200 oriented content fits all three frames at 1:1.
                    left = (size[0] - 800) // 2
                    top = (size[1] - 1200) // 2
                    for pos in [(0, 0), (left+790, top-5), (left+805, top+600)]:
                        self.assertGreater(min(im.getpixel(pos)), 240)
                    for pos in [(left+790, top+10), (left+790, top+1190)]:
                        red, green, blue = im.getpixel(pos)
                        self.assertGreater(red, 220)
                        self.assertLess(max(green, blue), 40)
                    self.assertFalse(im.getexif())
                    self.assertNotIn("xmp", im.info)
                    self.assertFalse(IptcImagePlugin.getiptcinfo(im))

    def test_t04_preset_downscale(self):
        src = self.pic("wide.png", (4000, 2000), "red")
        self.cli("--preset", "pinterest-pin", fmt=None)
        with Image.open(self.product(src.name, "jpg", (1000, 1500))) as im:
            # 1000 x 500 centered, with 500 rows of white above and below.
            for pos in [(5, 505), (995, 995)]:
                self.assertLess(im.getpixel(pos)[1], 40)
            for pos in [(500, 495), (500, 1005)]:
                self.assertGreater(min(im.getpixel(pos)), 240)

    def test_t04_preset_quality(self):
        # Compare JPEG quantization to a manual quality-85 export of the same pixels.
        for preset, size in [("shopify-square", (2048, 2048)),
                             ("pinterest-pin", (1000, 1500)),
                             ("youtube-thumbnail", (3840, 2160))]:
            with self.subTest(preset=preset):
                self.pic("art.png", size)
                manual = self.base / (preset + "-manual")
                self.cli("--quality", "85", fmt="jpg", out=manual)
                out = self.base / preset
                self.cli("--preset", preset, fmt=None, out=out)
                with Image.open(manual / "art.jpg") as ref, Image.open(out / "art.jpg") as result:
                    self.assertEqual(ref.quantization, result.quantization)

    def test_t05_limit(self):
        for i in range(10):
            self.pic(f"photo{i}.png", (4, 4))
        self.pic("sub/ignore.png")
        (self.src / "notes.txt").touch()
        with self.subTest(count=10):
            report = self.cli()
            self.assertIn("success=10 failed=0 skipped=1", report)
            self.assertEqual(len(snapshot(self.out)), 10)
        (self.src / "bad.jpg").write_bytes(b"broken")
        out = self.base / "overflow"
        with self.subTest(count=11):
            report = self.cli(out=out, code=2)
            self.assertIn("10", report)
            self.assertFalse(snapshot(out))

    def test_t06_metadata_and_orientation(self):
        src = self.src / "arrow.jpg"
        marked_jpeg(src)
        with Image.open(src) as im:
            self.assertEqual(im.getexif()[274], 6)
            self.assertEqual(IptcImagePlugin.getiptcinfo(im)[(2, 80)], b"Tester")
            self.assertIn(b"Fixture Title", im.info["xmp"])
            self.assertTrue(im.getexif().get_ifd(34853))
        for mode in ("default", "strip", "keep"):
            with self.subTest(mode=mode):
                out = self.base / mode
                flags = [] if mode == "default" else ["--metadata", mode]
                self.cli("--max-height", "600", *flags, fmt="jpg", out=out)
                with Image.open(self.product(src.name, "jpg", (400, 600), out)) as im:
                    self.assertGreater(im.getpixel((380, 300))[0], 200)
                    self.assertLess(im.getpixel((380, 300))[1], 40)
                    self.assertGreater(min(im.getpixel((20, 300))), 210)
                    exif = im.getexif()
                    self.assertIn(exif.get(274), (None, 1))
                    details = exif.get_ifd(34665)
                    for tag, actual in [(40962, 400), (40963, 600)]:
                        self.assertIn(details.get(tag), (None, actual))
                    if mode == "keep":
                        self.assertEqual(exif.get(315), "Fixture Author")
                        self.assertEqual(details.get(36867), "2020:01:02 03:04:05")
                        self.assertEqual(tuple(exif.get_ifd(34853)[2]), (1, 2, 3))
                        self.assertIn(b"Fixture Title", im.info.get("xmp", b""))
                        self.assertEqual(IptcImagePlugin.getiptcinfo(im)[(2, 80)], b"Tester")
                    else:
                        self.assertNotIn("exif", im.info)
                        self.assertNotIn("xmp", im.info)
                        self.assertFalse(IptcImagePlugin.getiptcinfo(im))

    def test_t07_quality(self):
        src = Image.frombytes("RGB", (128, 128), random.Random(7).randbytes(128*128*3))
        src.save(self.src / "detail.png")
        for fmt in ("jpg", "webp"):
            with self.subTest(fmt=fmt):
                errors = []
                for quality in (1, 100):
                    out = self.base / f"{fmt}-{quality}"
                    self.cli("--quality", str(quality), fmt=fmt, out=out)
                    with Image.open(self.product("detail.png", fmt, src.size, out)) as im:
                        errors.append(sum(ImageStat.Stat(ImageChops.difference(src, im.convert("RGB"))).rms))
                self.assertLess(errors[1], errors[0])

    def test_t08_alpha_and_animation(self):
        im = Image.new("RGBA", (64, 64), (0, 0, 255, 0))
        ImageDraw.Draw(im).rectangle((32, 0, 63, 63), fill="red")
        im.save(self.src / "alpha.png")
        for fmt in FORMATS:
            with self.subTest(fmt=fmt):
                out = self.base / fmt
                self.cli(fmt=fmt, out=out)
                with Image.open(self.product("alpha.png", fmt, im.size, out)) as result:
                    pixel = result.convert("RGBA").getpixel((4, 30))
                    if fmt == "jpg":
                        self.assertGreater(min(pixel[:3]), 245)
                    else:
                        self.assertEqual(pixel[3], 0)
        (self.src / "alpha.png").unlink()
        im.save(self.src / "anim.webp", save_all=True, append_images=[Image.new("RGBA", im.size, "red")], duration=100)
        with Image.open(self.src / "anim.webp") as anim:
            self.assertEqual(anim.n_frames, 2)
        report = self.cli(code=1)
        self.assertRegex(report, r"(?im)^.*anim\.webp.*(多帧|动画|multi.frame|animat)")
        self.assertFalse(snapshot(self.out))

    def test_t09_conflicts_and_rerun(self):
        for name in ("p.jpg", "p.png", "other.jpg"):
            self.pic(name)
        report = self.cli(code=1)
        for name in (r"p\.jpg", r"p\.png"):
            self.assertRegex(report, rf"(?im)^.*{name}.*(冲突|conflict|collision)")
        files = snapshot(self.out)
        self.assertEqual(set(files), {Path("other.webp")})
        self.product("other.jpg", "webp", (256, 192))
        report = self.cli(code=1)
        self.assertRegex(report, r"(?im)^.*other\.jpg.*(存在|exist)")
        self.assertEqual(snapshot(self.out), files)

    def test_t10_nested_output_and_links(self):
        out = self.src / "out"
        out.mkdir()
        external = self.base / "outside"
        external.mkdir()
        (out / "escape.webp").symlink_to(external / "escaped.webp")
        (self.src / "loop").symlink_to(self.src, target_is_directory=True)
        self.pic("safe.jpg")
        self.pic("escape.png")
        self.pic("sub/ignored.png")
        self.pic("out/prior.png")
        before = snapshot(self.src)
        report = self.cli(out=out, code=1)
        self.assertIn("success=1 failed=1 skipped=0", report)
        self.assertRegex(report, r"(?im)^.*escape\.png.*(链接|路径|已存在|link|path|exist)")
        self.assertFalse(list(external.iterdir()))
        self.product("safe.jpg", "webp", (256, 192), out)
        self.assertEqual(snapshot(self.src), before | {Path("out/safe.webp"): snapshot(out)[Path("safe.webp")]})
        for bad in (self.src, self.base):
            self.cli(out=bad, code=2)

    def test_t11_mixed_errors(self):
        self.pic("ok.jpg")
        (self.src / "cut.jpg").write_bytes((self.src / "ok.jpg").read_bytes()[:32])
        shutil.copyfile(self.src / "ok.jpg", self.src / "wrong.png")
        (self.src / "other.txt").touch()
        report = self.cli(code=1)
        self.assertIn("success=1 failed=2 skipped=1", report)
        for name in ("ok.jpg", "cut.jpg", "wrong.png", "other.txt"):
            self.assertIn(name, report)
        reasons = [next(line for line in report.splitlines() if name in line).split(name, 1)[1].strip()
                   for name in ("cut.jpg", "wrong.png")]
        self.assertTrue(all(reasons))
        self.assertNotEqual(*reasons)
        self.assertEqual(set(snapshot(self.out)), {Path("ok.webp")})
        self.product("ok.jpg", "webp", (256, 192))

    def test_t11_negative_reduction(self):
        src = self.pic("tiny.png", (1, 1))
        report = self.cli(fmt="jpg")
        output = self.product(src.name, "jpg", (1, 1))
        old, new = src.stat().st_size, output.stat().st_size
        self.assertGreater(new, old)
        row = next(line for line in report.splitlines() if "tiny.png" in line)
        for size in (old, new):
            self.assertRegex(row, rf"\b{size}\b")
        reduction = re.search(r"(-\d+(?:\.\d+)?)%", row)
        self.assertIsNotNone(reduction, row)
        self.assertAlmostEqual(float(reduction[1]), (old-new)*100/old, delta=0.01)

    def test_t12_invalid_and_empty(self):
        self.cli(code=2)
        self.pic("valid.jpg")
        for args in [("--quality", "0"), ("--quality", "101"), ("--max-height", "-1"),
                     ("--format", "gif"), ("--format", "png", "--quality", "85")]:
            with self.subTest(args=args):
                self.assertTrue(self.cli(*args, code=2).strip())
        run = self.invoke([*CLI, str(self.src), "--output", str(self.out)], self.out)
        self.assertEqual(run.returncode, 2)
        self.assertTrue(run.stderr)
        self.assertFalse(snapshot(self.out))

    @unittest.skipUnless(os.name == "posix" and os.geteuid() != 0, "requires unprivileged POSIX account")
    def test_t12_permissions(self):
        self.pic("a.jpg")
        self.out.mkdir()
        for path, mode in [(self.src, 0), (self.out, 0o555)]:
            with self.subTest(path=path):
                path.chmod(mode)
                try:
                    self.assertTrue(self.cli(code=2).strip())
                finally:
                    path.chmod(0o755)
        self.assertFalse(snapshot(self.out))

    def test_t14_single_and_default_output(self):
        photo = self.pic("手 机.png")
        self.pic("unused.jpg")
        for source, expected in [(photo, {"手 机.webp"}), (self.src, {"手 机.webp", "unused.webp"})]:
            with self.subTest(source=source):
                default = self.src / "imgfit-out"
                before = snapshot(self.src)
                run = self.invoke([*CLI, str(source), "--format", "webp"], default)
                self.assertEqual(run.returncode, 0, run.stderr + run.stdout)
                self.assertEqual(set(snapshot(default)), {Path(x) for x in expected})
                for name in expected:
                    self.product(name, "webp", (256, 192), default)
                shutil.rmtree(default)
                self.assertEqual(snapshot(self.src), before)

    def test_t14_invalid_single_input(self):
        real = self.pic("real.png")
        alias = self.src / "alias.png"
        alias.symlink_to(real)
        note = self.src / "note.txt"
        note.touch()
        for source in (alias, note):
            with self.subTest(source=source):
                report = self.cli(source=source, code=2)
                self.assertIn(source.name, report)
                self.assertFalse(snapshot(self.out))

    def test_t15_pro_flags(self):
        self.pic("ok.png")
        for flags in [("--max-size", "200KB"), ("--recursive",), ("--preserve-tree",),
                      ("--report", "json"), ("--report", "csv")]:
            with self.subTest(flags=flags):
                report = self.cli(*flags, code=2)
                self.assertIn(flags[0], report)
                self.assertRegex(report, r"(?i)\bpro\b")
                self.assertFalse(snapshot(self.out))

    def test_t16_preset_conflicts(self):
        self.pic("ok.png")
        for flags in [("--format", "jpg"), ("--max-width", "1000"), ("--max-height", "1200"),
                      ("--quality", "85"), ("--metadata", "strip")]:
            with self.subTest(flags=flags):
                report = self.cli("--preset", "shopify-square", *flags, fmt=None, code=2)
                self.assertIn("--preset", report)
                self.assertIn(flags[0], report)
                self.assertRegex(report, r"(?i)conflict|incompatible|not allowed|cannot.*(with|combin)|冲突|互斥|混用")
                self.assertFalse(snapshot(self.out))
        report = self.cli("--preset", "unknown", fmt=None, code=2)
        self.assertIn("unknown", report)
        self.assertFalse(snapshot(self.out))
