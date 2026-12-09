from dataclasses import dataclass, replace
import os
from pathlib import Path

from .output import plan_outputs, publish


@dataclass(frozen=True)
class Options:
    source: Path
    output: Path | None
    format: str
    max_width: int | None = None
    max_height: int | None = None
    metadata: str = "strip"
    quality: int = 85
    preset: str | None = None


CANDIDATES = {".jpg", ".jpeg", ".png", ".webp", ".heic"}
FREE_MAX_FILES = 10


def scan(options):
    jobs, skipped = {}, []
    single = options.source.is_file()
    if single:
        if options.source.suffix.lower() not in CANDIDATES:
            raise ValueError(f"unsupported input file: {options.source.name}")
        paths = [options.source]
    else:
        paths = sorted(options.source.iterdir())
    for path in paths:
        if path.is_symlink() or not path.is_file():
            continue
        relative = Path(path.name)
        if path.suffix.lower() in CANDIDATES:
            jobs[relative] = relative.with_suffix("." + options.format)
        else:
            skipped.append(relative)
    return jobs, skipped


def run_batch(options, processor):
    if options.source.is_symlink():
        raise ValueError(f"input must not be a symlink: {options.source.name}")
    source = options.source.resolve(strict=True)
    single = source.is_file()
    if not single and not source.is_dir():
        raise ValueError(f"input must be a file or directory: {source}")
    root = source.parent if single else source
    requested = options.output if options.output is not None else root / "imgfit-out"
    if requested.is_symlink():
        raise ValueError(f"output root must not be a symlink: {requested}")
    output = requested.resolve()
    options = replace(options, source=source, output=output)
    if output in (root, *root.parents) or (output.exists() and any(
        output.samefile(parent) for parent in (root, *root.parents)
    )):
        raise ValueError("output cannot be the input root or its ancestor")
    jobs, skipped = scan(options)
    if len(jobs) > FREE_MAX_FILES:
        raise ValueError(f"Free accepts at most {FREE_MAX_FILES} candidates; found {len(jobs)}")
    for path in skipped:
        print(f"SKIP {path}")
    if not jobs:
        print(f"success=0 failed=0 skipped={len(skipped)}")
        raise ValueError("no candidate images")

    if os.name != "posix":
        raise ValueError("this development framework requires a POSIX filesystem")
    options.output.mkdir(parents=True, exist_ok=True)
    if not os.access(options.output, os.W_OK | os.X_OK):
        raise ValueError(f"output directory is not writable: {options.output}")
    root_fd = os.open(options.output, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    successes = 0
    try:
        errors = plan_outputs(root_fd, jobs)
        for source, target in jobs.items():
            try:
                if source in errors:
                    raise ValueError(errors[source])
                path = root / source
                before = path.stat().st_size
                data = processor(path, options)
                after = len(data)
                publish(root_fd, target, data)
            except (OSError, ValueError) as error:
                print(f"FAIL {source}: {error}")
                continue
            reduction = f"{(before - after) * 100 / before:.2f}%" if before else "n/a"
            print(f"OK {source} -> {target} {before} -> {after} bytes ({reduction})")
            successes += 1
    finally:
        os.close(root_fd)
    failed = len(jobs) - successes
    print(f"success={successes} failed={failed} skipped={len(skipped)}")
    return 1 if failed else 0
