using Test
using LinearAlgebra

source_file = normpath(joinpath(@__DIR__, "..", "src", "NeuralWorkspace.jl"))
if !isdefined(Main, :NeuralWorkspace)
    include(source_file)
end

const NW = Main.NeuralWorkspace

@testset "Experiment plan" begin
    plan = NW.experiment_plan()
    @test plan.status == "linear-algebra-baseline"
    @test occursin("tensor", plan.runtime_contract)
    @test occursin("linear algebra", plan.runtime_contract)
end

@testset "Vector operations" begin
    a = [5.1, 3.5, 1.4, 0.2]
    b = [7.0, 3.2, 4.7, 1.4]

    @test NW.vector_add(a, b) == a + b
    @test NW.vector_sub(b, a) == b - a
    @test NW.scale_vector(2.5, a) == 2.5 .* a
    @test isapprox(NW.dot_product(a, b), dot(a, b); atol = 1e-12)
    @test isapprox(NW.l2_norm(a), norm(a); atol = 1e-12)
    @test_throws DimensionMismatch NW.vector_add([1.0, 2.0], [1.0])
end

@testset "Matrix operations" begin
    A = [
        5.1 3.5 0.2
        7.0 3.2 1.4
        6.3 3.3 2.5
    ]
    B = [
        1.0 2.0
        3.0 4.0
        5.0 6.0
    ]
    C = [
        0.5 1.5 2.5
        2.0 3.0 4.0
        5.0 6.0 7.0
    ]

    @test NW.matrix_add(A, C) == A + C
    @test NW.matrix_sub(A, C) == A - C
    @test NW.scale_matrix(0.5, A) == 0.5 .* A
    @test NW.transpose_matrix(A) == Matrix(transpose(A))
    @test isapprox(NW.matrix_vector_mul(A, [1.0, 2.0, 3.0]), A * [1.0, 2.0, 3.0]; atol = 1e-12)
    @test isapprox(NW.matrix_mul(A, B), A * B; atol = 1e-12)
    @test NW.identity_matrix(3) == Matrix{Float64}(I, 3, 3)
    @test_throws DimensionMismatch NW.matrix_mul(B, A)
end

@testset "Linear solves" begin
    A = [
        4.0 2.0 0.5
        1.0 5.0 1.5
        2.0 1.0 3.5
    ]
    b = [7.0, 8.0, 9.0]

    x = NW.solve_linear_system(A, b)
    @test isapprox(x, A \ b; atol = 1e-10)
    @test isapprox(NW.matrix_vector_mul(A, x), b; atol = 1e-10)
    @test isapprox(NW.determinant(A), det(A); atol = 1e-10)
    @test isapprox(NW.inverse_matrix(A), inv(A); atol = 1e-10)
    @test_throws ArgumentError NW.solve_linear_system([1.0 2.0; 2.0 4.0], [1.0, 2.0])
end

@testset "Real Iris regression data" begin
    data = NW.load_iris_regression()
    @test size(data.features) == (30, 4)
    @test length(data.target) == 30
    @test Set(data.species) == Set(["setosa", "versicolor", "virginica"])

    fit = NW.fit_iris_regression()
    reference_coefficients = data.features \ data.target
    @test isapprox(fit.coefficients, reference_coefficients; rtol = 1e-8, atol = 1e-8)

    reference_predictions = data.features * reference_coefficients
    @test isapprox(fit.predictions, reference_predictions; rtol = 1e-8, atol = 1e-8)
    @test fit.metrics.rmse < 0.22
    @test fit.metrics.mae < 0.18
    @test fit.metrics.max_abs_error < 0.45
end
