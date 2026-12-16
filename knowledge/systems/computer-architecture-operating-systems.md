# Computer Architecture and Operating Systems

## Computer architecture
A CPU executes instructions using registers, arithmetic and logic units, control logic, caches, and memory interfaces. The instruction set architecture (ISA) defines the instructions and machine-visible behavior. A processor may execute instructions internally in pipelines or out of order while preserving required program-visible semantics.

## Memory hierarchy
Registers are fastest and smallest. CPU caches (often L1, L2, L3) reduce average access time. RAM holds active program data. SSDs and hard drives provide persistent storage but have higher latency. Locality matters: temporal locality means recently used data may be used again; spatial locality means nearby data may be used soon.

## Operating system responsibilities
An operating system manages processes, threads, virtual memory, files, devices, networking, permissions, and system calls. A process has an address space and resources; threads within a process share memory. Context switching lets the CPU move among runnable tasks.

## Virtual memory
Virtual memory gives processes a virtual address space that the operating system maps to physical memory. Page tables describe mappings. Memory protection separates processes and privilege levels. A page fault occurs when an access requires operating-system handling; it is not necessarily a program error.

## Filesystems
Filesystems organize persistent data into files and directories. They define naming, metadata, permissions, allocation, and recovery behavior. Applications should use documented APIs rather than assuming disk layout details.

## Processes and signals
A process may be started, monitored, signaled, and terminated. Exit codes communicate success or failure by convention. Child processes need careful lifecycle management so they do not become unreaped zombies on systems with that process model.

## Resource management
Close file descriptors and sockets, release locks, and handle partial reads/writes. Use scoped resource management such as context managers, RAII, or `defer` depending on the language.
