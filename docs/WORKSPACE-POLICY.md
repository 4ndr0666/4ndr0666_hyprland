# Workspace placement without fixed monitor assignments

The selected policy is free workspace placement on both the desktop and Pi.
Display geometry remains a separate concern in `monitors.lua`; this change does
not move windows, rearrange displays, change resolution or edit monitor profiles.

The supplied desktop configuration declares ten placement rules in `workspaces.lua`
and repeats ten in `UserConfigs/WorkSpaceRules.lua`. Both modules are loaded,
global first and user overrides second. The cleanup removes those placement-only
calls, their monitor-specific `default` flags and now-unused monitor variables.
It retains the global scratchpad gaps (outer30, inner10) and user outer-gap90
override, so their effective outer90/inner10 spacing is preserved. Canonical Pi
modules already contain no active placement rules and are left byte-identical.
Fresh-install examples no longer suggest fixed assignments.

`scripts/build_workspace_unpin_update.py` constructs one self-contained update
for `theworkpc` and `gup-pi4`. The author-side builder reads actual pinned Git blobs
and literal captured fixtures. Its deliberately narrow rewriter handles the
reviewed placement-only statements; unsupported syntax or additional behavior
requires review. The receiver does not parse, transform or execute arbitrary Lua:
it accepts exact before/after SHA256 variants and a reviewed loader identity.

The embedded shared receiver selects its preconditions under the stable update
lock. It checks target/user ownership, file type, parent links, hardlinks and
actual identities, stages atomic file writes, records intent and retains backups.
Unknown edits/loaders/hosts stop before active-file changes. Normal application
requires Python only; there are no package or optional media-tool dependencies,
and the package-install flag is unavailable. It neither reloads the compositor
nor starts a new session. The separate operator command makes any reload explicit.

A currently unpinned machine reports `ALREADY_UNPINNED` without replacing its
files or creating another transaction. Applied changes print private installation
evidence and the exact guarded rollback command. Rollback restores original bytes
and modes only if every destination and backup still matches; later edits cause
preservation and refusal. Old transactions remain. Package and OS state are outside
recovery; power loss and unrelated concurrent writers are not universally atomic.

Both source and native behavior have distinct acceptance. Actual Lua tests compare
all declared rules before/after, including effective scratchpad spacing. Desktop
and Pi receiver fixtures cover apply, no-op, repeat, unknown edits, wrong target,
symlinks, write failure, recovery and disabled package operations. Actual compositor
reload/configerrors and free placement on each receiving machine remain native
checks until observed. No full migration or privileged-backend certification is
implied by a passing policy update.
