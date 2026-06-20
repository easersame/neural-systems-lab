if length(ARGS) != 1
    error("expected workspace root as the only argument")
end

root = abspath(ARGS[1])
project_dir = joinpath(root, "projects", "neural-network")
julia_dir = joinpath(project_dir, "julia")
source_file = joinpath(julia_dir, "src", "NeuralWorkspace.jl")
test_file = joinpath(julia_dir, "test", "runtests.jl")
report_script = joinpath(julia_dir, "scripts", "generate_linear_algebra_report.jl")
report_file = joinpath(project_dir, "reports", "linear-algebra-report.html")
fixture_dir = joinpath(root, "projects", "distributed-runtime", "scenarios", "fixtures")
generated_fixture_dir = joinpath(root, ".tools", "verify-julia-runtime-fixture")

isfile(source_file) || error("missing Julia source file")
isfile(test_file) || error("missing Julia test file")
isfile(report_script) || error("missing Julia report script")

include(test_file)
include(report_script)

report_path = generate_linear_algebra_report(; repetitions = 2000)
abspath(report_path) == abspath(report_file) || error("report generated at unexpected path")
isfile(report_file) || error("HTML report was not generated")

report = read(report_file, String)
occursin("Linear Algebra Package Verification Report", report) || error("report title missing")
occursin("Fisher Iris", report) || error("real-data source missing from report")
occursin("Performance", report) || error("performance section missing from report")
occursin("Scratch least-squares fit", report) || error("scratch benchmark missing from report")

generate_row_sharded_fixture(generated_fixture_dir)
for filename in ("iris-left.csv", "iris-right.csv", "iris-expected.csv", "iris-row-sharded-fixture.yaml")
    committed = joinpath(fixture_dir, filename)
    generated = joinpath(generated_fixture_dir, filename)
    isfile(committed) || error("committed runtime fixture is missing: $filename")
    isfile(generated) || error("generated runtime fixture is missing: $filename")
    read(committed) == read(generated) || error("runtime fixture is stale: $filename")
end

println("Julia linear algebra smoke passed")
