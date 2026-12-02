"""Read pinned evidence blobs in one bounded Git batch."""

from io import BytesIO

from .data import MAX_INPUT


def frozen_blobs(revisions, git):
    if any(not revision or any(char in revision for char in "\n\r\0") for revision in revisions):
        raise ValueError("invalid frozen evidence path")
    batch = ("\n".join(revisions) + "\n").encode("ascii")
    output = BytesIO(git("cat-file", "--batch", input=batch))
    blobs = []
    for _ in revisions:
        header = output.readline(128).split()
        if len(header) != 3 or header[1] != b"blob":
            raise ValueError("frozen evidence input is unavailable")
        size = int(header[2])
        if not 0 <= size <= MAX_INPUT:
            raise ValueError("frozen evidence input exceeds size limit")
        content = output.read(size)
        if len(content) != size or output.read(1) != b"\n":
            raise ValueError("received incomplete frozen evidence input")
        blobs.append(content)
    if output.read(1):
        raise ValueError("received unexpected frozen evidence input")
    return blobs
