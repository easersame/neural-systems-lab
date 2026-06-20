#include "runtime/runtime.hpp"

#include <cmath>
#include <filesystem>
#include <functional>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

namespace drt = distributed_runtime;

namespace {

[[nodiscard]] std::filesystem::path scenario_path(const std::string& filename) {
    return std::filesystem::path(RUNTIME_SOURCE_DIR) / "scenarios" / filename;
}

void check(bool condition, const std::string& message) {
    if (!condition) {
        throw std::runtime_error(message);
    }
}

void check_throws(const std::function<void()>& operation, const std::string& message) {
    try {
        operation();
    } catch (const std::exception&) {
        return;
    }
    throw std::runtime_error(message);
}

void test_scenarios_and_determinism() {
    const auto smoke = drt::load_scenario(scenario_path("synthetic-smoke.yaml"));
    check(smoke.name == "synthetic-smoke", "synthetic smoke scenario name was not parsed");
    check(smoke.workers == 4 && smoke.rows == 96 && smoke.inner == 96 && smoke.cols == 96, "synthetic dimensions were not parsed");

    const auto first = drt::load_workload(smoke);
    const auto second = drt::load_workload(smoke);
    check(drt::matrix_checksum(first.left) == drt::matrix_checksum(second.left), "synthetic left matrix is not deterministic");
    check(drt::matrix_checksum(first.right) == drt::matrix_checksum(second.right), "synthetic right matrix is not deterministic");

    const auto iris = drt::load_scenario(scenario_path("iris-row-sharded.yaml"));
    const auto iris_workload = drt::load_workload(iris);
    check(iris_workload.left.rows == 30 && iris_workload.left.cols == 4, "Iris fixture did not load expected left matrix");
    check(iris_workload.expected.has_value(), "Iris fixture did not load expected result");
    check(drt::netem_arguments(smoke) == "none", "baseline scenario unexpectedly configures netem");

    const auto impaired = drt::load_scenario(scenario_path("synthetic-impaired.yaml"));
    const auto arguments = drt::netem_arguments(impaired);
    check(arguments.find("delay 35ms 5ms") != std::string::npos, "netem delay profile was not rendered");
    check(arguments.find("loss 0.10000000000000001%") != std::string::npos || arguments.find("loss 0.1%") != std::string::npos, "netem loss profile was not rendered");
    check(arguments.find("rate 20mbit") != std::string::npos, "netem rate profile was not rendered");

    check_throws(
        [&] {
            static_cast<void>(drt::load_scenario(
                std::filesystem::path(RUNTIME_SOURCE_DIR) / "cpp" / "tests" / "data" / "invalid-scenario.yaml"));
        },
        "invalid scenario was accepted");
}

void test_partition_and_reassembly() {
    const auto scenario = drt::load_scenario(scenario_path("synthetic-smoke.yaml"));
    const auto workload = drt::load_workload(scenario);
    const auto tasks = drt::partition_rows(scenario, workload);
    check(tasks.size() == 4, "row partition did not create one task per worker");
    check(tasks[0].row_start == 0 && tasks[0].left_rows.rows == 24, "first task row range is wrong");
    check(tasks[3].row_start == 72 && tasks[3].left_rows.rows == 24, "last task row range is wrong");

    std::vector<drt::TaskResult> results;
    for (std::size_t index = 0; index < tasks.size(); ++index) {
        results.push_back({
            .task_id = tasks[index].id,
            .worker_id = "worker-" + std::to_string(index),
            .row_start = tasks[index].row_start,
            .output_rows = drt::matrix_multiply(tasks[index].left_rows, tasks[index].right),
            .compute_ns = 1,
        });
    }
    const auto reassembled = drt::reassemble_results(tasks, results, workload.left.rows, workload.right.cols);
    const auto serial = drt::matrix_multiply(workload.left, workload.right);
    check(drt::max_abs_difference(reassembled, serial) <= drt::kResultTolerance, "reassembled output differs from serial result");

    results[1].task_id = results[0].task_id;
    check_throws(
        [&] { static_cast<void>(drt::reassemble_results(tasks, results, workload.left.rows, workload.right.cols)); },
        "duplicate result id was not rejected");
}

void test_protocol_round_trip() {
    drt::Matrix left(1, 2);
    left.at(0, 0) = 2.0;
    left.at(0, 1) = 3.0;
    drt::Matrix right(2, 2);
    right.at(0, 0) = 1.0;
    right.at(0, 1) = 4.0;
    right.at(1, 0) = -2.0;
    right.at(1, 1) = 5.0;
    const drt::RowTask task{
        .id = "protocol-task",
        .row_start = 7,
        .left_rows = left,
        .right = right,
    };

    const auto encoded_task = drt::encode_frame(drt::make_task_frame(task));
    check(encoded_task[0] == 'D' && encoded_task[1] == 'R' && encoded_task[2] == 'T' && encoded_task[3] == 'M', "protocol magic is not DRTM on the wire");
    const auto decoded_task = drt::decode_task_frame(drt::decode_frame(encoded_task));
    check(decoded_task.id == task.id && decoded_task.row_start == task.row_start, "task protocol identity did not round trip");
    check(drt::max_abs_difference(decoded_task.left_rows, task.left_rows) == 0.0, "task left matrix did not round trip");
    check(drt::max_abs_difference(decoded_task.right, task.right) == 0.0, "task right matrix did not round trip");

    const auto output = drt::matrix_multiply(left, right);
    const drt::TaskResult result{
        .task_id = task.id,
        .worker_id = "worker-a",
        .row_start = task.row_start,
        .output_rows = output,
        .compute_ns = 99,
    };
    const auto decoded_result = drt::decode_result_frame(drt::decode_frame(drt::encode_frame(drt::make_result_frame(result))));
    check(decoded_result.worker_id == result.worker_id && decoded_result.compute_ns == 99, "result protocol metadata did not round trip");
    check(drt::max_abs_difference(decoded_result.output_rows, output) == 0.0, "result matrix did not round trip");
}

void test_local_runs_and_metrics() {
    const auto iris = drt::load_scenario(scenario_path("iris-row-sharded.yaml"));
    const auto iris_run = drt::run_local(iris);
    check(iris_run.report.success, "Iris local run did not match the Julia fixture");
    check(iris_run.report.max_abs_error <= drt::kResultTolerance, "Iris local run exceeded result tolerance");
    check(iris_run.report.task_count == 3 && iris_run.report.workers.size() == 3, "Iris local metrics do not describe all workers");
    check(iris_run.report.transfer_bytes > 0 && iris_run.report.p95_task_latency_ms >= 0.0, "Iris local metrics were not recorded");

    const auto repeated = drt::run_local(iris);
    check(iris_run.report.output_checksum == repeated.report.output_checksum, "Iris replay output checksum changed");
    check(iris_run.report.task_assignments == repeated.report.task_assignments, "Iris replay task assignments changed");

    const double heat = drt::calculate_heat_score(0.5, 1.0, 0.0);
    check(std::abs(heat - 55.0) < 1.0e-12, "heat score formula is incorrect");
    const std::string json = drt::report_to_json(iris_run.report);
    check(json.find("\"p95\"") != std::string::npos && json.find("\"heat_score\"") != std::string::npos, "report JSON is missing required metrics");
}

void test_runtime_event_order() {
    const auto smoke = drt::load_scenario(scenario_path("synthetic-smoke.yaml"));
    std::vector<drt::RuntimeEvent> events;
    const auto run = drt::run_local(smoke, [&events](const drt::RuntimeEvent& event) { events.push_back(event); });
    check(run.report.success, "event-stream smoke run failed");
    check(events.size() == 2U + smoke.workers * 2U, "event stream does not include start, dispatch, completion, and finish events");
    check(events.front().kind == "run.started", "event stream did not start with run.started");
    check(events.back().kind == "run.completed", "event stream did not end with run.completed");
    for (std::size_t index = 0; index < smoke.workers; ++index) {
        const auto dispatch = events[1U + index * 2U];
        const auto completion = events[2U + index * 2U];
        check(dispatch.kind == "task.dispatched", "task dispatch event is missing");
        check(completion.kind == "task.completed", "task completion event is missing");
        check(dispatch.task_id == completion.task_id, "task completion did not match its dispatch event");
        check(dispatch.worker_id == completion.worker_id, "task worker changed within an event pair");
    }
}

} // namespace

int main() {
    try {
        test_scenarios_and_determinism();
        test_partition_and_reassembly();
        test_protocol_round_trip();
        test_local_runs_and_metrics();
        test_runtime_event_order();
        std::cout << "runtime_tests: all checks passed\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "runtime_tests: " << error.what() << "\n";
        return 1;
    }
}
