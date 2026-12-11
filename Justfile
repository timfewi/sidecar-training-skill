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

# Show assistant commands or run a local workflow.
start *args:
    @python3 -B sidecar-training/scripts/assistant.py "$@"

# Discover the standard library tests.
test:
    @python3 -B -m unittest discover -s sidecar-training/scripts -v

# Build both pinned microVM images without copying the checkout.
build:
    @nix build --no-link --print-out-paths -f sidecar-training/vm
    @nix build --no-link --print-out-paths -f sidecar-training/vm --arg ml true
