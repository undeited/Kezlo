# Software Architecture and Design

## Separation of concerns
Keep user-interface code, domain rules, persistence, and transport concerns separate. Each module should have a clear responsibility and a small public interface. Dependency direction should point toward stable domain logic rather than toward frameworks or storage details.

## Common architecture styles
A layered application often separates presentation, application services, domain logic, and infrastructure. MVC separates model, view, and controller responsibilities. Hexagonal architecture places the domain at the center and interacts with outside systems through ports and adapters. Event-driven systems communicate through events and require careful handling of ordering, retries, and duplicates. Microservices can provide independent deployment and scaling, but add network, observability, and operational complexity.

## Design principles
- Prefer composition over deep inheritance hierarchies.
- Keep modules cohesive and minimize coupling.
- Depend on abstractions at boundaries.
- Make invalid states difficult to represent.
- Use dependency injection for replaceable infrastructure.
- Keep public APIs stable and document contracts.
- Use the simplest architecture that meets current needs.

## SOLID overview
Single Responsibility: a module has one reason to change. Open/Closed: extend behavior without repeatedly modifying stable code. Liskov Substitution: implementations preserve the contract of their base abstraction. Interface Segregation: clients should not depend on methods they do not use. Dependency Inversion: high-level policy should not depend directly on low-level details.

## Configuration
Keep environment-specific settings outside source code. Validate configuration at startup and fail with a clear message. Never commit passwords, tokens, private keys, or connection strings. Provide a safe example file with placeholders.

## Logging and observability
Use structured logs with timestamps, severity, and request or correlation identifiers. Avoid logging passwords, tokens, personal data, or full confidential payloads. Metrics describe rates and resource use; traces show how a request moves through components. Health checks should distinguish process health from dependency readiness.

## API design
Use stable resource names, consistent error structures, explicit validation, predictable pagination, and documented status codes. Version public contracts when breaking changes are needed. Make write operations idempotent where possible. Set request size and timeout limits.

## Database transactions
Use transactions for operations that must succeed or fail together. Keep transactions short, enforce constraints in the database, and choose isolation appropriate to the consistency requirement. Plan indexes around actual query patterns and verify with query plans.
