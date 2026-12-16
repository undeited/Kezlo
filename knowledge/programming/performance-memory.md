# Performance and Memory Optimization

## Measure first
Profile representative workloads before optimization. Distinguish CPU time, wall-clock latency, allocation rate, memory footprint, I/O wait, and network delay. A benchmark should use realistic inputs, repeat runs, and avoid measuring setup unintentionally.

## Algorithmic improvements
A better algorithm or data structure often matters more than micro-optimizations. Reduce unnecessary repeated work, avoid accidental quadratic loops, use indexes for lookup, and batch operations when appropriate.

## Memory use
Understand object lifetimes, copies, references, ownership, and garbage collection. Stream large files rather than loading everything at once. Release file handles and external resources. Watch for retaining references to objects that are no longer needed.

## Caching
Caching stores computed values to avoid repeated work. Define cache keys, expiration, invalidation, size limits, and consistency expectations. Beware stale data and unbounded caches. Cache only when the workload demonstrates a benefit.

## Network and UI latency
Use compression where useful, minimize round trips, parallelize independent I/O within rate and resource limits, and make long-running operations cancellable. For interfaces, show progress and avoid blocking the main thread.

## Performance regression tests
Track stable metrics, compare equivalent environments, and use thresholds that account for noise. Do not optimize to a synthetic benchmark that misrepresents actual usage.
