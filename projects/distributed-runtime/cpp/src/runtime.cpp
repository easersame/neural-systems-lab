#include "runtime/runtime.hpp"

#include <yaml-cpp/yaml.h>

#include <algorithm>
#include <array>
#include <chrono>
#include <cerrno>
#include <cmath>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <limits>
#include <map>
#include <numbers>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string_view>
#include <thread>
#include <unordered_map>

#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <arpa/inet.h>
#include <netdb.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <sys/types.h>
#include <unistd.h>
#endif

namespace distributed_runtime {
namespace {

constexpr std::uint32_t kFrameMagic = 0x4d545244U; // DRTM when encoded little-endian
constexpr std::size_t kFrameHeaderBytes = 12;
constexpr std::size_t kMaximumFramePayloadBytes = 512U * 1024U * 1024U;

[[nodiscard]] std::size_t checked_product(std::size_t first, std::size_t second, std::string_view description) {
    if (first != 0 && second > std::numeric_limits<std::size_t>::max() / first) {
        throw std::runtime_error("matrix size overflow for " + std::string(description));
    }
    return first * second;
}

void require_matrix_shape(const Matrix& matrix) {
    if (matrix.values.size() != checked_product(matrix.rows, matrix.cols, "matrix")) {
        throw std::runtime_error("matrix data does not match its declared shape");
    }
}

[[nodiscard]] double clamp_unit(double value) {
    return std::clamp(value, 0.0, 1.0);
}

[[nodiscard]] std::string trim(std::string value) {
    const auto first = value.find_first_not_of(" \t\r\n");
    if (first == std::string::npos) {
        return {};
    }
    const auto last = value.find_last_not_of(" \t\r\n");
    return value.substr(first, last - first + 1);
}

[[nodiscard]] Matrix read_csv_matrix(const std::filesystem::path& path) {
    std::ifstream input(path);
    if (!input) {
        throw std::runtime_error("unable to open matrix CSV: " + path.string());
    }

    Matrix matrix;
    std::string line;
    while (std::getline(input, line)) {
        line = trim(line);
        if (line.empty()) {
            continue;
        }

        std::vector<double> row;
        std::stringstream row_stream(line);
        std::string cell;
        while (std::getline(row_stream, cell, ',')) {
            row.push_back(std::stod(trim(cell)));
        }
        if (row.empty()) {
            throw std::runtime_error("empty row in matrix CSV: " + path.string());
        }
        if (matrix.rows == 0) {
            matrix.cols = row.size();
        } else if (row.size() != matrix.cols) {
            throw std::runtime_error("ragged matrix CSV: " + path.string());
        }
        matrix.values.insert(matrix.values.end(), row.begin(), row.end());
        ++matrix.rows;
    }

    if (matrix.rows == 0 || matrix.cols == 0) {
        throw std::runtime_error("matrix CSV has no values: " + path.string());
    }
    return matrix;
}

[[nodiscard]] std::filesystem::path required_relative_path(
    const YAML::Node& node,
    const char* key,
    const std::filesystem::path& base) {
    if (!node[key] || !node[key].IsScalar()) {
        throw std::runtime_error(std::string("missing scalar field: ") + key);
    }
    const std::filesystem::path value = node[key].as<std::string>();
    return value.is_absolute() ? value : base / value;
}

[[nodiscard]] double optional_double(const YAML::Node& node, const char* key, double fallback = 0.0) {
    return node[key] ? node[key].as<double>() : fallback;
}

[[nodiscard]] std::string workload_source_name(WorkloadSource source) {
    return source == WorkloadSource::IrisFixture ? "iris_fixture" : "synthetic";
}

[[nodiscard]] Workload load_fixture_workload(const Scenario& scenario) {
    YAML::Node fixture;
    try {
        fixture = YAML::LoadFile(scenario.fixture_path.string());
    } catch (const YAML::Exception& error) {
        throw std::runtime_error("unable to load fixture " + scenario.fixture_path.string() + ": " + error.what());
    }
    const auto fixture_dir = scenario.fixture_path.parent_path();
    Workload workload{
        .left = read_csv_matrix(required_relative_path(fixture, "left", fixture_dir)),
        .right = read_csv_matrix(required_relative_path(fixture, "right", fixture_dir)),
        .expected = read_csv_matrix(required_relative_path(fixture, "expected", fixture_dir)),
    };
    if (workload.left.rows != scenario.rows || workload.left.cols != scenario.inner ||
        workload.right.rows != scenario.inner || workload.right.cols != scenario.cols ||
        workload.expected->rows != scenario.rows || workload.expected->cols != scenario.cols) {
        throw std::runtime_error("fixture shapes do not match the scenario workload dimensions");
    }
    return workload;
}

[[nodiscard]] Workload make_synthetic_workload(const Scenario& scenario) {
    SplitMix64 generator(scenario.seed);
    Matrix left(scenario.rows, scenario.inner);
    Matrix right(scenario.inner, scenario.cols);
    for (double& value : left.values) {
        value = generator.next_signed_unit();
    }
    for (double& value : right.values) {
        value = generator.next_signed_unit();
    }
    return {.left = std::move(left), .right = std::move(right), .expected = std::nullopt};
}

class BinaryWriter {
public:
    void u16(std::uint16_t value) {
        bytes_.push_back(static_cast<std::uint8_t>(value & 0xffU));
        bytes_.push_back(static_cast<std::uint8_t>((value >> 8U) & 0xffU));
    }

    void u32(std::uint32_t value) {
        for (unsigned shift = 0; shift < 32; shift += 8) {
            bytes_.push_back(static_cast<std::uint8_t>((value >> shift) & 0xffU));
        }
    }

    void u64(std::uint64_t value) {
        for (unsigned shift = 0; shift < 64; shift += 8) {
            bytes_.push_back(static_cast<std::uint8_t>((value >> shift) & 0xffU));
        }
    }

    void string(const std::string& value) {
        u64(value.size());
        bytes_.insert(bytes_.end(), value.begin(), value.end());
    }

    void number(double value) {
        std::uint64_t bits{};
        static_assert(sizeof(bits) == sizeof(value));
        std::memcpy(&bits, &value, sizeof(bits));
        u64(bits);
    }

    void matrix(const Matrix& matrix) {
        require_matrix_shape(matrix);
        u64(matrix.rows);
        u64(matrix.cols);
        for (const double value : matrix.values) {
            number(value);
        }
    }

    [[nodiscard]] std::vector<std::uint8_t> take() {
        return std::move(bytes_);
    }

private:
    std::vector<std::uint8_t> bytes_;
};

class BinaryReader {
public:
    explicit BinaryReader(const std::vector<std::uint8_t>& bytes) : bytes_(bytes) {}

    [[nodiscard]] std::uint16_t u16() {
        require(2);
        const auto value = static_cast<std::uint16_t>(bytes_[offset_]) |
                           (static_cast<std::uint16_t>(bytes_[offset_ + 1]) << 8U);
        offset_ += 2;
        return value;
    }

    [[nodiscard]] std::uint32_t u32() {
        require(4);
        std::uint32_t value{};
        for (unsigned shift = 0; shift < 32; shift += 8) {
            value |= static_cast<std::uint32_t>(bytes_[offset_++]) << shift;
        }
        return value;
    }

    [[nodiscard]] std::uint64_t u64() {
        require(8);
        std::uint64_t value{};
        for (unsigned shift = 0; shift < 64; shift += 8) {
            value |= static_cast<std::uint64_t>(bytes_[offset_++]) << shift;
        }
        return value;
    }

    [[nodiscard]] std::string string() {
        const auto length = u64();
        if (length > bytes_.size() - offset_) {
            throw std::runtime_error("malformed binary string");
        }
        const auto start = bytes_.begin() + static_cast<std::ptrdiff_t>(offset_);
        const auto end = start + static_cast<std::ptrdiff_t>(length);
        offset_ += static_cast<std::size_t>(length);
        return {start, end};
    }

    [[nodiscard]] double number() {
        const auto bits = u64();
        double value{};
        std::memcpy(&value, &bits, sizeof(value));
        return value;
    }

    [[nodiscard]] Matrix matrix() {
        const auto rows = checked_size(u64(), "matrix row count");
        const auto cols = checked_size(u64(), "matrix column count");
        Matrix matrix(rows, cols);
        for (double& value : matrix.values) {
            value = number();
        }
        return matrix;
    }

    void require_finished() const {
        if (offset_ != bytes_.size()) {
            throw std::runtime_error("trailing bytes in binary message");
        }
    }

private:
    void require(std::size_t count) const {
        if (count > bytes_.size() - offset_) {
            throw std::runtime_error("truncated binary message");
        }
    }

    [[nodiscard]] static std::size_t checked_size(std::uint64_t value, std::string_view field) {
        if (value > std::numeric_limits<std::size_t>::max()) {
            throw std::runtime_error("binary " + std::string(field) + " exceeds platform limits");
        }
        return static_cast<std::size_t>(value);
    }

    const std::vector<std::uint8_t>& bytes_;
    mutable std::size_t offset_{};
};

[[nodiscard]] const Frame& expect_frame_type(const Frame& frame, MessageType expected) {
    if (frame.type != expected) {
        throw std::runtime_error("unexpected protocol message type");
    }
    return frame;
}

[[nodiscard]] TaskResult execute_task(const RowTask& task, const std::string& worker_id) {
    const auto start = std::chrono::steady_clock::now();
    Matrix output = matrix_multiply(task.left_rows, task.right);
    const auto compute_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(
                                std::chrono::steady_clock::now() - start)
                                .count();
    return {
        .task_id = task.id,
        .worker_id = worker_id,
        .row_start = task.row_start,
        .output_rows = std::move(output),
        .compute_ns = static_cast<std::uint64_t>(compute_ns),
    };
}

[[nodiscard]] std::uint64_t task_transfer_bytes(const RowTask& task, const TaskResult& result) {
    return static_cast<std::uint64_t>(task.left_rows.byte_size() + task.right.byte_size() + result.output_rows.byte_size());
}

[[nodiscard]] double percentile(const std::vector<double>& values, double fraction) {
    if (values.empty()) {
        return 0.0;
    }
    std::vector<double> sorted = values;
    std::sort(sorted.begin(), sorted.end());
    const auto index = static_cast<std::size_t>(std::ceil(fraction * static_cast<double>(sorted.size()))) - 1U;
    return sorted.at(std::min(index, sorted.size() - 1U));
}

[[nodiscard]] double median(const std::vector<double>& values) {
    if (values.empty()) {
        return 0.0;
    }
    std::vector<double> sorted = values;
    std::sort(sorted.begin(), sorted.end());
    const auto middle = sorted.size() / 2U;
    return sorted.size() % 2U == 0U ? (sorted[middle - 1U] + sorted[middle]) / 2.0 : sorted[middle];
}

[[nodiscard]] std::string json_escape(const std::string& value) {
    std::ostringstream escaped;
    for (const unsigned char character : value) {
        switch (character) {
        case '"': escaped << "\\\""; break;
        case '\\': escaped << "\\\\"; break;
        case '\n': escaped << "\\n"; break;
        case '\r': escaped << "\\r"; break;
        case '\t': escaped << "\\t"; break;
        default:
            if (character < 0x20U) {
                escaped << "\\u" << std::hex << std::setw(4) << std::setfill('0') << static_cast<int>(character)
                        << std::dec << std::setfill(' ');
            } else {
                escaped << character;
            }
        }
    }
    return escaped.str();
}

[[nodiscard]] std::string format_number(double value) {
    std::ostringstream output;
    output << std::setprecision(17) << value;
    return output.str();
}

[[nodiscard]] std::string format_netem_number(double value) {
    std::ostringstream output;
    output << std::setprecision(6) << std::defaultfloat << value;
    return output.str();
}

#ifdef _WIN32
using Socket = SOCKET;
constexpr Socket kInvalidSocket = INVALID_SOCKET;

class SocketSystem {
public:
    SocketSystem() {
        WSADATA data{};
        if (WSAStartup(MAKEWORD(2, 2), &data) != 0) {
            throw std::runtime_error("WSAStartup failed");
        }
    }
    ~SocketSystem() { WSACleanup(); }
};

void close_socket(Socket socket) {
    if (socket != kInvalidSocket) {
        closesocket(socket);
    }
}

[[nodiscard]] std::string socket_error() {
    return "socket error " + std::to_string(WSAGetLastError());
}

void set_socket_timeout(Socket socket, std::uint64_t timeout_ms) {
    const DWORD timeout = static_cast<DWORD>(std::min<std::uint64_t>(timeout_ms, std::numeric_limits<DWORD>::max()));
    if (setsockopt(socket, SOL_SOCKET, SO_RCVTIMEO, reinterpret_cast<const char*>(&timeout), sizeof(timeout)) != 0 ||
        setsockopt(socket, SOL_SOCKET, SO_SNDTIMEO, reinterpret_cast<const char*>(&timeout), sizeof(timeout)) != 0) {
        throw std::runtime_error("unable to set socket timeout: " + socket_error());
    }
}

[[nodiscard]] int send_socket(Socket socket, const std::uint8_t* data, std::size_t size) {
    return send(socket, reinterpret_cast<const char*>(data), static_cast<int>(size), 0);
}

[[nodiscard]] int receive_socket(Socket socket, std::uint8_t* data, std::size_t size) {
    return recv(socket, reinterpret_cast<char*>(data), static_cast<int>(size), 0);
}
#else
using Socket = int;
constexpr Socket kInvalidSocket = -1;

class SocketSystem {};

void close_socket(Socket socket) {
    if (socket != kInvalidSocket) {
        close(socket);
    }
}

[[nodiscard]] std::string socket_error() {
    return std::string("socket error ") + std::strerror(errno);
}

void set_socket_timeout(Socket socket, std::uint64_t timeout_ms) {
    const timeval timeout{
        .tv_sec = static_cast<time_t>(timeout_ms / 1000U),
        .tv_usec = static_cast<suseconds_t>((timeout_ms % 1000U) * 1000U),
    };
    if (setsockopt(socket, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout)) != 0 ||
        setsockopt(socket, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout)) != 0) {
        throw std::runtime_error("unable to set socket timeout: " + socket_error());
    }
}

[[nodiscard]] int send_socket(Socket socket, const std::uint8_t* data, std::size_t size) {
    return static_cast<int>(send(socket, data, size, 0));
}

[[nodiscard]] int receive_socket(Socket socket, std::uint8_t* data, std::size_t size) {
    return static_cast<int>(recv(socket, data, size, 0));
}
#endif

class SocketOwner {
public:
    SocketOwner() = default;
    explicit SocketOwner(Socket socket) : socket_(socket) {}
    ~SocketOwner() { close_socket(socket_); }

    SocketOwner(const SocketOwner&) = delete;
    SocketOwner& operator=(const SocketOwner&) = delete;

    SocketOwner(SocketOwner&& other) noexcept : socket_(other.release()) {}
    SocketOwner& operator=(SocketOwner&& other) noexcept {
        if (this != &other) {
            close_socket(socket_);
            socket_ = other.release();
        }
        return *this;
    }

    [[nodiscard]] Socket get() const { return socket_; }
    [[nodiscard]] Socket release() {
        const Socket value = socket_;
        socket_ = kInvalidSocket;
        return value;
    }

private:
    Socket socket_{kInvalidSocket};
};

void send_all(Socket socket, const std::vector<std::uint8_t>& bytes) {
    std::size_t offset{};
    while (offset < bytes.size()) {
        const auto remaining = bytes.size() - offset;
        const int sent = send_socket(socket, bytes.data() + offset, remaining);
        if (sent <= 0) {
            throw std::runtime_error("failed to send protocol frame: " + socket_error());
        }
        offset += static_cast<std::size_t>(sent);
    }
}

void receive_all(Socket socket, std::vector<std::uint8_t>& bytes) {
    std::size_t offset{};
    while (offset < bytes.size()) {
        const int received = receive_socket(socket, bytes.data() + offset, bytes.size() - offset);
        if (received <= 0) {
            throw std::runtime_error("failed to receive protocol frame: " + socket_error());
        }
        offset += static_cast<std::size_t>(received);
    }
}

void send_network_frame(Socket socket, const Frame& frame) {
    send_all(socket, encode_frame(frame));
}

[[nodiscard]] Frame receive_network_frame(Socket socket) {
    std::vector<std::uint8_t> bytes(kFrameHeaderBytes);
    receive_all(socket, bytes);
    BinaryReader header_reader(bytes);
    const auto magic = header_reader.u32();
    const auto version = header_reader.u16();
    static_cast<void>(header_reader.u16());
    const auto payload_size = header_reader.u32();
    header_reader.require_finished();
    if (magic != kFrameMagic || version != kProtocolVersion || payload_size > kMaximumFramePayloadBytes) {
        throw std::runtime_error("invalid protocol frame header");
    }
    if (payload_size > 0) {
        std::vector<std::uint8_t> payload(payload_size);
        receive_all(socket, payload);
        bytes.insert(bytes.end(), payload.begin(), payload.end());
    }
    return decode_frame(bytes);
}

[[nodiscard]] SocketOwner create_listener(std::uint16_t port, std::uint64_t timeout_ms) {
    Socket socket = ::socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (socket == kInvalidSocket) {
        throw std::runtime_error("unable to create listener: " + socket_error());
    }
    SocketOwner owner(socket);

    int reuse = 1;
#ifdef _WIN32
    const char* reuse_value = reinterpret_cast<const char*>(&reuse);
#else
    const void* reuse_value = &reuse;
#endif
    if (setsockopt(socket, SOL_SOCKET, SO_REUSEADDR, reuse_value, sizeof(reuse)) != 0) {
        throw std::runtime_error("unable to configure listener: " + socket_error());
    }
    set_socket_timeout(socket, timeout_ms);

    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_addr.s_addr = htonl(INADDR_ANY);
    address.sin_port = htons(port);
    if (bind(socket, reinterpret_cast<const sockaddr*>(&address), sizeof(address)) != 0) {
        throw std::runtime_error("unable to bind coordinator port: " + socket_error());
    }
    if (listen(socket, SOMAXCONN) != 0) {
        throw std::runtime_error("unable to listen for workers: " + socket_error());
    }
    return owner;
}

[[nodiscard]] SocketOwner accept_worker(Socket listener, std::uint64_t timeout_ms) {
    sockaddr_storage address{};
#ifdef _WIN32
    int address_size = sizeof(address);
#else
    socklen_t address_size = sizeof(address);
#endif
    Socket socket = accept(listener, reinterpret_cast<sockaddr*>(&address), &address_size);
    if (socket == kInvalidSocket) {
        throw std::runtime_error("timed out waiting for worker: " + socket_error());
    }
    set_socket_timeout(socket, timeout_ms);
    return SocketOwner(socket);
}

[[nodiscard]] SocketOwner connect_once(const std::string& host, std::uint16_t port, std::uint64_t timeout_ms) {
    addrinfo hints{};
    hints.ai_family = AF_UNSPEC;
    hints.ai_socktype = SOCK_STREAM;
    hints.ai_protocol = IPPROTO_TCP;
    addrinfo* results{};
    const auto port_text = std::to_string(port);
    if (getaddrinfo(host.c_str(), port_text.c_str(), &hints, &results) != 0) {
        throw std::runtime_error("unable to resolve coordinator host " + host);
    }

    SocketOwner connected;
    for (auto* candidate = results; candidate != nullptr; candidate = candidate->ai_next) {
        Socket socket = ::socket(candidate->ai_family, candidate->ai_socktype, candidate->ai_protocol);
        if (socket == kInvalidSocket) {
            continue;
        }
        set_socket_timeout(socket, timeout_ms);
        if (connect(socket, candidate->ai_addr, static_cast<int>(candidate->ai_addrlen)) == 0) {
            connected = SocketOwner(socket);
            break;
        }
        close_socket(socket);
    }
    freeaddrinfo(results);
    if (connected.get() == kInvalidSocket) {
        throw std::runtime_error("unable to connect to coordinator: " + socket_error());
    }
    return connected;
}

[[nodiscard]] SocketOwner connect_with_retry(
    const std::string& host,
    std::uint16_t port,
    std::uint64_t timeout_ms) {
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(timeout_ms);
    std::string last_error;
    while (std::chrono::steady_clock::now() < deadline) {
        try {
            return connect_once(host, port, timeout_ms);
        } catch (const std::exception& error) {
            last_error = error.what();
            std::this_thread::sleep_for(std::chrono::milliseconds(100));
        }
    }
    throw std::runtime_error("worker connection timed out: " + last_error);
}

[[nodiscard]] RunOutcome finalize_outcome(
    const Scenario& scenario,
    const Workload& workload,
    const std::vector<RowTask>& tasks,
    const std::vector<TaskResult>& results,
    const std::vector<double>& task_latencies_ms,
    std::uint64_t transfer_bytes,
    const std::string& mode,
    std::chrono::steady_clock::duration elapsed) {
    Matrix output = reassemble_results(tasks, results, workload.left.rows, workload.right.cols);
    const Matrix serial = matrix_multiply(workload.left, workload.right);
    double max_error = max_abs_difference(output, serial);
    if (workload.expected.has_value()) {
        max_error = std::max(max_error, max_abs_difference(output, *workload.expected));
    }

    RunReport report;
    report.scenario_name = scenario.name;
    report.seed = scenario.seed;
    report.mode = mode;
    report.success = max_error <= kResultTolerance;
    report.output_checksum = matrix_checksum(output);
    report.max_abs_error = max_error;
    report.task_count = tasks.size();
    report.max_queue_depth = tasks.size();
    report.transfer_bytes = transfer_bytes;
    report.min_task_latency_ms = task_latencies_ms.empty() ? 0.0 : *std::min_element(task_latencies_ms.begin(), task_latencies_ms.end());
    report.p50_task_latency_ms = median(task_latencies_ms);
    report.p95_task_latency_ms = percentile(task_latencies_ms, 0.95);
    report.network = scenario.network;

    const double elapsed_seconds = std::max(
        1.0e-9,
        std::chrono::duration_cast<std::chrono::duration<double>>(elapsed).count());
    const double flops = 2.0 * static_cast<double>(workload.left.rows) * static_cast<double>(workload.left.cols) *
                         static_cast<double>(workload.right.cols);
    report.throughput_flops_per_second = flops / elapsed_seconds;

    std::map<std::string, WorkerMetrics> per_worker;
    for (const auto& result : results) {
        auto& metrics = per_worker[result.worker_id];
        metrics.worker_id = result.worker_id;
        ++metrics.tasks;
        metrics.compute_ns += result.compute_ns;
    }
    double total_utilization{};
    for (auto& [worker_id, metrics] : per_worker) {
        metrics.utilization = clamp_unit(static_cast<double>(metrics.compute_ns) / (elapsed_seconds * 1.0e9));
        total_utilization += metrics.utilization;
        report.workers.push_back(metrics);
    }
    const double cpu_pressure = report.workers.empty() ? 0.0 : total_utilization / report.workers.size();
    const double queue_pressure = scenario.workers == 0 ? 0.0 : clamp_unit(
        static_cast<double>(report.max_queue_depth) / static_cast<double>(scenario.workers));
    const double network_pressure = scenario.network.rate_mbit > 0.0
                                        ? clamp_unit(static_cast<double>(transfer_bytes) /
                                                     (scenario.network.rate_mbit * 125000.0 * elapsed_seconds))
                                        : 0.0;
    report.heat_score = calculate_heat_score(cpu_pressure, queue_pressure, network_pressure);

    for (const auto& result : results) {
        report.task_assignments.push_back(result.task_id + "=" + result.worker_id);
    }
    return {.output = std::move(output), .report = std::move(report)};
}

} // namespace

Matrix::Matrix(std::size_t input_rows, std::size_t input_cols)
    : rows(input_rows), cols(input_cols), values(checked_product(input_rows, input_cols, "matrix"), 0.0) {}

double& Matrix::at(std::size_t row, std::size_t col) {
    if (row >= rows || col >= cols) {
        throw std::out_of_range("matrix index out of range");
    }
    return values[row * cols + col];
}

double Matrix::at(std::size_t row, std::size_t col) const {
    if (row >= rows || col >= cols) {
        throw std::out_of_range("matrix index out of range");
    }
    return values[row * cols + col];
}

std::size_t Matrix::byte_size() const {
    require_matrix_shape(*this);
    return checked_product(values.size(), sizeof(double), "matrix byte size");
}

SplitMix64::SplitMix64(std::uint64_t seed) : state_(seed) {}

std::uint64_t SplitMix64::next_u64() {
    state_ += 0x9e3779b97f4a7c15ULL;
    std::uint64_t value = state_;
    value = (value ^ (value >> 30U)) * 0xbf58476d1ce4e5b9ULL;
    value = (value ^ (value >> 27U)) * 0x94d049bb133111ebULL;
    return value ^ (value >> 31U);
}

double SplitMix64::next_signed_unit() {
    constexpr double kUnit = 1.0 / 9007199254740992.0;
    return 2.0 * static_cast<double>(next_u64() >> 11U) * kUnit - 1.0;
}

Scenario load_scenario(const std::filesystem::path& path) {
    YAML::Node root;
    try {
        root = YAML::LoadFile(path.string());
    } catch (const YAML::Exception& error) {
        throw std::runtime_error("unable to load scenario " + path.string() + ": " + error.what());
    }
    if (!root.IsMap()) {
        throw std::runtime_error("scenario root must be a YAML map");
    }

    Scenario scenario;
    scenario.path = std::filesystem::absolute(path);
    try {
        scenario.schema_version = root["schema_version"].as<std::uint32_t>();
        scenario.name = root["name"].as<std::string>();
        scenario.seed = root["seed"].as<std::uint64_t>();
        scenario.workers = root["workers"].as<std::size_t>();
        scenario.task_timeout_ms = root["task_timeout_ms"].as<std::uint64_t>();
    } catch (const YAML::Exception& error) {
        throw std::runtime_error("scenario is missing a required top-level field: " + std::string(error.what()));
    }
    if (scenario.schema_version != 1U || scenario.name.empty() || scenario.workers == 0 || scenario.task_timeout_ms == 0) {
        throw std::runtime_error("scenario has invalid top-level values");
    }

    const YAML::Node workload = root["workload"];
    if (!workload || !workload.IsMap()) {
        throw std::runtime_error("scenario workload must be a YAML map");
    }
    const std::string source = workload["source"].as<std::string>();
    if (source == "iris_fixture") {
        scenario.source = WorkloadSource::IrisFixture;
        scenario.fixture_path = required_relative_path(workload, "fixture", scenario.path.parent_path());
    } else if (source == "synthetic") {
        scenario.source = WorkloadSource::Synthetic;
    } else {
        throw std::runtime_error("unsupported workload source: " + source);
    }
    try {
        scenario.rows = workload["rows"].as<std::size_t>();
        scenario.inner = workload["inner"].as<std::size_t>();
        scenario.cols = workload["cols"].as<std::size_t>();
    } catch (const YAML::Exception& error) {
        throw std::runtime_error("scenario workload requires rows, inner, and cols: " + std::string(error.what()));
    }
    if (scenario.rows == 0 || scenario.inner == 0 || scenario.cols == 0 || scenario.rows < scenario.workers) {
        throw std::runtime_error("scenario dimensions must be positive and provide at least one row per worker");
    }

    const YAML::Node network = root["network"];
    if (network) {
        scenario.network.delay_ms = optional_double(network, "delay_ms");
        scenario.network.jitter_ms = optional_double(network, "jitter_ms");
        scenario.network.loss_percent = optional_double(network, "loss_percent");
        scenario.network.rate_mbit = optional_double(network, "rate_mbit");
    }
    if (scenario.network.delay_ms < 0.0 || scenario.network.jitter_ms < 0.0 || scenario.network.loss_percent < 0.0 ||
        scenario.network.loss_percent > 100.0 || scenario.network.rate_mbit < 0.0) {
        throw std::runtime_error("scenario network values are out of range");
    }
    return scenario;
}

Workload load_workload(const Scenario& scenario) {
    return scenario.source == WorkloadSource::IrisFixture ? load_fixture_workload(scenario) : make_synthetic_workload(scenario);
}

Matrix matrix_multiply(const Matrix& left, const Matrix& right) {
    require_matrix_shape(left);
    require_matrix_shape(right);
    if (left.cols != right.rows) {
        throw std::runtime_error("matrix multiplication dimensions do not match");
    }
    Matrix output(left.rows, right.cols);
    for (std::size_t row = 0; row < left.rows; ++row) {
        for (std::size_t inner = 0; inner < left.cols; ++inner) {
            const double left_value = left.at(row, inner);
            for (std::size_t col = 0; col < right.cols; ++col) {
                output.at(row, col) += left_value * right.at(inner, col);
            }
        }
    }
    return output;
}

std::vector<RowTask> partition_rows(const Scenario& scenario, const Workload& workload) {
    if (workload.left.rows != scenario.rows || workload.left.cols != scenario.inner || workload.right.rows != scenario.inner ||
        workload.right.cols != scenario.cols) {
        throw std::runtime_error("workload does not match scenario dimensions");
    }
    std::vector<RowTask> tasks;
    tasks.reserve(scenario.workers);
    const auto base_rows = workload.left.rows / scenario.workers;
    const auto extra_rows = workload.left.rows % scenario.workers;
    std::size_t row_start{};
    for (std::size_t worker = 0; worker < scenario.workers; ++worker) {
        const auto row_count = base_rows + (worker < extra_rows ? 1U : 0U);
        Matrix slice(row_count, workload.left.cols);
        for (std::size_t row = 0; row < row_count; ++row) {
            for (std::size_t col = 0; col < workload.left.cols; ++col) {
                slice.at(row, col) = workload.left.at(row_start + row, col);
            }
        }
        tasks.push_back({
            .id = scenario.name + "-rows-" + std::to_string(row_start) + "-" + std::to_string(row_count),
            .row_start = row_start,
            .left_rows = std::move(slice),
            .right = workload.right,
        });
        row_start += row_count;
    }
    return tasks;
}

Matrix reassemble_results(
    const std::vector<RowTask>& tasks,
    const std::vector<TaskResult>& results,
    std::size_t total_rows,
    std::size_t output_cols) {
    if (tasks.size() != results.size()) {
        throw std::runtime_error("received result count does not match task count");
    }
    std::unordered_map<std::string, const RowTask*> expected_tasks;
    for (const auto& task : tasks) {
        if (!expected_tasks.emplace(task.id, &task).second) {
            throw std::runtime_error("duplicate task id during reassembly");
        }
    }

    Matrix output(total_rows, output_cols);
    std::vector<bool> written(total_rows, false);
    std::set<std::string> completed;
    for (const auto& result : results) {
        const auto task_it = expected_tasks.find(result.task_id);
        if (task_it == expected_tasks.end() || !completed.insert(result.task_id).second) {
            throw std::runtime_error("unknown or duplicate task result");
        }
        const RowTask& task = *task_it->second;
        if (result.row_start != task.row_start || result.output_rows.rows != task.left_rows.rows ||
            result.output_rows.cols != output_cols || result.row_start + result.output_rows.rows > total_rows) {
            throw std::runtime_error("task result has an invalid row range or matrix shape");
        }
        for (std::size_t row = 0; row < result.output_rows.rows; ++row) {
            const auto target_row = result.row_start + row;
            if (written[target_row]) {
                throw std::runtime_error("overlapping task result rows");
            }
            written[target_row] = true;
            for (std::size_t col = 0; col < output_cols; ++col) {
                output.at(target_row, col) = result.output_rows.at(row, col);
            }
        }
    }
    if (std::find(written.begin(), written.end(), false) != written.end()) {
        throw std::runtime_error("task results did not cover every output row");
    }
    return output;
}

double max_abs_difference(const Matrix& left, const Matrix& right) {
    require_matrix_shape(left);
    require_matrix_shape(right);
    if (left.rows != right.rows || left.cols != right.cols) {
        throw std::runtime_error("cannot compare matrices with different shapes");
    }
    double largest{};
    for (std::size_t index = 0; index < left.values.size(); ++index) {
        largest = std::max(largest, std::abs(left.values[index] - right.values[index]));
    }
    return largest;
}

std::string matrix_checksum(const Matrix& matrix) {
    require_matrix_shape(matrix);
    std::uint64_t hash = 1469598103934665603ULL;
    const auto hash_byte = [&hash](std::uint8_t value) {
        hash ^= value;
        hash *= 1099511628211ULL;
    };
    const auto hash_u64 = [&hash_byte](std::uint64_t value) {
        for (unsigned shift = 0; shift < 64; shift += 8) {
            hash_byte(static_cast<std::uint8_t>((value >> shift) & 0xffU));
        }
    };
    hash_u64(matrix.rows);
    hash_u64(matrix.cols);
    for (const double value : matrix.values) {
        std::uint64_t bits{};
        std::memcpy(&bits, &value, sizeof(bits));
        hash_u64(bits);
    }
    std::ostringstream output;
    output << std::hex << std::setw(16) << std::setfill('0') << hash;
    return output.str();
}

double calculate_heat_score(double cpu_pressure, double queue_pressure, double network_pressure) {
    return 100.0 * (0.50 * clamp_unit(cpu_pressure) + 0.30 * clamp_unit(queue_pressure) +
                    0.20 * clamp_unit(network_pressure));
}

RunOutcome run_local(const Scenario& scenario, RuntimeEventSink event_sink) {
    const Workload workload = load_workload(scenario);
    const auto tasks = partition_rows(scenario, workload);
    if (event_sink) {
        event_sink({.kind = "run.started", .rows = workload.left.rows, .message = "local"});
    }
    const auto started = std::chrono::steady_clock::now();
    std::vector<TaskResult> results;
    std::vector<double> latencies;
    results.reserve(tasks.size());
    latencies.reserve(tasks.size());
    std::uint64_t transfer_bytes{};
    for (std::size_t index = 0; index < tasks.size(); ++index) {
        const std::string worker_id = "local-worker-" + std::to_string(index);
        if (event_sink) {
            event_sink({
                .kind = "task.dispatched",
                .worker_id = worker_id,
                .task_id = tasks[index].id,
                .row_start = tasks[index].row_start,
                .rows = tasks[index].left_rows.rows,
            });
        }
        const auto task_start = std::chrono::steady_clock::now();
        TaskResult result = execute_task(tasks[index], worker_id);
        latencies.push_back(std::chrono::duration_cast<std::chrono::duration<double, std::milli>>(
                               std::chrono::steady_clock::now() - task_start)
                               .count());
        transfer_bytes += task_transfer_bytes(tasks[index], result);
        if (event_sink) {
            event_sink({
                .kind = "task.completed",
                .worker_id = result.worker_id,
                .task_id = result.task_id,
                .row_start = result.row_start,
                .rows = result.output_rows.rows,
            });
        }
        results.push_back(std::move(result));
    }
    auto outcome = finalize_outcome(
        scenario,
        workload,
        tasks,
        results,
        latencies,
        transfer_bytes,
        "local",
        std::chrono::steady_clock::now() - started);
    if (event_sink) {
        event_sink({.kind = "run.completed", .message = outcome.report.success ? "success" : "failure"});
    }
    return outcome;
}

RunOutcome run_coordinator(const Scenario& scenario, std::uint16_t port, RuntimeEventSink event_sink) {
    SocketSystem socket_system;
    const Workload workload = load_workload(scenario);
    const auto tasks = partition_rows(scenario, workload);
    if (event_sink) {
        event_sink({.kind = "run.started", .rows = workload.left.rows, .message = "docker"});
    }
    const auto started = std::chrono::steady_clock::now();
    SocketOwner listener = create_listener(port, scenario.task_timeout_ms);

    std::vector<SocketOwner> worker_sockets;
    std::vector<std::string> worker_ids;
    worker_sockets.reserve(scenario.workers);
    worker_ids.reserve(scenario.workers);
    std::set<std::string> registered_ids;
    for (std::size_t index = 0; index < scenario.workers; ++index) {
        SocketOwner worker = accept_worker(listener.get(), scenario.task_timeout_ms);
        const Frame registration = expect_frame_type(receive_network_frame(worker.get()), MessageType::RegisterWorker);
        const std::string worker_id = decode_register_frame(registration);
        if (worker_id.empty() || !registered_ids.insert(worker_id).second) {
            throw std::runtime_error("worker id is empty or duplicated");
        }
        worker_ids.push_back(worker_id);
        if (event_sink) {
            event_sink({.kind = "worker.registered", .worker_id = worker_id});
        }
        worker_sockets.push_back(std::move(worker));
    }

    std::unordered_map<std::string, std::chrono::steady_clock::time_point> dispatched_at;
    for (std::size_t index = 0; index < tasks.size(); ++index) {
        dispatched_at.emplace(tasks[index].id, std::chrono::steady_clock::now());
        send_network_frame(worker_sockets[index].get(), make_task_frame(tasks[index]));
        if (event_sink) {
            event_sink({
                .kind = "task.dispatched",
                .worker_id = worker_ids[index],
                .task_id = tasks[index].id,
                .row_start = tasks[index].row_start,
                .rows = tasks[index].left_rows.rows,
            });
        }
    }

    std::vector<TaskResult> results;
    std::vector<double> latencies;
    std::uint64_t transfer_bytes{};
    results.reserve(tasks.size());
    latencies.reserve(tasks.size());
    for (std::size_t index = 0; index < worker_sockets.size(); ++index) {
        const Frame response = receive_network_frame(worker_sockets[index].get());
        if (response.type == MessageType::Error) {
            throw std::runtime_error("worker " + worker_ids[index] + " reported: " + decode_error_frame(response));
        }
        TaskResult result = decode_result_frame(expect_frame_type(response, MessageType::TaskResult));
        const auto dispatch_it = dispatched_at.find(result.task_id);
        if (dispatch_it == dispatched_at.end()) {
            throw std::runtime_error("worker returned an unknown task id");
        }
        latencies.push_back(std::chrono::duration_cast<std::chrono::duration<double, std::milli>>(
                               std::chrono::steady_clock::now() - dispatch_it->second)
                               .count());
        transfer_bytes += task_transfer_bytes(tasks[index], result);
        if (event_sink) {
            event_sink({
                .kind = "task.completed",
                .worker_id = result.worker_id,
                .task_id = result.task_id,
                .row_start = result.row_start,
                .rows = result.output_rows.rows,
            });
        }
        results.push_back(std::move(result));
        send_network_frame(worker_sockets[index].get(), {.type = MessageType::Finish, .payload = {}});
    }
    auto outcome = finalize_outcome(
        scenario,
        workload,
        tasks,
        results,
        latencies,
        transfer_bytes,
        "docker",
        std::chrono::steady_clock::now() - started);
    if (event_sink) {
        event_sink({.kind = "run.completed", .message = outcome.report.success ? "success" : "failure"});
    }
    return outcome;
}

void run_worker(const std::string& coordinator_host, std::uint16_t port, const std::string& worker_id, std::uint64_t timeout_ms) {
    SocketSystem socket_system;
    SocketOwner socket = connect_with_retry(coordinator_host, port, timeout_ms);
    send_network_frame(socket.get(), make_register_frame(worker_id));
    try {
        const Frame task_frame = receive_network_frame(socket.get());
        if (task_frame.type == MessageType::Error) {
            throw std::runtime_error(decode_error_frame(task_frame));
        }
        const RowTask task = decode_task_frame(expect_frame_type(task_frame, MessageType::RowTask));
        send_network_frame(socket.get(), make_result_frame(execute_task(task, worker_id)));
        const Frame finish = receive_network_frame(socket.get());
        static_cast<void>(expect_frame_type(finish, MessageType::Finish));
    } catch (const std::exception& error) {
        try {
            send_network_frame(socket.get(), make_error_frame(error.what()));
        } catch (const std::exception&) {
        }
        throw;
    }
}

Frame make_register_frame(const std::string& worker_id) {
    BinaryWriter writer;
    writer.string(worker_id);
    return {.type = MessageType::RegisterWorker, .payload = writer.take()};
}

Frame make_task_frame(const RowTask& task) {
    BinaryWriter writer;
    writer.string(task.id);
    writer.u64(task.row_start);
    writer.matrix(task.left_rows);
    writer.matrix(task.right);
    return {.type = MessageType::RowTask, .payload = writer.take()};
}

Frame make_result_frame(const TaskResult& result) {
    BinaryWriter writer;
    writer.string(result.task_id);
    writer.string(result.worker_id);
    writer.u64(result.row_start);
    writer.matrix(result.output_rows);
    writer.u64(result.compute_ns);
    return {.type = MessageType::TaskResult, .payload = writer.take()};
}

Frame make_error_frame(const std::string& message) {
    BinaryWriter writer;
    writer.string(message);
    return {.type = MessageType::Error, .payload = writer.take()};
}

std::vector<std::uint8_t> encode_frame(const Frame& frame) {
    if (frame.payload.size() > kMaximumFramePayloadBytes) {
        throw std::runtime_error("protocol payload exceeds maximum size");
    }
    BinaryWriter writer;
    writer.u32(kFrameMagic);
    writer.u16(kProtocolVersion);
    writer.u16(static_cast<std::uint16_t>(frame.type));
    writer.u32(static_cast<std::uint32_t>(frame.payload.size()));
    auto bytes = writer.take();
    bytes.insert(bytes.end(), frame.payload.begin(), frame.payload.end());
    return bytes;
}

Frame decode_frame(const std::vector<std::uint8_t>& bytes) {
    if (bytes.size() < kFrameHeaderBytes) {
        throw std::runtime_error("protocol frame is shorter than its header");
    }
    BinaryReader reader(bytes);
    const auto magic = reader.u32();
    const auto version = reader.u16();
    const auto type = reader.u16();
    const auto payload_size = reader.u32();
    if (magic != kFrameMagic || version != kProtocolVersion || payload_size > kMaximumFramePayloadBytes ||
        bytes.size() != kFrameHeaderBytes + payload_size) {
        throw std::runtime_error("invalid protocol frame");
    }
    std::vector<std::uint8_t> payload(bytes.begin() + static_cast<std::ptrdiff_t>(kFrameHeaderBytes), bytes.end());
    return {.type = static_cast<MessageType>(type), .payload = std::move(payload)};
}

std::string decode_register_frame(const Frame& frame) {
    BinaryReader reader(expect_frame_type(frame, MessageType::RegisterWorker).payload);
    std::string worker_id = reader.string();
    reader.require_finished();
    return worker_id;
}

RowTask decode_task_frame(const Frame& frame) {
    BinaryReader reader(expect_frame_type(frame, MessageType::RowTask).payload);
    RowTask task;
    task.id = reader.string();
    task.row_start = reader.u64();
    task.left_rows = reader.matrix();
    task.right = reader.matrix();
    reader.require_finished();
    return task;
}

TaskResult decode_result_frame(const Frame& frame) {
    BinaryReader reader(expect_frame_type(frame, MessageType::TaskResult).payload);
    TaskResult result;
    result.task_id = reader.string();
    result.worker_id = reader.string();
    result.row_start = reader.u64();
    result.output_rows = reader.matrix();
    result.compute_ns = reader.u64();
    reader.require_finished();
    return result;
}

std::string decode_error_frame(const Frame& frame) {
    BinaryReader reader(expect_frame_type(frame, MessageType::Error).payload);
    std::string message = reader.string();
    reader.require_finished();
    return message;
}

std::string report_to_json(const RunReport& report) {
    std::ostringstream json;
    json << "{\n"
         << "  \"scenario\": \"" << json_escape(report.scenario_name) << "\",\n"
         << "  \"seed\": " << report.seed << ",\n"
         << "  \"mode\": \"" << json_escape(report.mode) << "\",\n"
         << "  \"success\": " << (report.success ? "true" : "false") << ",\n"
         << "  \"output_checksum\": \"" << report.output_checksum << "\",\n"
         << "  \"max_abs_error\": " << format_number(report.max_abs_error) << ",\n"
         << "  \"task_count\": " << report.task_count << ",\n"
         << "  \"max_queue_depth\": " << report.max_queue_depth << ",\n"
         << "  \"transfer_bytes\": " << report.transfer_bytes << ",\n"
         << "  \"latency_ms\": {\"min\": " << format_number(report.min_task_latency_ms)
         << ", \"p50\": " << format_number(report.p50_task_latency_ms)
         << ", \"p95\": " << format_number(report.p95_task_latency_ms) << "},\n"
         << "  \"throughput_flops_per_second\": " << format_number(report.throughput_flops_per_second) << ",\n"
         << "  \"heat_score\": " << format_number(report.heat_score) << ",\n"
         << "  \"network\": {\"delay_ms\": " << format_number(report.network.delay_ms)
         << ", \"jitter_ms\": " << format_number(report.network.jitter_ms)
         << ", \"loss_percent\": " << format_number(report.network.loss_percent)
         << ", \"rate_mbit\": " << format_number(report.network.rate_mbit) << "},\n"
         << "  \"workers\": [";
    for (std::size_t index = 0; index < report.workers.size(); ++index) {
        const auto& worker = report.workers[index];
        if (index > 0) {
            json << ",";
        }
        json << "\n    {\"id\": \"" << json_escape(worker.worker_id) << "\", \"tasks\": " << worker.tasks
             << ", \"compute_ns\": " << worker.compute_ns << ", \"utilization\": "
             << format_number(worker.utilization) << "}";
    }
    json << "\n  ],\n  \"task_assignments\": [";
    for (std::size_t index = 0; index < report.task_assignments.size(); ++index) {
        if (index > 0) {
            json << ", ";
        }
        json << "\"" << json_escape(report.task_assignments[index]) << "\"";
    }
    json << "],\n  \"error\": \"" << json_escape(report.error) << "\"\n}\n";
    return json.str();
}

void write_report(const RunReport& report, const std::filesystem::path& path) {
    if (!path.parent_path().empty()) {
        std::filesystem::create_directories(path.parent_path());
    }
    std::ofstream output(path);
    if (!output) {
        throw std::runtime_error("unable to write report: " + path.string());
    }
    output << report_to_json(report);
}

std::string netem_arguments(const Scenario& scenario) {
    std::vector<std::string> arguments;
    if (scenario.network.delay_ms > 0.0) {
        arguments.push_back("delay");
        arguments.push_back(format_netem_number(scenario.network.delay_ms) + "ms");
        if (scenario.network.jitter_ms > 0.0) {
            arguments.push_back(format_netem_number(scenario.network.jitter_ms) + "ms");
        }
    }
    if (scenario.network.loss_percent > 0.0) {
        arguments.push_back("loss");
        arguments.push_back(format_netem_number(scenario.network.loss_percent) + "%");
    }
    if (scenario.network.rate_mbit > 0.0) {
        arguments.push_back("rate");
        arguments.push_back(format_netem_number(scenario.network.rate_mbit) + "mbit");
    }
    if (arguments.empty()) {
        return "none";
    }
    std::ostringstream output;
    for (std::size_t index = 0; index < arguments.size(); ++index) {
        if (index > 0) {
            output << ' ';
        }
        output << arguments[index];
    }
    return output.str();
}

} // namespace distributed_runtime
