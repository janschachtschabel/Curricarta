"""Ids for everything the application creates: UUIDv7 (RFC 9562).

The first 48 bits are the Unix time in milliseconds, so ids of a later millisecond sort later and
an index on them grows at its end. PostgreSQL 17 has no uuidv7() and Python 3.13 no uuid.uuid7();
the rest is random (74 bits), enough that ids made in the same millisecond do not meet. Those one process
makes in a millisecond sort as they were made, each a random step above the one before (RFC 9562, 6.2,
method 2); those of several processes sort by chance there: an order that matters across them is a column
of its own (frame_part.position).
"""

import secrets
import threading
import time
import uuid

_VERSION = 7
_VARIANT = 0b10  # RFC 4122 / 9562
_RANDOM_BITS = 74  # 12 before the variant, 62 behind it
_STEP_BITS = 48

_lock = threading.Lock()
_last = (0, 0)  # the millisecond and the random part of the id made last


def new_id() -> uuid.UUID:
    global _last
    with _lock:
        milliseconds = time.time_ns() // 1_000_000
        drawn = secrets.randbits(_RANDOM_BITS)
        if milliseconds == _last[0]:
            above = _last[1] + 1 + secrets.randbits(_STEP_BITS)
            # past the end, after some 2**26 ids or by a first one next to it: by chance, as between processes
            drawn = above if above < 1 << _RANDOM_BITS else drawn
        _last = (milliseconds, drawn)
    random_a, random_b = drawn >> 62, drawn & (1 << 62) - 1
    value = (milliseconds & (1 << 48) - 1) << 80 | _VERSION << 76 | random_a << 64 | _VARIANT << 62 | random_b
    return uuid.UUID(int=value)
