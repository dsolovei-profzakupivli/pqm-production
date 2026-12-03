"""Bounded JSON transport helpers; no storage, database or policy changes."""
import hashlib
import json
import re
import sys
import zlib

CHUNK = 65536
_STRUCTURE = re.compile(rb'\\.|["{}\[\]]')


def encode(data, **options):
    # JSONEncoder iterencode preserves dumps formatting, without its whole-document
    # Unicode result. A single escaped scalar can still be as large as that scalar.
    encoder = json.JSONEncoder(**options)
    pieces, chars = [], 0
    for fragment in encoder.iterencode(data):
        for start in range(0, len(fragment), CHUNK // 4):
            part = fragment[start:start + CHUNK // 4]
            pieces.append(part); chars += len(part)
            if chars >= CHUNK // 4:
                yield ''.join(pieces).encode('utf-8')
                pieces, chars = [], 0
    if pieces:
        yield ''.join(pieces).encode('utf-8')


def digest(data, **options):
    result = hashlib.sha256()
    for part in encode(data, **options):
        result.update(part)
    return result.hexdigest()


def decompress(raw, expected_size=None):
    """One complete zlib stream, bounded output chunks and fail-closed progress."""
    decoder = zlib.decompressobj()
    total = 0
    try:
        for start in range(0, len(raw), CHUNK):
            pending = raw[start:start + CHUNK]
            while pending:
                if decoder.eof:
                    raise ValueError('Unexpected data after compressed EOF')
                before = len(pending)
                part = decoder.decompress(pending, CHUNK)
                pending = decoder.unconsumed_tail
                if decoder.unused_data or (decoder.eof and pending):
                    raise ValueError('Unexpected data after compressed EOF')
                if len(pending) > before or (len(pending) == before and not part):
                    raise ValueError('Compressed decoder made no progress')
                if len(part) > CHUNK:
                    raise ValueError('Compressed decoder exceeded output bound')
                total += len(part)
                if expected_size is not None and total > expected_size:
                    raise ValueError('Replay exceeds recorded response size')
                if part:
                    yield part
        if not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
            raise ValueError('Incomplete or trailing compressed stream')
        if expected_size is not None and total != expected_size:
            raise ValueError('Replay response size mismatch')
    except zlib.error as exc:
        raise ValueError('Invalid compressed receipt') from exc


def array_objects(raw):
    """Strict JSON array grammar, decoding at most one card at a time.

    Every card is validated, including those later excluded by the predicate.
    Export callers exhaust this iterator before generating any XLSX response.
    """
    size = len(raw)
    def whitespace(pos):
        while pos < size and raw[pos] in b' \r\n\t':
            pos += 1
        return pos
    pos = whitespace(0)
    if pos == size or raw[pos] != 91:
        raise ValueError('Invalid snapshot array')
    pos = whitespace(pos + 1)
    if pos < size and raw[pos] == 93:
        if whitespace(pos + 1) != size:
            raise ValueError('Trailing snapshot data')
        return
    while True:
        if pos >= size or raw[pos] != 123:
            raise ValueError('Expected snapshot object')
        start = pos
        stack = []
        quoted = False
        end = None
        for match in _STRUCTURE.finditer(raw, start):
            token = match.group(); char = token[0]
            if quoted:
                if char == 34:
                    quoted = False
            elif char == 34:
                quoted = True
            elif char in (123, 91):
                stack.append(char)
                if len(stack) > sys.getrecursionlimit():
                    raise ValueError('Snapshot nesting exceeds decoder limit')
            elif char in (125, 93):
                if not stack or stack.pop() != (123 if char == 125 else 91):
                    raise ValueError('Mismatched snapshot structure')
                if not stack:
                    end = match.end()
                    break
        if end is None or quoted:
            raise ValueError('Incomplete snapshot object')
        try:
            card = json.loads(raw[start:end])
        except RecursionError as exc:
            raise ValueError('Snapshot nesting exceeds decoder limit') from exc
        if not isinstance(card, dict):
            raise ValueError('Invalid snapshot card')
        yield card
        pos = whitespace(end)
        if pos < size and raw[pos] == 93:
            if whitespace(pos + 1) != size:
                raise ValueError('Trailing snapshot data')
            return
        if pos >= size or raw[pos] != 44:
            raise ValueError('Expected snapshot separator')
        pos = whitespace(pos + 1)
        # The next iteration requires an object, rejecting trailing commas.
