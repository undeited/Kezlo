# Compilers, Interpreters, and Programming Language Tools

## Compilation pipeline
A compiler commonly performs lexical analysis (characters to tokens), parsing (tokens to syntax structure), semantic analysis (types and name resolution), intermediate representation construction, optimization, and code generation. Real systems may combine or reorder phases.

## Lexing and parsing
A lexer recognizes tokens such as identifiers, numbers, operators, and keywords. A parser checks whether tokens follow a grammar and builds an abstract syntax tree (AST). Syntax errors are different from semantic errors such as using an undefined name or incompatible type.

## Interpreters
An interpreter evaluates program instructions directly or through an intermediate representation. Some runtimes use bytecode interpreters and just-in-time compilation. Interpreted and compiled are not mutually exclusive implementation categories.

## Static and dynamic typing
Static type checking occurs before execution in languages such as Rust or TypeScript's compile-time checker. Dynamic typing checks operations at runtime in languages such as Python and JavaScript. Both approaches can support reliable software; runtime validation remains important at external input boundaries.

## Build systems
Build systems determine dependencies and the steps needed to produce artifacts. Incremental builds avoid repeating work when inputs have not changed. Reproducible builds aim to produce the same output from the same declared inputs and environment.

## Diagnostics
Compiler warnings often reveal suspicious conversions, unused values, unreachable branches, or likely bugs. Enable useful warnings and treat warnings seriously. Format code consistently and keep build/test commands documented.
