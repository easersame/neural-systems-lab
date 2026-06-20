# Experiment 0002: Linear Algebra Baseline

## Goal

Build and verify a small Julia package that implements basic linear algebra from scratch, then use it to solve a real-data regression problem.

## Dataset

- Source: Fisher Iris measurements, balanced 30-row subset.
- File: `projects/neural-network/julia/data/iris_regression.csv`
- Inputs: bias, sepal length, sepal width, petal width.
- Target: petal length.

## Method

The package computes ordinary least squares using scratch matrix transpose, matrix multiplication, matrix-vector multiplication, and an LU-based linear solver with partial pivoting.

## Metrics

- Correctness: compare vectors, matrices, solves, determinant, inverse, and least-squares coefficients against Julia `LinearAlgebra`.
- Prediction quality: RMSE, MAE, and max absolute error on the Iris subset.
- Performance: repeated timings for scratch least squares, Julia reference least squares, scratch `X'X`, and Julia reference `X'X`.

## Output

- Tests: `projects/neural-network/julia/test/runtests.jl`
- Report: `projects/neural-network/reports/linear-algebra-report.html`

## Next Decision

Use this verified package as a baseline for future neural-network tensor operations and distributed-runtime task contracts.
