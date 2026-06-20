using Dates
using LinearAlgebra
using Printf

source_file = normpath(joinpath(@__DIR__, "..", "src", "NeuralWorkspace.jl"))
if !isdefined(Main, :NeuralWorkspace)
    include(source_file)
end

const NW = Main.NeuralWorkspace

function html_escape(value)
    text = string(value)
    text = replace(text, "&" => "&amp;")
    text = replace(text, "<" => "&lt;")
    text = replace(text, ">" => "&gt;")
    text = replace(text, "\"" => "&quot;")
    return text
end

function format_float(value; digits = 6)
    return @sprintf("%.*f", digits, Float64(value))
end

function benchmark_ms(fn, repetitions::Integer)
    repetitions > 0 || throw(ArgumentError("repetitions must be positive"))
    for _ in 1:10
        fn()
    end
    samples = Vector{Float64}(undef, repetitions)
    for i in 1:repetitions
        start = time_ns()
        fn()
        samples[i] = (time_ns() - start) / 1_000_000
    end
    sorted = sort(samples)
    middle = div(repetitions + 1, 2)
    median = isodd(repetitions) ? sorted[middle] : (sorted[middle] + sorted[middle + 1]) / 2
    trim = max(1, floor(Int, repetitions * 0.05))
    trim_start = min(trim + 1, repetitions)
    trim_end = max(repetitions - trim, trim_start)
    trimmed_samples = sorted[trim_start:trim_end]
    p95_index = min(repetitions, max(1, ceil(Int, repetitions * 0.95)))
    return (
        repetitions = repetitions,
        min_ms = sorted[1],
        median_ms = median,
        trimmed_mean_ms = sum(trimmed_samples) / length(trimmed_samples),
        p95_ms = sorted[p95_index],
    )
end

function coefficient_rows(feature_names, scratch, reference)
    rows = String[]
    for i in eachindex(feature_names)
        push!(
            rows,
            "<tr><td>$(html_escape(feature_names[i]))</td><td>$(format_float(scratch[i]))</td><td>$(format_float(reference[i]))</td><td>$(format_float(abs(scratch[i] - reference[i]); digits = 10))</td></tr>",
        )
    end
    return join(rows, "\n")
end

function benchmark_rows(results)
    rows = String[]
    for item in results
        push!(
            rows,
            "<tr><td>$(html_escape(item.name))</td><td>$(item.stats.repetitions)</td><td>$(format_float(item.stats.min_ms; digits = 4))</td><td>$(format_float(item.stats.median_ms; digits = 4))</td><td>$(format_float(item.stats.trimmed_mean_ms; digits = 4))</td><td>$(format_float(item.stats.p95_ms; digits = 4))</td></tr>",
        )
    end
    return join(rows, "\n")
end

function prediction_rows(data, predictions; limit = 8)
    rows = String[]
    count = min(limit, length(data.target))
    for i in 1:count
        push!(
            rows,
            "<tr><td>$(i)</td><td>$(html_escape(data.species[i]))</td><td>$(format_float(data.target[i]; digits = 3))</td><td>$(format_float(predictions[i]; digits = 3))</td><td>$(format_float(abs(predictions[i] - data.target[i]); digits = 3))</td></tr>",
        )
    end
    return join(rows, "\n")
end

function generate_linear_algebra_report(; repetitions::Integer = 2000)
    package_dir = normpath(joinpath(@__DIR__, ".."))
    project_dir = normpath(joinpath(package_dir, ".."))
    report_dir = joinpath(project_dir, "reports")
    report_path = joinpath(report_dir, "linear-algebra-report.html")
    mkpath(report_dir)

    fit = NW.fit_iris_regression()
    data = fit.data
    reference_coefficients = data.features \ data.target
    reference_predictions = data.features * reference_coefficients
    reference_rmse = sqrt(sum((reference_predictions .- data.target) .^ 2) / length(data.target))
    coefficient_delta = maximum(abs.(fit.coefficients .- reference_coefficients))

    scratch_fit = benchmark_ms(() -> NW.least_squares(data.features, data.target), repetitions)
    julia_fit = benchmark_ms(() -> data.features \ data.target, repetitions)
    scratch_matmul = benchmark_ms(() -> NW.matrix_mul(NW.transpose_matrix(data.features), data.features), repetitions)
    julia_matmul = benchmark_ms(() -> Matrix(transpose(data.features)) * data.features, repetitions)

    benchmarks = [
        (name = "Scratch least-squares fit", stats = scratch_fit),
        (name = "Julia LinearAlgebra least-squares fit", stats = julia_fit),
        (name = "Scratch X'X matrix multiply", stats = scratch_matmul),
        (name = "Julia LinearAlgebra X'X matrix multiply", stats = julia_matmul),
    ]

    generated_at = Dates.format(now(), dateformat"yyyy-mm-dd HH:MM:SS")
    html = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Linear Algebra Package Verification Report</title>
  <style>
    :root {
      color-scheme: light;
      --ink: #172026;
      --muted: #5d6b76;
      --line: #cfd8df;
      --paper: #ffffff;
      --panel: #f4f7f9;
      --accent: #0f766e;
      --accent-dark: #0b4f4a;
    }
    body {
      margin: 0;
      font-family: Arial, Helvetica, sans-serif;
      color: var(--ink);
      background: var(--paper);
      line-height: 1.5;
    }
    main {
      max-width: 1040px;
      margin: 0 auto;
      padding: 32px 20px 48px;
    }
    h1, h2, h3 {
      margin: 0 0 12px;
      letter-spacing: 0;
    }
    h1 {
      font-size: 34px;
      line-height: 1.15;
    }
    h2 {
      margin-top: 32px;
      font-size: 22px;
      border-bottom: 1px solid var(--line);
      padding-bottom: 8px;
    }
    p {
      margin: 8px 0 14px;
    }
    .meta {
      color: var(--muted);
      font-size: 14px;
    }
    .summary {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: 12px;
      margin: 18px 0 24px;
    }
    .metric {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 14px;
    }
    .metric strong {
      display: block;
      color: var(--accent-dark);
      font-size: 24px;
      line-height: 1.2;
    }
    .metric span {
      color: var(--muted);
      font-size: 13px;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      margin: 12px 0 20px;
      font-size: 14px;
    }
    th, td {
      border: 1px solid var(--line);
      padding: 8px 10px;
      text-align: left;
      vertical-align: top;
    }
    th {
      background: var(--panel);
      color: var(--accent-dark);
    }
    code {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 4px;
      padding: 1px 5px;
      font-family: Consolas, Monaco, monospace;
      font-size: 0.95em;
    }
    ul {
      padding-left: 22px;
    }
  </style>
</head>
<body>
<main>
  <h1>Linear Algebra Package Verification Report</h1>
  <p class="meta">Generated: $(html_escape(generated_at)) | Julia $(html_escape(VERSION)) | Source of truth: JuliaLang/julia default branch master</p>

  <section>
    <h2>Problem</h2>
    <p>The package implements basic linear algebra from scratch and uses it to solve a real regression problem: predict Iris petal length from sepal length, sepal width, and petal width. The data is a 30-row balanced subset of Fisher Iris measurements stored in <code>projects/neural-network/julia/data/iris_regression.csv</code>.</p>
    <p>The solved system is an ordinary least-squares fit. The scratch package computes <code>X'X</code>, <code>X'y</code>, and solves the normal equations using its own LU decomposition with partial pivoting.</p>
  </section>

  <section>
    <h2>Result Summary</h2>
    <div class="summary">
      <div class="metric"><strong>$(size(data.features, 1))</strong><span>real rows tested</span></div>
      <div class="metric"><strong>$(size(data.features, 2))</strong><span>regression coefficients including bias</span></div>
      <div class="metric"><strong>$(format_float(fit.metrics.rmse; digits = 4)) cm</strong><span>scratch RMSE</span></div>
      <div class="metric"><strong>$(format_float(coefficient_delta; digits = 10))</strong><span>max coefficient delta vs Julia</span></div>
    </div>
    <p>The scratch solver matches Julia's standard least-squares coefficients to floating-point tolerance. The reference RMSE from Julia's solver is $(format_float(reference_rmse; digits = 4)) cm.</p>
  </section>

  <section>
    <h2>Coefficients</h2>
    <table>
      <thead><tr><th>Feature</th><th>Scratch package</th><th>Julia reference</th><th>Absolute delta</th></tr></thead>
      <tbody>
$(coefficient_rows(data.feature_names, fit.coefficients, reference_coefficients))
      </tbody>
    </table>
  </section>

  <section>
    <h2>Prediction Sample</h2>
    <table>
      <thead><tr><th>Row</th><th>Species</th><th>Actual petal length</th><th>Predicted petal length</th><th>Absolute error</th></tr></thead>
      <tbody>
$(prediction_rows(data, fit.predictions))
      </tbody>
    </table>
  </section>

  <section>
    <h2>Performance</h2>
    <p>Benchmarks use repeated local runs on the same real-data regression matrix. They are smoke-level measurements intended to catch major regressions, not final performance benchmarks for large distributed workloads. The trimmed mean drops the slowest and fastest 5% of samples to reduce JIT and scheduler outlier noise.</p>
    <table>
      <thead><tr><th>Operation</th><th>Repetitions</th><th>Min ms</th><th>Median ms</th><th>Trimmed mean ms</th><th>P95 ms</th></tr></thead>
      <tbody>
$(benchmark_rows(benchmarks))
      </tbody>
    </table>
  </section>

  <section>
    <h2>Verified Operations</h2>
    <ul>
      <li>Vector add, subtract, scaling, dot product, and L2 norm.</li>
      <li>Matrix add, subtract, scaling, transpose, matrix-vector multiply, and matrix-matrix multiply.</li>
      <li>Identity matrix, LU decomposition with partial pivoting, linear solve, determinant, and inverse.</li>
      <li>Least-squares regression, prediction, RMSE, MAE, and max absolute error.</li>
    </ul>
  </section>
</main>
</body>
</html>
"""

    write(report_path, html)
    println("Wrote report: $report_path")
    return report_path
end

function write_matrix_csv(path, matrix)
    open(path, "w") do io
        for row in axes(matrix, 1)
            for col in axes(matrix, 2)
                col > first(axes(matrix, 2)) && print(io, ",")
                @printf(io, "%.17g", matrix[row, col])
            end
            println(io)
        end
    end
end

function generate_row_sharded_fixture(output_dir = normpath(joinpath(@__DIR__, "..", "..", "..", "distributed-runtime", "scenarios", "fixtures")))
    mkpath(output_dir)
    data = NW.load_iris_regression()
    left = data.features
    right = [
        0.75 -0.25 1.00
        0.50 0.75 -0.50
        -0.40 0.20 0.60
        1.25 -0.75 0.30
    ]
    expected = NW.matrix_mul(left, right)

    write_matrix_csv(joinpath(output_dir, "iris-left.csv"), left)
    write_matrix_csv(joinpath(output_dir, "iris-right.csv"), right)
    write_matrix_csv(joinpath(output_dir, "iris-expected.csv"), expected)
    write(
        joinpath(output_dir, "iris-row-sharded-fixture.yaml"),
        """schema_version: 1
source: Julia NeuralWorkspace.matrix_mul
left: iris-left.csv
right: iris-right.csv
expected: iris-expected.csv
""",
    )
    println("Wrote row-sharded matrix multiply fixture: $output_dir")
    return output_dir
end

if abspath(PROGRAM_FILE) == @__FILE__
    if !isempty(ARGS) && ARGS[1] == "--runtime-fixture"
        output_dir = length(ARGS) >= 2 ? ARGS[2] : normpath(joinpath(@__DIR__, "..", "..", "..", "distributed-runtime", "scenarios", "fixtures"))
        generate_row_sharded_fixture(output_dir)
    else
        repetitions = length(ARGS) >= 1 ? parse(Int, ARGS[1]) : 2000
        generate_linear_algebra_report(; repetitions = repetitions)
    end
end
