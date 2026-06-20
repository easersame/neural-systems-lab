param(
    [switch]$NoBuild
)

$ErrorActionPreference = "Continue"

$Root = Split-Path -Parent $PSScriptRoot
$Passes = 0
$Failures = 0
$Skips = 0

function Resolve-WorkspacePython {
    $venvPython = Join-Path $Root ".venv/Scripts/python.exe"
    if (Test-Path -LiteralPath $venvPython) {
        return $venvPython
    }

    $python = Get-Command python -ErrorAction SilentlyContinue
    if ($python) {
        return $python.Source
    }

    return $null
}

function Resolve-WorkspaceCMake {
    $venvCMake = Join-Path $Root ".venv/Scripts/cmake.exe"
    if (Test-Path -LiteralPath $venvCMake) {
        return $venvCMake
    }

    $localCMake = Get-ChildItem -LiteralPath (Join-Path $Root ".tools") -Recurse -File -Filter "cmake.exe" -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($localCMake) {
        return $localCMake.FullName
    }

    $cmake = Get-Command cmake -ErrorAction SilentlyContinue
    if ($cmake) {
        return $cmake.Source
    }

    return $null
}

function Resolve-WorkspaceNinja {
    $venvNinja = Join-Path $Root ".venv/Scripts/ninja.exe"
    if (Test-Path -LiteralPath $venvNinja) {
        return $venvNinja
    }

    $ninja = Get-Command ninja -ErrorAction SilentlyContinue
    if ($ninja) {
        return $ninja.Source
    }

    return $null
}

function Resolve-WorkspaceZigCxx {
    $zigWrapper = Join-Path $Root ".tools/zig-cxx.cmd"
    if (Test-Path -LiteralPath $zigWrapper) {
        return $zigWrapper
    }

    return $null
}

function Resolve-WorkspaceZigAr {
    $zigWrapper = Join-Path $Root ".tools/zig-ar.cmd"
    if (Test-Path -LiteralPath $zigWrapper) {
        return $zigWrapper
    }

    return $null
}

function Resolve-WorkspaceJulia {
    $localJulia = Get-ChildItem -LiteralPath (Join-Path $Root ".tools") -Recurse -File -Filter "julia.exe" -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($localJulia) {
        return $localJulia.FullName
    }

    $julia = Get-Command julia -ErrorAction SilentlyContinue
    if ($julia) {
        return $julia.Source
    }

    return $null
}

function Write-Result {
    param(
        [ValidateSet("PASS", "FAIL", "SKIP")]
        [string]$Status,
        [string]$Name,
        [string]$Detail = ""
    )

    switch ($Status) {
        "PASS" { $script:Passes += 1; $color = "Green" }
        "FAIL" { $script:Failures += 1; $color = "Red" }
        "SKIP" { $script:Skips += 1; $color = "Yellow" }
    }

    $line = "[$Status] $Name"
    if ($Detail) {
        $line = "$line - $Detail"
    }

    Write-Host $line -ForegroundColor $color
}

function Test-RequiredPaths {
    $requiredPaths = @(
        "README.md",
        "LICENSE",
        "CONTRIBUTING.md",
        "SECURITY.md",
        ".gitattributes",
        "workspace.yaml",
        "scripts/verify.ps1",
        "scripts/drt.py",
        "scripts/bootstrap_tools.py",
        "scripts/runtime_catalog.py",
        "scripts/control_plane_runner.py",
        "scripts/control_plane_server.py",
        "scripts/control_plane_doctor.py",
        "scripts/tests/test_drt.py",
        "scripts/tests/test_control_plane.py",
        "scripts/tests/test_control_plane_api.py",
        "scripts/setup-tools.ps1",
        "requirements/bootstrap.in",
        "requirements/bootstrap.txt",
        "drt",
        "drt.cmd",
        "scripts/verify_julia.jl",
        "references/julia-source-of-truth.md",
        "goals/goal-0001-distributed-neural-network.md",
        "goals/goal-0002-cli-web-dashboard.md",
        "workflows/add-goal.md",
        "workflows/develop-distributed-nn-system.md",
        "workflows/develop-runtime-ux.md",
        "workflows/project-cycle.md",
        "agents/orchestrator.md",
        "agents/system-architect.md",
        "agents/cpp-runtime-engineer.md",
        "agents/julia-ml-engineer.md",
        "agents/neural-network-researcher.md",
        "agents/verification-engineer.md",
        "skills/build-distributed-runtime/SKILL.md",
        "skills/build-distributed-runtime/agents/openai.yaml",
        "skills/build-distributed-runtime/references/runtime-architecture.md",
        "skills/build-neural-network/SKILL.md",
        "skills/build-neural-network/agents/openai.yaml",
        "skills/build-neural-network/references/experiment-design.md",
        "projects/distributed-runtime/README.md",
        "projects/distributed-runtime/control_plane/requirements.txt",
        "projects/distributed-runtime/control_plane/requirements.in",
        "projects/distributed-runtime/control_plane/app/config.py",
        "projects/distributed-runtime/control_plane/app/store.py",
        "projects/distributed-runtime/control_plane/app/workspace.py",
        "projects/distributed-runtime/control_plane/app/jobs.py",
        "projects/distributed-runtime/control_plane/app/main.py",
        "projects/distributed-runtime/control_plane/frontend/package.json",
        "projects/distributed-runtime/control_plane/frontend/src/App.tsx",
        "projects/distributed-runtime/control_plane/frontend/src/runtime-state.ts",
        "projects/distributed-runtime/deploy/Caddyfile",
        "projects/distributed-runtime/deploy/drt-control-plane.service",
        "projects/distributed-runtime/deploy/control-plane.env.example",
        "projects/distributed-runtime/deploy/README.md",
        "projects/distributed-runtime/decisions/0001-row-sharded-matrix-multiply.md",
        "projects/distributed-runtime/Dockerfile",
        "projects/distributed-runtime/docker-compose.yml",
        "projects/distributed-runtime/contracts/runtime-contract.md",
        "projects/distributed-runtime/cpp/CMakeLists.txt",
        "projects/distributed-runtime/cpp/include/runtime/runtime.hpp",
        "projects/distributed-runtime/cpp/src/main.cpp",
        "projects/distributed-runtime/cpp/src/runtime.cpp",
        "projects/distributed-runtime/cpp/tests/runtime_tests.cpp",
        "projects/distributed-runtime/cpp/tests/data/invalid-scenario.yaml",
        "projects/distributed-runtime/docker/entrypoint.sh",
        "projects/distributed-runtime/scenarios/iris-row-sharded.yaml",
        "projects/distributed-runtime/scenarios/synthetic-smoke.yaml",
        "projects/distributed-runtime/scenarios/synthetic-scale.yaml",
        "projects/distributed-runtime/scenarios/synthetic-impaired.yaml",
        "projects/distributed-runtime/scenarios/fixtures/iris-left.csv",
        "projects/distributed-runtime/scenarios/fixtures/iris-right.csv",
        "projects/distributed-runtime/scenarios/fixtures/iris-expected.csv",
        "projects/distributed-runtime/scenarios/fixtures/iris-row-sharded-fixture.yaml",
        "projects/neural-network/README.md",
        "projects/neural-network/experiments/0001-baseline.md",
        "projects/neural-network/experiments/0002-linear-algebra-baseline.md",
        "projects/neural-network/julia/data/iris_regression.csv",
        "projects/neural-network/julia/Project.toml",
        "projects/neural-network/julia/scripts/generate_linear_algebra_report.jl",
        "projects/neural-network/julia/src/NeuralWorkspace.jl",
        "projects/neural-network/julia/test/runtests.jl"
    )

    $missing = @()
    foreach ($path in $requiredPaths) {
        if (-not (Test-Path -LiteralPath (Join-Path $Root $path))) {
            $missing += $path
        }
    }

    if ($missing.Count -eq 0) {
        Write-Result "PASS" "Required workspace files" "$($requiredPaths.Count) paths found"
    } else {
        Write-Result "FAIL" "Required workspace files" "Missing: $($missing -join ', ')"
    }
}

function Test-SkillFrontmatter {
    $skillFiles = Get-ChildItem -LiteralPath (Join-Path $Root "skills") -Recurse -Filter "SKILL.md" -File

    if ($skillFiles.Count -eq 0) {
        Write-Result "FAIL" "Skill frontmatter" "No SKILL.md files found"
        return
    }

    $bad = @()
    foreach ($file in $skillFiles) {
        $text = Get-Content -Raw -LiteralPath $file.FullName
        $match = [regex]::Match($text, "(?s)^---\s*\n(?<frontmatter>.*?)\n---")
        if (-not $match.Success) {
            $bad += "$($file.FullName): missing YAML frontmatter"
            continue
        }

        $frontmatter = $match.Groups["frontmatter"].Value
        if ($frontmatter -notmatch "(?m)^name:\s+[a-z0-9-]+$") {
            $bad += "$($file.FullName): invalid or missing name"
        }
        if ($frontmatter -notmatch "(?m)^description:\s+.{40,}$") {
            $bad += "$($file.FullName): invalid or too-short description"
        }
        if ($text -match "\[TODO|TODO:") {
            $bad += "$($file.FullName): contains TODO marker"
        }
    }

    if ($bad.Count -eq 0) {
        Write-Result "PASS" "Skill frontmatter" "$($skillFiles.Count) skills checked"
    } else {
        Write-Result "FAIL" "Skill frontmatter" ($bad -join "; ")
    }
}

function Test-WorkspaceYamlPaths {
    $workspacePath = Join-Path $Root "workspace.yaml"
    if (-not (Test-Path -LiteralPath $workspacePath)) {
        Write-Result "FAIL" "Workspace path references" "workspace.yaml is missing"
        return
    }

    $paths = New-Object System.Collections.Generic.List[string]
    foreach ($line in Get-Content -LiteralPath $workspacePath) {
        if ($line -match "^\s+(goal_file|workflow):\s+(.+?)\s*$") {
            $paths.Add($matches[2].Trim(" `"'"))
            continue
        }

        if ($line -match "^\s+-\s+((projects|skills)/.+?)\s*$") {
            $paths.Add($matches[1].Trim(" `"'"))
            continue
        }

        if ($line -match "^\s+[a-z_]+:\s+(agents/.+?\.md)\s*$") {
            $paths.Add($matches[1].Trim(" `"'"))
        }
    }

    $missing = @()
    foreach ($path in ($paths | Select-Object -Unique)) {
        if (-not (Test-Path -LiteralPath (Join-Path $Root $path))) {
            $missing += $path
        }
    }

    if ($missing.Count -eq 0) {
        Write-Result "PASS" "Workspace path references" "$($paths.Count) references checked"
    } else {
        Write-Result "FAIL" "Workspace path references" "Missing: $($missing -join ', ')"
    }
}

function Test-TodoMarkers {
    $roots = @("skills", "workflows", "agents") | ForEach-Object { Join-Path $Root $_ }
    $files = Get-ChildItem -LiteralPath $roots -Recurse -File
    $matches = $files | Select-String -Pattern "\[TODO|TODO:" -ErrorAction SilentlyContinue

    if ($matches) {
        $locations = $matches | ForEach-Object {
            "$($_.Path):$($_.LineNumber)"
        }
        Write-Result "FAIL" "No unfinished TODO markers" ($locations -join "; ")
    } else {
        Write-Result "PASS" "No unfinished TODO markers" "skills, workflows, and agents checked"
    }
}

function Test-SkillPrompts {
    $checks = @(
        @{
            Path = "skills/build-distributed-runtime/agents/openai.yaml"
            Token = '$build-distributed-runtime'
        },
        @{
            Path = "skills/build-neural-network/agents/openai.yaml"
            Token = '$build-neural-network'
        }
    )

    $bad = @()
    foreach ($check in $checks) {
        $path = Join-Path $Root $check.Path
        if (-not (Test-Path -LiteralPath $path)) {
            $bad += "$($check.Path): missing"
            continue
        }

        $text = Get-Content -Raw -LiteralPath $path
        if ($text -notmatch "default_prompt:" -or -not $text.Contains($check.Token)) {
            $bad += "$($check.Path): default prompt missing $($check.Token)"
        }
    }

    if ($bad.Count -eq 0) {
        Write-Result "PASS" "Skill UI prompts" "default prompts reference skill names"
    } else {
        Write-Result "FAIL" "Skill UI prompts" ($bad -join "; ")
    }
}

function Test-JuliaSourceOfTruth {
    $checks = @(
        @{
            Path = "workspace.yaml"
            Tokens = @(
                "repository: JuliaLang/julia",
                "url: https://github.com/JuliaLang/julia",
                "default_branch: master",
                "reference: references/julia-source-of-truth.md"
            )
        },
        @{
            Path = "references/julia-source-of-truth.md"
            Tokens = @(
                "Canonical repository: https://github.com/JuliaLang/julia",
                "Recorded repository name: JuliaLang/julia",
                "Recorded default branch: master"
            )
        },
        @{
            Path = "agents/julia-ml-engineer.md"
            Tokens = @("https://github.com/JuliaLang/julia")
        },
        @{
            Path = "skills/build-neural-network/SKILL.md"
            Tokens = @("https://github.com/JuliaLang/julia", "../../references/julia-source-of-truth.md")
        },
        @{
            Path = "skills/build-distributed-runtime/SKILL.md"
            Tokens = @("https://github.com/JuliaLang/julia", "../../references/julia-source-of-truth.md")
        }
    )

    $bad = @()
    foreach ($check in $checks) {
        $path = Join-Path $Root $check.Path
        if (-not (Test-Path -LiteralPath $path)) {
            $bad += "$($check.Path): missing"
            continue
        }

        $text = Get-Content -Raw -LiteralPath $path
        foreach ($token in $check.Tokens) {
            if (-not $text.Contains($token)) {
                $bad += "$($check.Path): missing $token"
            }
        }
    }

    if ($bad.Count -eq 0) {
        Write-Result "PASS" "Julia source of truth" "JuliaLang/julia is recorded and referenced"
    } else {
        Write-Result "FAIL" "Julia source of truth" ($bad -join "; ")
    }
}

function Test-OfficialSkillValidation {
    $python = Resolve-WorkspacePython
    if (-not $python) {
        Write-Result "SKIP" "Official skill validation" "python is not on PATH"
        return
    }

    & $python -c "import yaml" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Result "SKIP" "Official skill validation" "PyYAML is not installed for python"
        return
    }

    $workspaceHome = Split-Path -Parent (Split-Path -Parent $Root)
    $validatorCandidates = @()
    if ($env:CODEX_HOME) {
        $validatorCandidates += (Join-Path $env:CODEX_HOME "skills/.system/skill-creator/scripts/quick_validate.py")
    }
    if ($workspaceHome) {
        $validatorCandidates += (Join-Path $workspaceHome ".codex/skills/.system/skill-creator/scripts/quick_validate.py")
    }
    if ($env:USERPROFILE) {
        $validatorCandidates += (Join-Path $env:USERPROFILE ".codex/skills/.system/skill-creator/scripts/quick_validate.py")
    }
    if ($HOME) {
        $validatorCandidates += (Join-Path $HOME ".codex/skills/.system/skill-creator/scripts/quick_validate.py")
    }
    $validatorCandidates = $validatorCandidates | Select-Object -Unique

    $userSkillValidators = Get-ChildItem -Path (Join-Path $env:SystemDrive "Users") -Directory -ErrorAction SilentlyContinue |
        ForEach-Object { Join-Path $_.FullName ".codex/skills/.system/skill-creator/scripts/quick_validate.py" } |
        Where-Object { Test-Path -LiteralPath $_ }
    $validatorCandidates = @($validatorCandidates) + @($userSkillValidators)

    $validator = $validatorCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    if (-not $validator) {
        Write-Result "SKIP" "Official skill validation" "quick_validate.py was not found"
        return
    }

    $skills = @(
        "skills/build-distributed-runtime",
        "skills/build-neural-network"
    )

    foreach ($skill in $skills) {
        & $python $validator (Join-Path $Root $skill)
        if ($LASTEXITCODE -ne 0) {
            Write-Result "FAIL" "Official skill validation" "$skill failed quick_validate.py"
            return
        }
    }

    Write-Result "PASS" "Official skill validation" "$($skills.Count) skills validated"
}

function Test-ControlPlanePython {
    $python = Resolve-WorkspacePython
    if (-not $python) {
        Write-Result "SKIP" "Control-plane Python tests" "python is not available"
        return
    }

    & $python -m unittest discover -s (Join-Path $Root "scripts/tests")
    if ($LASTEXITCODE -eq 0) {
        Write-Result "PASS" "Control-plane Python tests" "CLI, storage, validation, and available API tests passed"
    } else {
        Write-Result "FAIL" "Control-plane Python tests" "unittest discovery failed"
    }
}

function Test-ControlPlaneFrontend {
    $npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
    $frontend = Join-Path $Root "projects/distributed-runtime/control_plane/frontend"
    if (-not $npm) {
        Write-Result "SKIP" "Control-plane frontend" "npm is not installed"
        return
    }
    if (-not (Test-Path -LiteralPath (Join-Path $frontend "node_modules"))) {
        Write-Result "SKIP" "Control-plane frontend" "run npm ci in $frontend first"
        return
    }

    Push-Location $frontend
    try {
        & $npm.Source run test
        if ($LASTEXITCODE -ne 0) {
            Write-Result "FAIL" "Control-plane frontend" "Vitest failed"
            return
        }
        & $npm.Source run build
        if ($LASTEXITCODE -ne 0) {
            Write-Result "FAIL" "Control-plane frontend" "Vite build failed"
            return
        }
    } finally {
        Pop-Location
    }
    Write-Result "PASS" "Control-plane frontend" "Vitest and production build passed"
}

function Test-CppRuntime {
    if ($NoBuild) {
        Write-Result "SKIP" "C++ runtime" "NoBuild was requested"
        return
    }

    $cmake = Resolve-WorkspaceCMake
    if (-not $cmake) {
        Write-Result "SKIP" "C++ runtime" "cmake is not on PATH"
        return
    }

    $ninja = Resolve-WorkspaceNinja
    $zigCxx = Resolve-WorkspaceZigCxx
    $zigAr = Resolve-WorkspaceZigAr
    $cppDir = Join-Path $Root "projects/distributed-runtime/cpp"
    $buildDir = Join-Path $Root ".tools/build/distributed-runtime-cpp"

    if ($ninja -and $zigCxx -and $zigAr) {
        $env:ZIG_GLOBAL_CACHE_DIR = Join-Path $Root ".tools/zig-cache"
        New-Item -ItemType Directory -Force -Path $env:ZIG_GLOBAL_CACHE_DIR | Out-Null
        & $cmake -S $cppDir -B $buildDir -G "Ninja" "-DCMAKE_MAKE_PROGRAM=$ninja" "-DCMAKE_CXX_COMPILER=$zigCxx" "-DCMAKE_AR:FILEPATH=$zigAr" "-DCMAKE_CXX_COMPILER_AR:FILEPATH=$zigAr" "-DCMAKE_CXX_FLAGS=-Wno-nullability-completeness"
    } else {
        & $cmake -S $cppDir -B $buildDir
    }
    if ($LASTEXITCODE -ne 0) {
        Write-Result "FAIL" "C++ runtime" "CMake configure failed"
        return
    }

    & $cmake --build $buildDir --config Debug
    if ($LASTEXITCODE -ne 0) {
        Write-Result "FAIL" "C++ runtime" "CMake build failed"
        return
    }

    $ctest = Join-Path (Split-Path -Parent $cmake) "ctest.exe"
    if (-not (Test-Path -LiteralPath $ctest)) {
        $ctest = "ctest"
    }
    & $ctest --test-dir $buildDir --output-on-failure
    if ($LASTEXITCODE -ne 0) {
        Write-Result "FAIL" "C++ runtime" "CTest failed"
        return
    }

    $exe = Get-ChildItem -LiteralPath $buildDir -Recurse -File |
        Where-Object { $_.Name -match "^runtime(\.exe)?$" } |
        Select-Object -First 1

    if (-not $exe) {
        Write-Result "FAIL" "C++ runtime" "runtime executable was not found"
        return
    }

    $reportDir = Join-Path $Root ".tools/runtime-reports"
    New-Item -ItemType Directory -Force -Path $reportDir | Out-Null
    $scenarios = @(
        "iris-row-sharded.yaml",
        "synthetic-smoke.yaml",
        "synthetic-scale.yaml"
    )
    foreach ($scenario in $scenarios) {
        $scenarioPath = Join-Path $Root "projects/distributed-runtime/scenarios/$scenario"
        $reportPath = Join-Path $reportDir "$scenario.json"
        $output = & $exe.FullName --scenario $scenarioPath --mode local --report $reportPath
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $reportPath) -or (($output -join "`n") -notmatch "success=true")) {
            Write-Result "FAIL" "C++ runtime" "local scenario failed: $scenario"
            return
        }
    }

    $firstReplay = Join-Path $reportDir "synthetic-replay-1.json"
    $secondReplay = Join-Path $reportDir "synthetic-replay-2.json"
    $smokePath = Join-Path $Root "projects/distributed-runtime/scenarios/synthetic-smoke.yaml"
    & $exe.FullName --scenario $smokePath --mode local --report $firstReplay | Out-Null
    $firstExit = $LASTEXITCODE
    & $exe.FullName --scenario $smokePath --mode local --report $secondReplay | Out-Null
    $secondExit = $LASTEXITCODE
    if ($firstExit -ne 0 -or $secondExit -ne 0) {
        Write-Result "FAIL" "C++ runtime" "synthetic replay failed"
        return
    }
    $first = Get-Content -Raw -LiteralPath $firstReplay | ConvertFrom-Json
    $second = Get-Content -Raw -LiteralPath $secondReplay | ConvertFrom-Json
    if ($first.output_checksum -ne $second.output_checksum -or (($first.task_assignments -join "|") -ne ($second.task_assignments -join "|"))) {
        Write-Result "FAIL" "C++ runtime" "synthetic replay was not deterministic"
        return
    }

    Write-Result "PASS" "C++ runtime" "CTest plus Iris, smoke, scale, and replay scenarios passed"
}

function Test-DockerRuntime {
    if ($NoBuild) {
        Write-Result "SKIP" "Docker runtime simulation" "NoBuild was requested"
        return
    }

    $docker = Get-Command docker -ErrorAction SilentlyContinue
    if (-not $docker) {
        Write-Result "FAIL" "Docker runtime simulation" "docker is not installed"
        return
    }

    & $docker.Source info 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Result "FAIL" "Docker runtime simulation" "Docker Desktop daemon is not running in Linux-container mode"
        return
    }

    $composeFile = Join-Path $Root "projects/distributed-runtime/docker-compose.yml"
    $reportDirectory = Join-Path $Root "projects/distributed-runtime/reports"
    New-Item -ItemType Directory -Force -Path $reportDirectory | Out-Null

    function Invoke-DockerScenario {
        param(
            [string]$Scenario,
            [string]$ReportName
        )

        $env:RUNTIME_SCENARIO = "/runtime/scenarios/$Scenario"
        $env:RUNTIME_REPORT = "/reports/$ReportName"
        $project = "distributed-runtime-$PID-$($ReportName -replace '[^a-zA-Z0-9]', '')"
        try {
            $composeOutput = & $docker.Source compose -f $composeFile --project-name $project up --build --scale worker=4 --exit-code-from coordinator 2>&1
            $composeOutput | Write-Host
            $exitCode = $LASTEXITCODE
        } finally {
            & $docker.Source compose -f $composeFile --project-name $project down --volumes --remove-orphans | Out-Null
        }
        if ($exitCode -ne 0) {
            if (($composeOutput -join "`n") -match "qdisc kind is unknown|netem is unavailable") {
                throw "Docker host kernel does not provide sch_netem; use a Linux Docker engine with sch_netem enabled"
            }
            throw "docker compose failed for $Scenario"
        }

        $reportPath = Join-Path $reportDirectory $ReportName
        if (-not (Test-Path -LiteralPath $reportPath)) {
            throw "docker compose did not write $ReportName"
        }
        return Get-Content -Raw -LiteralPath $reportPath | ConvertFrom-Json
    }

    try {
        $baseline = Invoke-DockerScenario "synthetic-smoke.yaml" "baseline.json"
        $impaired = Invoke-DockerScenario "synthetic-impaired.yaml" "impaired.json"
    } catch {
        Write-Result "FAIL" "Docker runtime simulation" $_.Exception.Message
        return
    }

    $directional = [double]$impaired.latency_ms.p95 -gt [double]$baseline.latency_ms.p95 -and
        [double]$impaired.throughput_flops_per_second -lt [double]$baseline.throughput_flops_per_second
    $networkRecorded = [double]$impaired.network.delay_ms -eq 35 -and
        [double]$impaired.network.jitter_ms -eq 5 -and
        [double]$impaired.network.loss_percent -eq 0.1 -and
        [double]$impaired.network.rate_mbit -eq 20
    if (-not $baseline.success -or -not $impaired.success -or -not $directional -or -not $networkRecorded -or
        $baseline.workers.Count -ne 4 -or $impaired.workers.Count -ne 4 -or [int64]$impaired.transfer_bytes -le 0) {
        Write-Result "FAIL" "Docker runtime simulation" "metrics or expected network direction did not validate"
        return
    }

    Write-Result "PASS" "Docker runtime simulation" "baseline and impaired netem scenarios validated"
}

function Test-JuliaPackage {
    $julia = Resolve-WorkspaceJulia
    if (-not $julia) {
        Write-Result "SKIP" "Julia project smoke" "julia is not on PATH"
        return
    }

    $env:JULIA_DEPOT_PATH = Join-Path $Root ".tools/julia-depot"
    New-Item -ItemType Directory -Force -Path $env:JULIA_DEPOT_PATH | Out-Null

    $juliaVerifier = Join-Path $Root "scripts/verify_julia.jl"
    & $julia "--startup-file=no" "--compiled-modules=no" $juliaVerifier $Root
    if ($LASTEXITCODE -eq 0) {
        Write-Result "PASS" "Julia project smoke" "linear algebra tests and report passed"
    } else {
        Write-Result "FAIL" "Julia project smoke" "verify_julia.jl failed"
    }
}

Set-Location $Root

Write-Host "Verifying agent workspace at $Root"
Write-Host ""

Test-RequiredPaths
Test-SkillFrontmatter
Test-WorkspaceYamlPaths
Test-TodoMarkers
Test-SkillPrompts
Test-JuliaSourceOfTruth
Test-OfficialSkillValidation
Test-ControlPlanePython
Test-ControlPlaneFrontend
Test-JuliaPackage
Test-CppRuntime
Test-DockerRuntime

Write-Host ""
Write-Host "Summary: $Passes passed, $Skips skipped, $Failures failed"

if ($Failures -gt 0) {
    exit 1
}

exit 0
