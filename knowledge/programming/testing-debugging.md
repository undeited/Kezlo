# Software Testing and Debugging

## Testing levels
Unit tests isolate a function or small component. Integration tests check that components work together. End-to-end tests exercise a user workflow through the application. Regression tests preserve behavior that previously broke. Property-based tests generate many inputs and verify general properties. Performance tests measure latency, throughput, memory, and scalability.

## Arrange, Act, Assert
A clear unit test has three stages: arrange valid inputs and dependencies, act by calling the function, and assert the expected result. Include ordinary cases, empty values, boundaries, duplicates, invalid input, and failure paths. Tests should be deterministic and independent.

## Python unittest example
```python
import unittest


def divide(a: float, b: float) -> float:
    if b == 0:
        raise ZeroDivisionError("b must not be zero")
    return a / b


class DivideTests(unittest.TestCase):
    def test_divides_numbers(self):
        self.assertEqual(divide(8, 2), 4)

    def test_rejects_zero_denominator(self):
        with self.assertRaises(ZeroDivisionError):
            divide(8, 0)


if __name__ == "__main__":
    unittest.main()
```

## Debugging method
1. Reproduce the problem reliably.
2. Read the complete error and stack trace; find the first relevant application frame.
3. Reduce the case to the smallest failing example.
4. Inspect assumptions, types, values, control flow, and recent changes.
5. Form one hypothesis and test it with a focused observation.
6. Fix the underlying cause, not only the visible symptom.
7. Add a regression test and run the relevant suite.

## Useful Python tools
`pdb` and `breakpoint()` provide interactive debugging. `logging` records structured events. `unittest` and `pytest` run tests. `coverage` measures which lines tests exercise. `ruff` checks common style and errors. `mypy` or `pyright` can check type annotations.

## JavaScript tools
Use browser developer tools for breakpoints, network requests, console output, memory inspection, and performance traces. Node.js includes a debugger. Keep source maps available in development builds.

## Test doubles
A stub returns controlled values. A mock verifies interactions. A fake provides a lightweight working implementation. Use test doubles only around external boundaries such as clocks, file systems, databases, and network clients; do not mock every internal function.

## Reliability principles
Avoid tests that depend on the current time, public network services, random order, or shared mutable fixtures unless controlled. Use temporary directories and isolated databases. Clean up resources in `finally` blocks or context managers. A passing test suite raises confidence but does not prove the absence of defects.
