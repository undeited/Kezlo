# Python Programming Guide

## Language overview
Python is a dynamically typed, general-purpose language with readable syntax and a large standard library. Indentation defines code blocks. Use a supported Python version and a virtual environment for project dependencies.

## Core syntax
```python
from collections.abc import Iterable


def total_positive(numbers: Iterable[int]) -> int:
    return sum(number for number in numbers if number > 0)


if __name__ == "__main__":
    print(total_positive([-2, 3, 4]))
```

## Data structures
Lists are ordered and mutable. Tuples are ordered and immutable. Dictionaries map hashable keys to values. Sets store unique hashable items. Choose `collections.deque` for efficient operations at both ends, `Counter` for frequencies, and `defaultdict` when a missing key should be initialized automatically.

## Functions and classes
Use positional-only, keyword-only, default, and variadic parameters deliberately. Avoid mutable default arguments. Use `dataclasses.dataclass` for simple data containers. Use properties for controlled attribute access. Use composition when one object should delegate to another.

## Files and paths
Prefer `pathlib.Path` and explicit encodings. Use context managers so files close reliably.
```python
from pathlib import Path

path = Path("notes.txt")
text = path.read_text(encoding="utf-8")
path.write_text(text + "\nUpdated", encoding="utf-8")
```

## Errors
Catch specific exceptions, preserve causes with `raise ... from exc`, and do not return fake success values after an error. Validate data at program boundaries.

## Type hints
Use built-in generics such as `list[str]`, `dict[str, int]`, and `str | None` on modern Python. Use `Protocol` for structural interfaces and `TypedDict` for dictionary-shaped data. Type hints help tools but do not validate values at runtime.

## Concurrency
Use `asyncio` for large numbers of concurrent I/O tasks, threads for blocking I/O when appropriate, and multiprocessing for CPU-heavy work that can be split. Do not assume async makes CPU-bound tasks faster. Use locks or queues when sharing mutable state.

## Testing and packaging
Use `unittest` or `pytest`; keep tests deterministic. Define dependencies in `pyproject.toml` or requirements files. Use virtual environments, formatters, linters, and type checkers. Build a package with a clear module layout and documented entry points.

## Common pitfalls
Avoid `is` for value equality (use `==` except for identity checks such as `x is None`). Beware shared nested mutable objects. Do not modify a collection while iterating over it unless the operation is designed for that. Be careful with floating-point equality, time zones, and implicit text encodings.
