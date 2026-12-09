"""POSIX output operations relative to an open directory, without following links."""
from collections import defaultdict
from contextlib import contextmanager
import os
from pathlib import Path
from uuid import uuid4


@contextmanager
def directory(root_fd, relative):
    fd = os.dup(root_fd)
    try:
        for name in relative.parts:
            try:
                os.mkdir(name, dir_fd=fd)
            except FileExistsError:
                pass
            try:
                child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            except OSError as error:
                raise OSError(f"cannot open output path {relative}: {error}") from error
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def native_conflicts(fd, items):
    """Resolve aliases using the destination filesystem's own filename lookup."""
    if len(items) < 2:
        return set()
    scratch = f".imgfit-plan-{uuid4().hex}"
    os.mkdir(scratch, 0o700, dir_fd=fd)
    groups = defaultdict(list)
    try:
        with directory(fd, Path(scratch)) as probe:
            try:
                for source, target in items:
                    marker = os.open(target.name, os.O_CREAT | os.O_WRONLY, 0o600, dir_fd=probe)
                    try:
                        groups[os.fstat(marker).st_ino].append(source)
                    finally:
                        os.close(marker)
            finally:
                for name in os.listdir(probe):
                    os.unlink(name, dir_fd=probe)
    finally:
        os.rmdir(scratch, dir_fd=fd)
    return {source for group in groups.values() if len(group) > 1 for source in group}


def plan_outputs(root_fd, jobs):
    # Different relative paths can address the same directory on this volume.
    parents = defaultdict(list)
    for source, target in jobs.items():
        parents[target.parent].append((source, target))
    folders = defaultdict(list)
    errors = {}
    for parent, items in parents.items():
        try:
            with directory(root_fd, parent) as fd:
                stat = os.fstat(fd)
                folders[stat.st_dev, stat.st_ino].extend(items)
        except OSError as error:
            errors.update((source, str(error)) for source, _ in items)
    for items in folders.values():
        try:
            with directory(root_fd, items[0][1].parent) as fd:
                for source in native_conflicts(fd, items):
                    errors[source] = "output name conflict"
                for source, target in items:
                    try:
                        os.stat(target.name, dir_fd=fd, follow_symlinks=False)
                    except FileNotFoundError:
                        continue
                    errors.setdefault(source, "output already exists")
        except OSError as error:
            errors.update((source, str(error)) for source, _ in items)
    return errors


def publish(root_fd, target, data):
    with directory(root_fd, target.parent) as fd:
        temp = f".imgfit-{uuid4().hex}.tmp"
        handle = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd)
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.write(data)
            # A concurrent writer can create the target after planning.
            os.link(temp, target.name, src_dir_fd=fd, dst_dir_fd=fd)
        finally:
            os.unlink(temp, dir_fd=fd)
