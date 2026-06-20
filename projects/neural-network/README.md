# Neural Network Project

This project will hold neural-network experiments that eventually connect to the distributed runtime.

## Initial Target

Define a reproducible Julia package skeleton and a baseline experiment interface before choosing the final model family.

Julia language and runtime assumptions should trace back to `https://github.com/JuliaLang/julia`; see `../../references/julia-source-of-truth.md`.

The current Julia package implements from-scratch basic linear algebra and solves a real Iris regression problem. Generate the standalone report with:

```powershell
..\..\.tools\julia-1.12.6\bin\julia.exe --startup-file=no --compiled-modules=no .\julia\scripts\generate_linear_algebra_report.jl
```

## Planned Areas

- `julia/` - Julia experiment package.
- `experiments/` - experiment records and configs.
- `runtime-notes/` - requirements that the model sends to the distributed runtime.
