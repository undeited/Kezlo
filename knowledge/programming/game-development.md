# Game Development Fundamentals

## Game loop
A game loop processes input, updates simulation state, and renders a frame. Keep simulation logic separate from rendering. Use a fixed or carefully managed timestep for physics so behavior does not depend unpredictably on frame rate.

## Coordinate systems
A 2D scene often uses x/y coordinates; a 3D scene uses x/y/z. Understand local, parent, world, camera, and screen coordinate spaces. Transformations include translation, rotation, and scale. Coordinate conventions differ across engines.

## Game objects and components
Entities represent objects in the world. Components hold capabilities or data, such as transform, renderer, physics body, or audio source. An entity-component-system architecture separates identity, data, and behavior and can support large simulations.

## Physics and collision
Collision detection determines whether shapes overlap; collision response changes velocities or positions according to physical rules. Use appropriate collision layers and broad-phase filtering to avoid testing every pair. Built-in physics engines handle many difficult numerical details.

## Assets and performance
Use appropriate texture sizes, compression, level of detail, batching, and asset streaming. Profile CPU, GPU, memory, and frame-time spikes. Avoid loading large assets synchronously during gameplay.

## Game design
Define the core loop, player goals, feedback, challenge curve, and accessibility options. Playtest with people representative of the intended audience. Distinguish bugs from design problems and measure whether a change improves the experience.

## Save data
Version save formats and validate loaded data. Use atomic file replacement or transactions to reduce corruption risk. Handle missing or outdated saves gracefully.
