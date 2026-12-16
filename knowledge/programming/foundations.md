# Programming Foundations

## What a program is
A program is an explicit set of instructions that transforms inputs into outputs. A useful program is correct, readable, testable, maintainable, and safe. Separate a problem into small steps: define the input, define the expected output, identify constraints, choose a representation, write the simplest algorithm, and test normal and unusual cases.

## Values, types, and variables
A value is data such as a number, string, boolean, list, or object. A type defines the operations that make sense for a value. Variables give names to values or storage locations. Prefer descriptive names (`total_price`, `user_id`) rather than cryptic names. Use constants for values that should not change. Validate data at boundaries instead of assuming input is well-formed.

## Control flow
Sequence runs statements in order. Selection (`if`, `else`, `switch`, `match`) chooses a branch. Iteration (`for`, `while`) repeats work. Functions package reusable behavior. A loop should make progress toward a clear stopping condition; otherwise it may run forever.

## Functions and interfaces
A function should have a clear purpose, explicit inputs, a useful result, and documented side effects. Keep functions small enough to understand. Prefer returning values over mutating global state. Use type annotations where the language supports them. An interface or contract describes what callers may rely on without exposing implementation details.

## Errors and validation
Distinguish invalid input, expected operational failures, and programmer defects. Validate untrusted input; handle expected exceptions specifically; preserve the original cause when rethrowing; and do not silently ignore failures. Error messages should explain what failed and what the caller can do next, without exposing secrets.

## State and mutability
State is information that changes over time. Mutable shared state creates hidden dependencies and race conditions. Prefer immutable data when practical, make ownership clear, and keep state changes close to the code that owns them. In concurrent programs, protect shared mutable state with suitable synchronization or use message passing.

## Complexity and maintainability
Optimize only after measuring. First choose a clear algorithm and data structure. Avoid needless duplication, overly broad functions, hidden dependencies, and premature abstraction. Comments should explain why a non-obvious decision exists; names should explain what code does.

## A practical problem-solving checklist
1. Restate the problem and examples.
2. Ask what inputs are valid and what output is required.
3. Identify edge cases: empty input, one item, duplicates, boundaries, invalid values, and large input.
4. Select data structures and an algorithm.
5. Implement a small, understandable version.
6. Add automated tests.
7. Run formatting, static checks, and tests.
8. Review security, performance, accessibility, and maintainability where relevant.

## Pseudocode example
```text
function find_max(numbers):
    if numbers is empty:
        return an explicit empty-input error
    best = first number
    for each number in numbers after the first:
        if number > best:
            best = number
    return best
```

The algorithm uses O(n) time and O(1) extra space.
