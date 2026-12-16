# Ruby, PHP, and Shell Scripting

## Ruby
Ruby is a dynamic, object-oriented language with blocks, modules, mixins, and expressive collections. Use `Enumerable` for collection transformations, keep methods focused, and write tests with Minitest or RSpec. Bundler manages dependencies.
```ruby
def unique_names(names)
  names.map(&:strip).reject(&:empty?).uniq
end
```

## PHP
PHP is widely used for server-side web development. Use modern PHP versions, Composer for dependency management, namespaces, type declarations, exceptions, and prepared database statements. Escape output for its HTML context. Use a framework when its conventions reduce maintenance work.
```php
<?php
declare(strict_types=1);

function greeting(string $name): string {
    return 'Hello, ' . trim($name) . '!';
}
```

## Shell scripting
Shell scripts automate command-line workflows. Quote variables (`"$name"`), check command failures, use safe temporary directories, and avoid `eval`. In Bash, `set -euo pipefail` can help surface errors but has edge cases; understand its behavior in the script. Use `printf` instead of relying on ambiguous `echo` behavior.
```bash
#!/usr/bin/env bash
set -euo pipefail

input_file="${1:?Usage: script.sh INPUT_FILE}"
if [[ ! -f "$input_file" ]]; then
  printf 'File not found: %s\n' "$input_file" >&2
  exit 1
fi
wc -l -- "$input_file"
```

## PowerShell
PowerShell works with structured .NET objects through pipelines, not only text streams. Use named parameters, `-ErrorAction Stop` where terminating behavior is needed, and `try/catch/finally` for cleanup. Avoid constructing commands from untrusted input.

## General advice
Know the target shell and runtime version. Test on the operating systems you support. Handle paths with spaces, non-ASCII names, missing files, permissions, and command failures. Do not run destructive commands without checking the target path.
