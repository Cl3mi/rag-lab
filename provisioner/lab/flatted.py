"""Parser for the "flatted" format n8n uses for execution data (npm package `flatted`).

Every object, array and string is stored once in a top-level array; inside objects and arrays,
strings are indices (as strings) into that array. Numbers, booleans and null stay inline.
"""
import json


def parse(text: str):
    values = json.loads(text)
    resolved: dict[int, object] = {}

    def ref(value):
        return resolve(int(value)) if isinstance(value, str) else value

    def resolve(index: int):
        if index in resolved:
            return resolved[index]
        value = values[index]
        if isinstance(value, list):
            out = resolved[index] = []
            out.extend(ref(v) for v in value)
        elif isinstance(value, dict):
            out = resolved[index] = {}
            out.update((k, ref(v)) for k, v in value.items())
        else:
            out = resolved[index] = value
        return out

    return resolve(0)
