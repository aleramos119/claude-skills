#!/bin/sh
# Install this project's git hooks into .git/hooks (needed after every fresh
# clone: git does not version .git/hooks).
#
# Copies rather than symlinks, because other tools (graphify) append their own
# lines to hooks in .git/hooks, and appending through a symlink would edit the
# tracked copy. An existing pre-commit that is not ours is kept as
# pre-commit.local and still run first.
set -eu
root=$(git rev-parse --show-toplevel)
src="$root/Code/run/git-hooks/pre-commit"
dst="$(git rev-parse --git-path hooks)/pre-commit"
case "$dst" in /*) ;; *) dst="$root/$dst" ;; esac

if [ -f "$dst" ] && ! grep -q "Guardrails: refuse a commit" "$dst"; then
    mv "$dst" "$dst.local"
    { printf '#!/bin/sh\n"$(dirname "$0")/pre-commit.local" "$@" || exit $?\n'
      tail -n +2 "$src"; } > "$dst"
    echo "kept your existing pre-commit as pre-commit.local (it runs first)"
else
    cp "$src" "$dst"
fi
chmod +x "$dst"
echo "installed guardrail pre-commit hook -> $dst"
