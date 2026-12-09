import argparse
from pathlib import Path
import re
import sys

from .batch import Options, run_batch
from .codec import encode
from .presets import PRESETS


def positive(value):
    try:
        n = int(value) if re.fullmatch(r"[0-9]+", value) else 0
    except ValueError:
        n = 0
    if n < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return n


def parse_args(argv):
    parser = argparse.ArgumentParser(prog="imgfit", allow_abbrev=False,
                                     description="Convert one static image or at most 10 images in one directory.")
    parser.add_argument("source", type=Path)
    parser.add_argument("--format", choices=["jpg", "png", "webp"])
    parser.add_argument("--preset", choices=PRESETS,
                        help="; ".join(f"{name}: {w}x{h} JPG ({label})"
                                       for name, (w, h, label) in PRESETS.items()))
    parser.add_argument("--output", type=Path, help="destination directory (default: imgfit-out)")
    parser.add_argument("--max-width", type=positive, metavar="PIXELS")
    parser.add_argument("--max-height", type=positive, metavar="PIXELS")
    parser.add_argument("--quality", type=positive, help="JPG/WebP quality 1–100 (default 85)")
    parser.add_argument("--metadata", choices=["strip", "keep"], help="default: strip")
    tokens = list(sys.argv[1:] if argv is None else argv)
    for token in tokens[:tokens.index("--")] if "--" in tokens else tokens:
        name = token.split("=", 1)[0]
        if name in {"--max-size", "--recursive", "--preserve-tree", "--report"}:
            parser.error(f"{name} is an ImgFit Pro option")
    args = parser.parse_args(tokens)
    if args.preset:
        for key in ("format", "max_width", "max_height", "quality", "metadata"):
            if getattr(args, key) is not None:
                parser.error(f"--preset conflicts with --{key.replace('_', '-')}")
        args.format = "jpg"
    elif not args.format:
        parser.error("choose --format or --preset")
    if args.quality is not None and (args.format == "png" or args.quality > 100):
        parser.error("--quality accepts 1–100 and is only for JPG/WebP")
    return Options(**(vars(args) | {"quality": args.quality or 85, "metadata": args.metadata or "strip"}))


def main(argv=None, *, processor=encode):
    options = parse_args(argv)
    try:
        return run_batch(options, processor)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"imgfit: {error}", file=sys.stderr)
        return 2
