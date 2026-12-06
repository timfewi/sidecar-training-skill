set shell := ["bash", ".just-shell"]
set positional-arguments

# Show available recipes.
default:
    @just --list

# Refresh the local Tabula table and open it in a browser.
tabula-view:
    @tabula view . --open

# Install Git hooks after reviewing existing configuration.
hooks:
    @python3 .husky-setup.py

# Run declared fast checks; accepts project-check options such as --json.
lint *args:
    @project-check fast "$@"

# Run the declared full gate; accepts project-check options such as --json.
verify *args:
    @project-check full "$@"

# Format supported repository files using pinned tools.
fmt:
    @python3 .project-format.py write python

# Check formatting without changing files.
fmt-check:
    @python3 .project-format.py check python

# Alias for the declared fast gate.
check *args:
    @project-check fast "$@"

# Configure this recipe with the project's actual start command.
start *args:
    @printf '%s\n' 'blocked: configure just start with the actual project command.' >&2; exit 2

# Configure this recipe with the project's actual test command.
test *args:
    @printf '%s\n' 'blocked: configure just test with the actual project command.' >&2; exit 2

# Configure this recipe with the project's actual build command.
build *args:
    @printf '%s\n' 'blocked: configure just build with the actual project command.' >&2; exit 2
