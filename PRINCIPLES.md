# Azazel Labs product principles

These principles govern the quality and feel of every Azazel Labs product. Follow them in new
work and in changes to existing work, whether a person or an AI agent is doing it. When a
change has to break one, say why in the change itself.

Each principle has a short statement, the reason it exists, and examples. Add new principles
at the end with the next number, and keep each one short.

## 1. Interfaces stay responsive and explain themselves

A user interface should always respond, even when it can't accept input right now. When
something is prevented, tell the user why. When something is busy, tell the user what it is
doing.

**Why:** A control that silently ignores a click, or a screen that freezes without a word,
looks broken. The user can't tell whether to wait, retry, or change something. A short reason
turns a dead end into a next step, and keeps their trust while the work happens.

**Do**

- Explain a disabled control where the user will see it, such as a tooltip or a hint beside it:
  "Save is unavailable until the name field is filled in."
- Name the work in a busy state, and show progress when you can measure it: "Compiling
  shaders (12 of 40)" rather than a bare spinner.
- Keep the interface itself alive during long work: windows still move, redraw and cancel,
  and heavy work runs off the UI thread.
- When an action is blocked by something outside the app, say what it is waiting on:
  "Waiting for the device to reconnect."

**Don't**

- Grey out a button with no hint of what would enable it.
- Show an endless spinner or "Loading..." with no indication of what is loading.
- Accept a click, keypress or command and do nothing visible.
- Block the UI thread so the window stops painting or reports "Not responding".

## 2. Releasing and managing repos

Every repo works on `main`, keeps its version in one place, and releases by raising that
version. The model is Hoard's setup.

**Why:** When releasing is just pushing a new version number, it's cheap and impossible to get
half right. Nobody hand-builds artifacts or writes release notes, and every release is a
commit that passed CI.

**How**

- **One branch.** Work lands on `main` in small commits. No long-lived branches and no
  release branches. CI (format, lint as errors, tests, project checks such as spelling) runs
  on every push.
- **One version.** The version lives only in `Cargo.toml` (`[workspace.package]` in a
  workspace). Nothing else repeats it. Raise it with the repo's bump command (`cargo xtask
  bump patch|minor|major|X.Y.Z` in Hoard), which also updates `Cargo.lock`.
- **Releasing is pushing the bump.** When CI passes on `main` and the version has no `vX.Y.Z`
  tag yet, `auto-release` tags that commit and publishes whatever the repo ships: a GitHub
  release with binaries and checksums, crates on crates.io, container images on
  ghcr.io. Red CI means no release; the next green push releases it. Never reuse or move a tag.
- **Between releases**, a green `main` still publishes rolling builds (`:edge` and
  `:sha-<short>` images) that report `X.Y.Z+edge.<sha>`.
- **Commit subjects are the release notes.** They are generated from the commit subjects
  since the last tag, so write each subject as a full sentence a user would understand,
  describing what changed for them. Name the bump commit `Release X.Y.Z: <what's in it>`.
- **Nothing is committed back by CI.** Workflows tag and publish; they never push to `main`.

## 3. Contributions are under your own name

Every commit, pull request, review and comment is credited to the person who made it, alone.
Don't credit AI models, agents or tools: no `Co-Authored-By` trailers for them, no "Generated
with" lines, and no commits whose author or committer is an agent.

**Why:** The person who signs a change answers for it, however it was made. Using AI is part
of how we work, not something each change has to announce.
