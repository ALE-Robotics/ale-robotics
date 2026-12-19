"""Inspect a restored controller before reading files, changing ownership or copying it."""

import os
import stat


def valid_tree(folder):
    """Allow a bounded tree of regular files and directories with a top-level run.sh."""
    found_entry = False
    size = files = directories = 0
    stack = [(folder, 0)]
    try:
        if not stat.S_ISDIR(os.lstat(folder).st_mode):
            return False
        while stack:
            path, depth = stack.pop()
            with os.scandir(path) as entries:
                for item in entries:
                    st = item.stat(follow_symlinks=False)
                    if stat.S_ISDIR(st.st_mode):
                        directories += 1
                        if directories > 5000 or depth >= 64:
                            return False
                        stack.append((item.path, depth + 1))
                    elif stat.S_ISREG(st.st_mode) and st.st_nlink == 1:
                        files += 1
                        size += st.st_size
                        if files > 5000 or size > 200 * 1024 * 1024:
                            return False
                        if depth == 0 and item.name == "run.sh":
                            found_entry = True
                    else:
                        return False
    except OSError:
        return False
    return found_entry
