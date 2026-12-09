import argparse
from pathlib import Path
import re
import sys

from .batch import Options, run_batch
from .codec import encode


def positive(value):
    if not re.fullmatch(r"[0-9]+", value) or int(value) == 0:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return int(value)


def byte_size(value):
    match = re.fullmatch(r"([0-9]+)(KB|MB)", value)
    if not match:
        raise argparse.ArgumentTypeError("expected a positive size such as 200KB or 1MB")
    return positive(match[1]) * {"KB": 1000, "MB": 1000000}[match[2]]


def parse_args(argv):
    parser = argparse.ArgumentParser(prog="imgfit", allow_abbrev=False,
                                     description="Fit a directory of static images.")
    parser.add_argument("source", type=Path)
    parser.add_argument("--format", choices=["jpg", "png", "webp"], required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--max-size", type=byte_size, metavar="200KB")
    parser.add_argument("--max-width", type=positive, metavar="PIXELS")
    parser.add_argument("--max-height", type=positive, metavar="PIXELS")
    parser.add_argument("--metadata", choices=["strip", "keep"], default="strip")
    return Options(**vars(parser.parse_args(argv)))


def main(argv=None, *, processor=encode):
    options = parse_args(argv)
    try:
        return run_batch(options, processor)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"imgfit: {error}", file=sys.stderr)
        return 2
