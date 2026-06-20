# Julia Source Of Truth

Canonical repository: https://github.com/JuliaLang/julia
Recorded repository name: JuliaLang/julia
Recorded default branch: master

Use this repository as the authority for Julia language, runtime, standard-library, package-manager, test-runner, embedding, and build behavior in this workspace.

## Decision Rule

1. For behavior tied to the installed Julia version, prefer the matching release tag in `JuliaLang/julia`.
2. For forward-looking design where no version is pinned, use the repository default branch recorded above.
3. If examples, memory, or secondary docs conflict with source code or tests in `JuliaLang/julia`, treat the repository source and tests as authoritative.
4. For third-party packages outside Julia's standard library, use the package's own repository as the authority for that package.

## Workspace Use

- Check this source before making version-sensitive Julia choices.
- Record the Julia version or repository ref when a decision depends on runtime behavior.
- Keep local setup scripts practical; portable binaries may come from official Julia downloads, but language and runtime assumptions should trace back to this repository.
