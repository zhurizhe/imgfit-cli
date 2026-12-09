import contextlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from imgfit.cli import main, parse_args


class FrameworkTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "输入 目录"
        self.src.mkdir()
        self.dst = self.root / "out"

    def args(self, *extra):
        return [str(self.src), "--format", "webp", "--output", str(self.dst), *extra]

    def invoke(self, *args, processor=None):
        terminal = io.StringIO()
        with contextlib.redirect_stdout(terminal), contextlib.redirect_stderr(terminal):
            status = main(list(args), **({"processor": processor} if processor else {}))
        return status, terminal.getvalue()

    def test_cli_help_via_public_entry(self):
        run = subprocess.run([sys.executable, "-m", "imgfit", "--help"],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        for option in ("--format", "--output", "--metadata", "--max-width",
                       "--max-height", "--preset", "--quality", "shopify-square",
                       "pinterest-pin", "youtube-thumbnail"):
            self.assertIn(option, run.stdout)

    def test_defaults_and_independent_caps(self):
        opts = parse_args(self.args("--max-height", "600"))
        self.assertEqual(opts.metadata, "strip")
        self.assertEqual(opts.max_height, 600)
        self.assertIsNone(opts.max_width)
        self.assertEqual(getattr(opts, "quality", None), 85)

    def test_t12_invalid_arguments(self):
        for flags in [("--quality", "0"), ("--quality", "101"), ("--max-width", "0"),
                      ("--max-height", "-1"), ("--format", "gif"),
                      ("--metadata", "copy")]:
            with self.subTest(flags=flags), self.assertRaises(SystemExit) as err:
                self.invoke(*self.args(*flags))
            self.assertEqual(err.exception.code, 2)
            self.assertFalse(self.dst.exists())

    def test_t12_no_candidates_or_missing_root(self):
        (self.src / "notes.txt").touch()
        self.assertEqual(self.invoke(*self.args())[0], 2)
        self.assertEqual(self.invoke(str(self.src / "missing"), *self.args()[1:])[0], 2)
        self.assertFalse(self.dst.exists())

    def test_t10_root_and_ancestor_are_invalid(self):
        (self.src / "a.jpg").touch()
        for path in (self.src, self.root, self.src / ".." / self.src.name):
            with self.subTest(path=path):
                self.assertEqual(self.invoke(*self.args("--output", str(path)))[0], 2)

    def test_t10_scan_skips_links_and_nested_output(self):
        self.dst = self.src / "nested" / "out"
        self.dst.mkdir(parents=True)
        (self.dst / "old.png").touch()
        (self.src / "loop").symlink_to(self.src, target_is_directory=True)
        sub = self.src / "子 文件夹"
        sub.mkdir()
        for ext in ("JPEG", "jpg", "PNG", "WebP", "HEIC"):
            (self.src / f"{ext}.{ext}").touch()
        (sub / "ignored.png").touch()
        (self.src / "alias.jpg").symlink_to(self.src / "jpg.jpg")
        (self.src / "readme.txt").touch()
        seen = []

        def observe(job, options):
            seen.append(job.relative_to(options.source))
            raise ValueError("test processor")

        status, report = self.invoke(*self.args(), processor=observe)
        self.assertEqual(status, 1)
        self.assertCountEqual(seen, [Path(f"{e}.{e}") for e in ("JPEG", "jpg", "PNG", "WebP", "HEIC")])
        self.assertIn("success=0 failed=5 skipped=1", report)
        self.assertIn("readme.txt", report)

    def test_t11_t13_processor_error_does_not_stop_batch(self):
        (self.src / "a.jpg").write_bytes(b"abcd")
        (self.src / "b.png").write_bytes(b"abcd")

        def processor(source, options):
            if source.name == "a.jpg":
                raise OSError("storage full")
            # Exercise the report/exit contract with an injected processor.
            return b"123456"

        status, report = self.invoke(*self.args(), processor=processor)
        self.assertEqual(status, 1)
        for expected in ("a.jpg", "storage full", "b.webp", "4", "6",
                         "-50.00%", "success=1 failed=1 skipped=0"):
            self.assertIn(expected, report)
        self.assertEqual((self.src / "a.jpg").read_bytes(), b"abcd")
        (self.src / "a.jpg").unlink()
        self.assertEqual(self.invoke(*self.args("--output", str(self.root / "fresh")), processor=processor)[0], 0)

    def test_t09_native_conflicts_and_no_overwrite(self):
        for name in ("x.jpg", "x.png", "okay.jpg", "A.jpg", "a.png"):
            (self.src / name).touch()
        self.dst.mkdir()
        # Measure the destination, which may be case-sensitive or insensitive.
        probe = self.dst / "probe"
        probe.touch()
        insensitive = (self.dst / "PROBE").exists()
        probe.unlink()
        status, report = self.invoke(*self.args(), processor=lambda *_: b"one")
        self.assertEqual(status, 1)
        self.assertFalse((self.dst / "x.webp").exists())
        self.assertEqual((self.dst / "A.webp").exists(), not insensitive)
        self.assertEqual((self.dst / "a.webp").exists(), not insensitive)
        self.assertIn("conflict", report)
        self.assertEqual(self.invoke(*self.args(), processor=lambda *_: b"two")[0], 1)
        self.assertEqual((self.dst / "okay.webp").read_bytes(), b"one")

    def test_t10_linked_destination_file(self):
        (self.src / "a.jpg").touch()
        self.dst.mkdir()
        outside = self.root / "outside"
        outside.write_bytes(b"original")
        (self.dst / "a.webp").symlink_to(outside)
        status, report = self.invoke(*self.args(), processor=lambda *_: b"unsafe")
        self.assertEqual(status, 1)
        self.assertEqual(outside.read_bytes(), b"original")

    def test_t10_native_root_aliases(self):
        path = self.root / "Photos"
        path.mkdir()
        alias = self.root / "PHOTOS"
        if not alias.exists():
            self.skipTest("destination is case-sensitive")
        self.src = path
        (path / "a.jpg").touch()
        self.assertEqual(self.invoke(*self.args("--output", str(alias)))[0], 2)
        self.dst = path / "Dist"
        self.dst.mkdir()
        (self.dst / "old.png").touch()
        self.dst = alias / "DIST"
        status, report = self.invoke(*self.args(), processor=lambda *_: b"new")
        self.assertEqual(status, 0)
        self.assertIn("success=1 failed=0 skipped=0", report)
        self.assertFalse((self.dst / "Dist").exists())

    def test_t09_late_destination_is_preserved(self):
        (self.src / "a.jpg").touch()

        def concurrent_writer(source, options):
            (options.output / "a.webp").write_bytes(b"already here")
            return b"new data"

        status, report = self.invoke(*self.args(), processor=concurrent_writer)
        self.assertEqual(status, 1)
        self.assertEqual(list(self.dst.iterdir()), [self.dst / "a.webp"])
        self.assertEqual((self.dst / "a.webp").read_bytes(), b"already here")

    def test_t13_failed_commit_leaves_no_staging_files(self):
        from unittest.mock import patch
        import errno
        for name in ("a.jpg", "b.jpg"):
            (self.src / name).write_bytes(b"input")
        link = os.link

        def fail_one(src, dst, **kwargs):
            if Path(dst).name == "a.webp":
                raise OSError(errno.ENOSPC, "No space left on device")
            return link(src, dst, **kwargs)

        with patch("os.link", side_effect=fail_one):
            status, report = self.invoke(*self.args(), processor=lambda *_: b"encoded")
        self.assertEqual(status, 1)
        self.assertIn("No space", report)
        self.assertEqual(list(self.dst.iterdir()), [self.dst / "b.webp"])
        self.assertEqual((self.src / "a.jpg").read_bytes(), b"input")


if __name__ == "__main__":
    unittest.main()
