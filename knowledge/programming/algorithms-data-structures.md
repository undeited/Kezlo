# Algorithms and Data Structures

## Complexity notation
Big-O describes an upper growth rate as input size n increases. O(1) is constant, O(log n) is logarithmic, O(n) is linear, O(n log n) is common for efficient comparison sorting, O(n²) is quadratic, and O(2ⁿ) is exponential. Big-O normally ignores constant factors and lower-order terms. Analyze time and extra space separately.

## Core structures
- Array/list: indexed sequence; typical indexed read O(1), middle insertion/removal O(n).
- Linked list: nodes connected by references; insertion at a known node can be O(1), but searching is O(n).
- Stack: last-in, first-out; useful for parsing, undo, and depth-first search.
- Queue: first-in, first-out; useful for scheduling and breadth-first search.
- Hash map/dictionary: key-value lookup average O(1), worst-case behavior depends on collisions and implementation.
- Set: unique values with efficient membership checks.
- Heap/priority queue: repeatedly obtains minimum or maximum in O(log n) insertion/removal.
- Tree: hierarchical data; balanced search trees support O(log n) search/insert/delete.
- Graph: vertices and edges; model routes, dependencies, networks, and relationships.

## Searching
Linear search checks items one by one and takes O(n). Binary search takes O(log n) but requires sorted data and a correctly maintained search interval. A common binary-search loop uses `low`, `high`, and `mid = low + (high - low) // 2` to avoid overflow in fixed-width integer languages.

## Sorting
Merge sort is stable, O(n log n) time, and normally O(n) extra space. Quicksort is typically O(n log n), but worst-case O(n²) without good pivot handling. Heapsort is O(n log n) and in-place but not stable. In real applications, use the language's standard sort unless a special constraint requires a custom algorithm.

## Graph algorithms
Breadth-first search finds shortest paths in an unweighted graph. Depth-first search explores deeply and is useful for connected components, cycle detection, and topological tasks. Dijkstra's algorithm finds non-negative weighted shortest paths. Bellman-Ford supports negative edges but detects reachable negative cycles. Topological sorting orders a directed acyclic graph.

## Dynamic programming
Dynamic programming stores solutions to overlapping subproblems. Define a state, recurrence, base cases, and evaluation order. Choose memoization (top-down) or tabulation (bottom-up). Confirm that the state contains enough information and that every transition reduces to solved states.

## Example: binary search in Python
```python
from collections.abc import Sequence

def binary_search(values: Sequence[int], target: int) -> int:
    """Return an index containing target, or -1 when it is absent.

    values must be sorted in ascending order.
    """
    low, high = 0, len(values) - 1
    while low <= high:
        middle = low + (high - low) // 2
        if values[middle] == target:
            return middle
        if values[middle] < target:
            low = middle + 1
        else:
            high = middle - 1
    return -1
```

## Choosing a structure
Choose based on operations that matter. Need ordered access? Use a list or array. Need unique values? Use a set. Need fast lookup by key? Use a map. Need repeatedly process oldest work? Use a queue. Need repeatedly select highest priority? Use a heap. Need relationships and paths? Use a graph. Measure performance on representative data.
