#pragma once

#include <chrono>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <functional>
#include <optional>
#include <string>
#include <vector>

namespace distributed_runtime {

constexpr std::uint16_t kProtocolVersion = 1;
constexpr double kResultTolerance = 1.0e-12;

enum class WorkloadSource {
    IrisFixture,
    Synthetic,
};

enum class MessageType : std::uint16_t {
    RegisterWorker = 1,
    RowTask = 2,
    TaskResult = 3,
    Finish = 4,
    Error = 5,
};

struct Matrix {
    std::size_t rows{};
    std::size_t cols{};
    std::vector<double> values;

    Matrix() = default;
    Matrix(std::size_t rows, std::size_t cols);

    [[nodiscard]] double& at(std::size_t row, std::size_t col);
    [[nodiscard]] double at(std::size_t row, std::size_t col) const;
    [[nodiscard]] std::size_t byte_size() const;
};

struct NetworkProfile {
    double delay_ms{};
    double jitter_ms{};
    double loss_percent{};
    double rate_mbit{};
};

struct Scenario {
    std::uint32_t schema_version{};
    std::string name;
    std::uint64_t seed{};
    std::size_t workers{};
    std::uint64_t task_timeout_ms{};
    WorkloadSource source{};
    std::size_t rows{};
    std::size_t inner{};
    std::size_t cols{};
    std::filesystem::path fixture_path;
    NetworkProfile network;
    std::filesystem::path path;
};

struct Workload {
    Matrix left;
    Matrix right;
    std::optional<Matrix> expected;
};

struct RowTask {
    std::string id;
    std::size_t row_start{};
    Matrix left_rows;
    Matrix right;
};

struct TaskResult {
    std::string task_id;
    std::string worker_id;
    std::size_t row_start{};
    Matrix output_rows;
    std::uint64_t compute_ns{};
};

struct WorkerMetrics {
    std::string worker_id;
    std::size_t tasks{};
    std::uint64_t compute_ns{};
    double utilization{};
};

struct RunReport {
    std::string scenario_name;
    std::uint64_t seed{};
    std::string mode;
    bool success{};
    std::string output_checksum;
    double max_abs_error{};
    std::size_t task_count{};
    std::size_t max_queue_depth{};
    std::uint64_t transfer_bytes{};
    double min_task_latency_ms{};
    double p50_task_latency_ms{};
    double p95_task_latency_ms{};
    double throughput_flops_per_second{};
    double heat_score{};
    NetworkProfile network;
    std::vector<WorkerMetrics> workers;
    std::vector<std::string> task_assignments;
    std::string error;
};

struct RunOutcome {
    Matrix output;
    RunReport report;
};

struct RuntimeEvent {
    std::string kind;
    std::string worker_id;
    std::string task_id;
    std::size_t row_start{};
    std::size_t rows{};
    std::string message;
};

using RuntimeEventSink = std::function<void(const RuntimeEvent&)>;

struct Frame {
    MessageType type{};
    std::vector<std::uint8_t> payload;
};

class SplitMix64 {
public:
    explicit SplitMix64(std::uint64_t seed);

    [[nodiscard]] std::uint64_t next_u64();
    [[nodiscard]] double next_signed_unit();

private:
    std::uint64_t state_{};
};

[[nodiscard]] Scenario load_scenario(const std::filesystem::path& path);
[[nodiscard]] Workload load_workload(const Scenario& scenario);
[[nodiscard]] Matrix matrix_multiply(const Matrix& left, const Matrix& right);
[[nodiscard]] std::vector<RowTask> partition_rows(const Scenario& scenario, const Workload& workload);
[[nodiscard]] Matrix reassemble_results(
    const std::vector<RowTask>& tasks,
    const std::vector<TaskResult>& results,
    std::size_t total_rows,
    std::size_t output_cols);
[[nodiscard]] double max_abs_difference(const Matrix& left, const Matrix& right);
[[nodiscard]] std::string matrix_checksum(const Matrix& matrix);
[[nodiscard]] double calculate_heat_score(
    double cpu_pressure,
    double queue_pressure,
    double network_pressure);
[[nodiscard]] RunOutcome run_local(const Scenario& scenario, RuntimeEventSink event_sink = {});
[[nodiscard]] RunOutcome run_coordinator(
    const Scenario& scenario,
    std::uint16_t port,
    RuntimeEventSink event_sink = {});
void run_worker(const std::string& coordinator_host, std::uint16_t port, const std::string& worker_id, std::uint64_t timeout_ms);

[[nodiscard]] Frame make_register_frame(const std::string& worker_id);
[[nodiscard]] Frame make_task_frame(const RowTask& task);
[[nodiscard]] Frame make_result_frame(const TaskResult& result);
[[nodiscard]] Frame make_error_frame(const std::string& message);
[[nodiscard]] std::vector<std::uint8_t> encode_frame(const Frame& frame);
[[nodiscard]] Frame decode_frame(const std::vector<std::uint8_t>& bytes);
[[nodiscard]] std::string decode_register_frame(const Frame& frame);
[[nodiscard]] RowTask decode_task_frame(const Frame& frame);
[[nodiscard]] TaskResult decode_result_frame(const Frame& frame);
[[nodiscard]] std::string decode_error_frame(const Frame& frame);

[[nodiscard]] std::string report_to_json(const RunReport& report);
void write_report(const RunReport& report, const std::filesystem::path& path);
[[nodiscard]] std::string netem_arguments(const Scenario& scenario);

} // namespace distributed_runtime
