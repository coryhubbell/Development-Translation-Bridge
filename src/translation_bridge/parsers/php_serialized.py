"""Read PHP's serialized scalars, arrays and stdClass export records as data."""

import math
import re


_INTEGER = re.compile(rb"-?[0-9]{1,20}")


def read_php_data(data: bytes):
    reader = _Reader(data.strip())
    value = reader.read()
    if reader.position != len(reader.data):
        raise ValueError("Unexpected trailing PHP-serialized data")
    return value


class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.position = 0

    def take(self, length):
        end = self.position + length
        if length < 0 or end > len(self.data):
            raise ValueError("Invalid PHP-serialized data length")
        value = self.data[self.position:end]
        self.position = end
        return value

    def expect(self, token):
        if self.take(len(token)) != token:
            raise ValueError("Invalid PHP serialization delimiter")

    def number(self, delimiter, parse):
        end = self.data.find(delimiter, self.position, self.position + 64)
        if end < 0:
            raise ValueError("Invalid PHP serialization number")
        value = self.take(end - self.position)
        self.expect(delimiter)
        if parse is int and not _INTEGER.fullmatch(value):
            raise ValueError("Invalid PHP serialization integer")
        return parse(value)

    def quoted(self):
        length = self.number(b":", int)
        self.expect(b'"')
        value = self.take(length)
        self.expect(b'"')
        return value

    def entries(self, depth, count):
        self.expect(b"{")
        if not 0 <= count <= (len(self.data) - self.position) // 6:
            raise ValueError("Invalid PHP serialization entry count")
        entries = {}
        for _ in range(count):
            key = self.read(depth + 1)
            if type(key) not in (str, int):
                raise ValueError("Invalid PHP serialization key")
            entries[key] = self.read(depth + 1)
        self.expect(b"}")
        return entries

    def read(self, depth=0):
        if depth > 64:
            raise ValueError("PHP serialization exceeds the nesting limit")
        kind = self.take(1)
        if kind == b"N":
            self.expect(b";")
            return None
        self.expect(b":")
        if kind == b"s":
            value = self.quoted().decode("utf-8")
            self.expect(b";")
            return value
        if kind == b"i":
            return self.number(b";", int)
        if kind == b"b":
            value = self.take(1)
            self.expect(b";")
            if value not in (b"0", b"1"):
                raise ValueError("Invalid PHP serialization boolean")
            return value == b"1"
        if kind == b"d":
            value = self.number(b";", float)
            if not math.isfinite(value):
                raise ValueError("Invalid PHP serialization float")
            return value
        if kind == b"a":
            values = self.entries(depth, self.number(b":", int))
            return list(values.values()) if all(key == index for index, key in enumerate(values)) else values
        if kind == b"O":
            if self.quoted() != b"stdClass":
                raise ValueError("Unsupported class in PHP serialization")
            self.expect(b":")
            return self.entries(depth, self.number(b":", int))
        raise ValueError(f"Unsupported PHP serialization type {kind!r}")
