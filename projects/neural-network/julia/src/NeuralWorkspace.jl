module NeuralWorkspace

export DEFAULT_IRIS_DATASET,
    experiment_plan,
    vector_add,
    vector_sub,
    scale_vector,
    dot_product,
    l2_norm,
    matrix_add,
    matrix_sub,
    scale_matrix,
    transpose_matrix,
    matrix_vector_mul,
    matrix_mul,
    identity_matrix,
    lu_decompose,
    solve_linear_system,
    determinant,
    inverse_matrix,
    augment_bias,
    least_squares,
    predict,
    rmse,
    mae,
    max_abs_error,
    load_iris_regression,
    fit_iris_regression

const DEFAULT_IRIS_DATASET = normpath(joinpath(@__DIR__, "..", "data", "iris_regression.csv"))

function _require_same_length(a, b, name_a, name_b)
    length(a) == length(b) || throw(DimensionMismatch("$name_a and $name_b must have the same length"))
end

function _require_same_size(A, B, name_a, name_b)
    size(A) == size(B) || throw(DimensionMismatch("$name_a and $name_b must have the same size"))
end

function _require_square(A, name)
    rows, cols = size(A)
    rows == cols || throw(DimensionMismatch("$name must be square"))
end

function _copy_float_matrix(A::AbstractMatrix{<:Real})
    rows, cols = size(A)
    out = Matrix{Float64}(undef, rows, cols)
    @inbounds for i in 1:rows
        for j in 1:cols
            out[i, j] = Float64(A[i, j])
        end
    end
    return out
end

function vector_add(a::AbstractVector{<:Real}, b::AbstractVector{<:Real})
    _require_same_length(a, b, "a", "b")
    out = Vector{Float64}(undef, length(a))
    @inbounds for i in eachindex(a, b)
        out[i] = Float64(a[i]) + Float64(b[i])
    end
    return out
end

function vector_sub(a::AbstractVector{<:Real}, b::AbstractVector{<:Real})
    _require_same_length(a, b, "a", "b")
    out = Vector{Float64}(undef, length(a))
    @inbounds for i in eachindex(a, b)
        out[i] = Float64(a[i]) - Float64(b[i])
    end
    return out
end

function scale_vector(alpha::Real, a::AbstractVector{<:Real})
    out = Vector{Float64}(undef, length(a))
    scale = Float64(alpha)
    @inbounds for i in eachindex(a)
        out[i] = scale * Float64(a[i])
    end
    return out
end

function dot_product(a::AbstractVector{<:Real}, b::AbstractVector{<:Real})
    _require_same_length(a, b, "a", "b")
    total = 0.0
    @inbounds for i in eachindex(a, b)
        total += Float64(a[i]) * Float64(b[i])
    end
    return total
end

function l2_norm(a::AbstractVector{<:Real})
    return sqrt(dot_product(a, a))
end

function matrix_add(A::AbstractMatrix{<:Real}, B::AbstractMatrix{<:Real})
    _require_same_size(A, B, "A", "B")
    rows, cols = size(A)
    out = Matrix{Float64}(undef, rows, cols)
    @inbounds for i in 1:rows
        for j in 1:cols
            out[i, j] = Float64(A[i, j]) + Float64(B[i, j])
        end
    end
    return out
end

function matrix_sub(A::AbstractMatrix{<:Real}, B::AbstractMatrix{<:Real})
    _require_same_size(A, B, "A", "B")
    rows, cols = size(A)
    out = Matrix{Float64}(undef, rows, cols)
    @inbounds for i in 1:rows
        for j in 1:cols
            out[i, j] = Float64(A[i, j]) - Float64(B[i, j])
        end
    end
    return out
end

function scale_matrix(alpha::Real, A::AbstractMatrix{<:Real})
    rows, cols = size(A)
    out = Matrix{Float64}(undef, rows, cols)
    scale = Float64(alpha)
    @inbounds for i in 1:rows
        for j in 1:cols
            out[i, j] = scale * Float64(A[i, j])
        end
    end
    return out
end

function transpose_matrix(A::AbstractMatrix{<:Real})
    rows, cols = size(A)
    out = Matrix{Float64}(undef, cols, rows)
    @inbounds for i in 1:rows
        for j in 1:cols
            out[j, i] = Float64(A[i, j])
        end
    end
    return out
end

function matrix_vector_mul(A::AbstractMatrix{<:Real}, x::AbstractVector{<:Real})
    rows, cols = size(A)
    cols == length(x) || throw(DimensionMismatch("A columns must match x length"))
    out = zeros(Float64, rows)
    @inbounds for i in 1:rows
        total = 0.0
        for j in 1:cols
            total += Float64(A[i, j]) * Float64(x[j])
        end
        out[i] = total
    end
    return out
end

function matrix_mul(A::AbstractMatrix{<:Real}, B::AbstractMatrix{<:Real})
    rows_a, cols_a = size(A)
    rows_b, cols_b = size(B)
    cols_a == rows_b || throw(DimensionMismatch("A columns must match B rows"))
    out = zeros(Float64, rows_a, cols_b)
    @inbounds for i in 1:rows_a
        for k in 1:cols_a
            aik = Float64(A[i, k])
            for j in 1:cols_b
                out[i, j] += aik * Float64(B[k, j])
            end
        end
    end
    return out
end

function identity_matrix(n::Integer)
    n > 0 || throw(ArgumentError("n must be positive"))
    out = zeros(Float64, n, n)
    @inbounds for i in 1:n
        out[i, i] = 1.0
    end
    return out
end

function lu_decompose(A::AbstractMatrix{<:Real}; tolerance::Real = 1e-12)
    _require_square(A, "A")
    n = size(A, 1)
    U = _copy_float_matrix(A)
    L = identity_matrix(n)
    permutation = collect(1:n)
    swaps = 0
    tol = Float64(tolerance)

    @inbounds for k in 1:n
        pivot = k
        pivot_abs = abs(U[k, k])
        for i in (k + 1):n
            candidate = abs(U[i, k])
            if candidate > pivot_abs
                pivot = i
                pivot_abs = candidate
            end
        end

        pivot_abs > tol || throw(ArgumentError("matrix is singular to working tolerance"))

        if pivot != k
            for j in 1:n
                U[k, j], U[pivot, j] = U[pivot, j], U[k, j]
            end
            for j in 1:(k - 1)
                L[k, j], L[pivot, j] = L[pivot, j], L[k, j]
            end
            permutation[k], permutation[pivot] = permutation[pivot], permutation[k]
            swaps += 1
        end

        for i in (k + 1):n
            factor = U[i, k] / U[k, k]
            L[i, k] = factor
            U[i, k] = 0.0
            for j in (k + 1):n
                U[i, j] -= factor * U[k, j]
            end
        end
    end

    return (L = L, U = U, permutation = permutation, swaps = swaps)
end

function _forward_substitution(L::AbstractMatrix{<:Real}, b::AbstractVector{<:Real})
    n = length(b)
    y = Vector{Float64}(undef, n)
    @inbounds for i in 1:n
        total = Float64(b[i])
        for j in 1:(i - 1)
            total -= Float64(L[i, j]) * y[j]
        end
        y[i] = total / Float64(L[i, i])
    end
    return y
end

function _backward_substitution(U::AbstractMatrix{<:Real}, y::AbstractVector{<:Real}; tolerance::Real = 1e-12)
    n = length(y)
    x = Vector{Float64}(undef, n)
    tol = Float64(tolerance)
    @inbounds for i in n:-1:1
        total = Float64(y[i])
        for j in (i + 1):n
            total -= Float64(U[i, j]) * x[j]
        end
        pivot = Float64(U[i, i])
        abs(pivot) > tol || throw(ArgumentError("matrix is singular to working tolerance"))
        x[i] = total / pivot
    end
    return x
end

function solve_linear_system(A::AbstractMatrix{<:Real}, b::AbstractVector{<:Real}; tolerance::Real = 1e-12)
    _require_square(A, "A")
    n = size(A, 1)
    length(b) == n || throw(DimensionMismatch("b length must match A rows"))
    factors = lu_decompose(A; tolerance = tolerance)
    permuted_b = Vector{Float64}(undef, n)
    @inbounds for i in 1:n
        permuted_b[i] = Float64(b[factors.permutation[i]])
    end
    y = _forward_substitution(factors.L, permuted_b)
    return _backward_substitution(factors.U, y; tolerance = tolerance)
end

function determinant(A::AbstractMatrix{<:Real}; tolerance::Real = 1e-12)
    factors = lu_decompose(A; tolerance = tolerance)
    sign = isodd(factors.swaps) ? -1.0 : 1.0
    det_value = sign
    @inbounds for i in 1:size(factors.U, 1)
        det_value *= factors.U[i, i]
    end
    return det_value
end

function inverse_matrix(A::AbstractMatrix{<:Real}; tolerance::Real = 1e-12)
    _require_square(A, "A")
    n = size(A, 1)
    out = Matrix{Float64}(undef, n, n)
    @inbounds for col in 1:n
        basis = zeros(Float64, n)
        basis[col] = 1.0
        solved = solve_linear_system(A, basis; tolerance = tolerance)
        for row in 1:n
            out[row, col] = solved[row]
        end
    end
    return out
end

function augment_bias(X::AbstractMatrix{<:Real})
    rows, cols = size(X)
    out = Matrix{Float64}(undef, rows, cols + 1)
    @inbounds for i in 1:rows
        out[i, 1] = 1.0
        for j in 1:cols
            out[i, j + 1] = Float64(X[i, j])
        end
    end
    return out
end

function least_squares(X::AbstractMatrix{<:Real}, y::AbstractVector{<:Real}; tolerance::Real = 1e-12)
    size(X, 1) == length(y) || throw(DimensionMismatch("X rows must match y length"))
    Xt = transpose_matrix(X)
    normal_matrix = matrix_mul(Xt, X)
    normal_vector = matrix_vector_mul(Xt, y)
    return solve_linear_system(normal_matrix, normal_vector; tolerance = tolerance)
end

function predict(X::AbstractMatrix{<:Real}, coefficients::AbstractVector{<:Real})
    return matrix_vector_mul(X, coefficients)
end

function rmse(predicted::AbstractVector{<:Real}, actual::AbstractVector{<:Real})
    _require_same_length(predicted, actual, "predicted", "actual")
    total = 0.0
    @inbounds for i in eachindex(predicted, actual)
        diff = Float64(predicted[i]) - Float64(actual[i])
        total += diff * diff
    end
    return sqrt(total / length(actual))
end

function mae(predicted::AbstractVector{<:Real}, actual::AbstractVector{<:Real})
    _require_same_length(predicted, actual, "predicted", "actual")
    total = 0.0
    @inbounds for i in eachindex(predicted, actual)
        total += abs(Float64(predicted[i]) - Float64(actual[i]))
    end
    return total / length(actual)
end

function max_abs_error(predicted::AbstractVector{<:Real}, actual::AbstractVector{<:Real})
    _require_same_length(predicted, actual, "predicted", "actual")
    largest = 0.0
    @inbounds for i in eachindex(predicted, actual)
        largest = max(largest, abs(Float64(predicted[i]) - Float64(actual[i])))
    end
    return largest
end

function load_iris_regression(path::AbstractString = DEFAULT_IRIS_DATASET)
    isfile(path) || throw(ArgumentError("dataset was not found: $path"))
    lines = readlines(path)
    length(lines) > 1 || throw(ArgumentError("dataset must contain a header and at least one row"))

    rows = length(lines) - 1
    raw = Matrix{Float64}(undef, rows, 4)
    species = Vector{String}(undef, rows)

    for (row_index, line) in enumerate(lines[2:end])
        parts = split(strip(line), ",")
        length(parts) == 5 || throw(ArgumentError("invalid iris row at line $(row_index + 1)"))
        @inbounds for col in 1:4
            raw[row_index, col] = parse(Float64, strip(parts[col]))
        end
        species[row_index] = strip(parts[5])
    end

    features_without_bias = Matrix{Float64}(undef, rows, 3)
    @inbounds for i in 1:rows
        features_without_bias[i, 1] = raw[i, 1]
        features_without_bias[i, 2] = raw[i, 2]
        features_without_bias[i, 3] = raw[i, 4]
    end

    return (
        features = augment_bias(features_without_bias),
        target = raw[:, 3],
        feature_names = ["bias", "sepal_length_cm", "sepal_width_cm", "petal_width_cm"],
        target_name = "petal_length_cm",
        raw = raw,
        species = species,
        source = "Fisher Iris measurements, 30-row balanced subset",
        path = path,
    )
end

function fit_iris_regression(path::AbstractString = DEFAULT_IRIS_DATASET)
    data = load_iris_regression(path)
    coefficients = least_squares(data.features, data.target)
    fitted = predict(data.features, coefficients)
    return (
        data = data,
        coefficients = coefficients,
        predictions = fitted,
        metrics = (
            rmse = rmse(fitted, data.target),
            mae = mae(fitted, data.target),
            max_abs_error = max_abs_error(fitted, data.target),
        ),
    )
end

function experiment_plan()
    return (
        status = "linear-algebra-baseline",
        next_decision = "Use the verified linear algebra package as the baseline for future model and runtime experiments",
        runtime_contract = "task plus tensor reference; linear algebra operations run locally before distributed execution",
    )
end

end
