# Java, C#, C++, Rust, and Go

## Java
Java is statically typed and runs on the JVM. Classes, interfaces, generics, exceptions, and garbage collection are central concepts. Use try-with-resources for closeable resources. Prefer immutable data where possible and use collections according to their access patterns. Build projects with Maven or Gradle and test with JUnit.

```java
import java.util.List;

public final class NumberTools {
    private NumberTools() {}

    public static int sum(List<Integer> values) {
        return values.stream().mapToInt(Integer::intValue).sum();
    }
}
```

## C# and .NET
C# supports object-oriented, functional, and asynchronous programming. Use `async`/`await` for I/O work, `using` for resource cleanup, nullable reference types to expose nullability, and LINQ for readable data transformations. ASP.NET Core is commonly used for web APIs. NuGet manages packages.

```csharp
public static int SumPositive(IEnumerable<int> values)
{
    return values.Where(value => value > 0).Sum();
}
```

## C and C++
C exposes low-level memory and system interfaces. C++ adds abstractions such as classes, templates, RAII, smart pointers, and standard containers. Prefer `std::vector`, `std::string`, `std::unique_ptr`, and standard algorithms rather than manual memory management unless there is a measured need. Match every allocation with the correct ownership and lifetime. Compile with warnings and sanitizers during development.

```cpp
#include <numeric>
#include <vector>

int sum(const std::vector<int>& values) {
    return std::accumulate(values.begin(), values.end(), 0);
}
```

## Rust
Rust combines ownership, borrowing, lifetimes, algebraic data types, and pattern matching to prevent many memory-safety errors at compile time. Use `Result<T, E>` for recoverable failures and `Option<T>` for optional values. Borrow data where ownership transfer is unnecessary. Use `cargo fmt`, `cargo clippy`, and `cargo test`.

```rust
fn sum_positive(values: &[i32]) -> i32 {
    values.iter().copied().filter(|value| *value > 0).sum()
}
```

## Go
Go emphasizes small interfaces, explicit error returns, goroutines, channels, and simple tooling. Check returned errors. Keep packages focused and avoid unnecessary abstraction. Use `context.Context` for cancellation and deadlines. Run `gofmt`, `go vet`, and `go test`.

```go
func Sum(values []int) int {
    total := 0
    for _, value := range values {
        total += value
    }
    return total
}
```

## Cross-language principles
Learn each language's ownership and memory model, concurrency primitives, standard collections, error conventions, package system, test tools, and formatting rules. Do not translate syntax mechanically; use idioms that are natural and safe in the target language.
