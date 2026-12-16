# Design Patterns and Concurrency

## Patterns as tools
Design patterns name recurring solutions, not mandatory templates. Use a pattern when it reduces complexity and communicates intent.

## Common patterns
- Strategy: swap one algorithm or behavior for another through a shared interface.
- Factory: centralize creation when construction logic is complex or variable.
- Observer: notify subscribers when state changes; manage subscriptions and cleanup.
- Adapter: make one interface usable where another is expected.
- Decorator: add behavior around an object without changing its core implementation.
- Repository: isolate persistence operations from domain logic.
- Dependency injection: supply dependencies from outside so implementations can be tested or replaced.

## Concurrency concepts
Concurrency means tasks can make progress during overlapping periods; parallelism means work executes simultaneously. Race conditions occur when outcomes depend on timing. Deadlocks occur when tasks wait indefinitely for resources held by one another. Starvation occurs when a task repeatedly fails to obtain needed resources.

## Synchronization
Mutexes protect critical sections. Read-write locks allow multiple readers but exclusive writers. Semaphores control access to a limited number of resources. Condition variables coordinate waiting for state changes. Message queues and actors reduce shared mutable state.

## Async I/O
An event loop schedules tasks while operations wait for I/O. Awaiting a task does not make CPU-heavy work non-blocking. Use a worker pool or process for CPU-bound jobs. Always manage task errors, timeouts, cancellation, and resource cleanup.

## Thread-safe design
Prefer immutable messages, ownership boundaries, and queues where possible. Keep lock scope small and define a consistent lock order. Do not call unknown callbacks while holding locks unless the contract makes it safe.
