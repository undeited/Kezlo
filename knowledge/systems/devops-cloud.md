# DevOps, Deployment, and Cloud Fundamentals

## Build and deployment pipeline
A typical pipeline checks out source, installs locked dependencies, runs formatting and static analysis, executes tests, builds an artifact, scans it, and deploys it to a controlled environment. Promote the same artifact between environments where possible.

## Containers
A container packages an application and its dependencies into an isolated process environment. Images are built from layered instructions. Keep images small, use non-root users, avoid baking secrets into layers, pin base images, and use health checks. Containers are not a complete security boundary by themselves.

## Environment configuration
Separate development, test, and production configuration. Supply secrets at runtime. Validate required settings during startup. Never commit live credentials to source control or include them in downloadable project archives.

## Reliability
Use health and readiness checks, graceful shutdown, resource limits, backups, restore tests, logs, metrics, and alerts. Define recovery objectives. A backup is not proven until a restore has been tested.

## Scaling
Vertical scaling increases resources on one machine. Horizontal scaling adds instances. Stateless services are easier to scale horizontally. Shared state should be externalized carefully. Caches improve latency but add invalidation and consistency concerns.

## Networking
Understand DNS, TCP, TLS, HTTP, ports, firewalls, reverse proxies, load balancers, and private networks. Restrict inbound and outbound access to what the application needs.

## Deployment safety
Use health checks and rollback plans. Apply database migrations in a backward-compatible sequence when possible. Roll out gradually for high-impact changes. Monitor error rates, latency, and resource use after deployment.

## Automation
Use scripts to make repeatable operations explicit. Scripts should validate inputs, fail on errors, avoid leaking secrets, and be safe to rerun where possible. Document destructive actions and require explicit confirmation for irreversible operations.
