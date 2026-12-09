from dataclasses import dataclass, replace
import os
from pathlib import Path

from .output import plan_outputs, publish


@dataclass(frozen=True)
class Options:
    source: Path
    output: Path
    format: str
    max_size: int | None
    max_width: int | None
    max_height: int | None
    metadata: str


def fits_budget(byte_count, limit):
    return limit is None or byte_count <= limit


def scan(options):
    jobs = {}
    skipped = []

    def scan_error(error):
        raise error

    existing_output = options.output.stat() if options.output.exists() else None
    for parent, dirs, files in os.walk(options.source, onerror=scan_error):
        base = Path(parent)
        children = []
        for name in sorted(dirs):
            child = base / name
            if child.is_symlink():
                continue
            if existing_output and os.path.samestat(child.stat(), existing_output):
                continue
            children.append(name)
        dirs[:] = children
        for name in sorted(files):
            path = base / name
            if path.is_symlink() or not path.is_file():
                continue
            relative = path.relative_to(options.source)
            if path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".heic"):
                jobs[relative] = relative.with_suffix("." + options.format)
            else:
                skipped.append(relative)
    return jobs, skipped


def run_batch(options, processor):
    options = replace(options, source=options.source.resolve(), output=options.output.resolve())
    if not options.source.is_dir():
        raise ValueError(f"input directory not found: {options.source}")
    if options.output.exists() and any(
        options.output.samefile(parent) for parent in (options.source, *options.source.parents)
    ):
        raise ValueError("output cannot be the input root or its ancestor")
    jobs, skipped = scan(options)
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
                path = options.source / source
                before = path.stat().st_size
                data = processor(path, options)
                after = len(data)
                if not fits_budget(after, options.max_size):
                    raise ValueError("cannot meet size limit")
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
