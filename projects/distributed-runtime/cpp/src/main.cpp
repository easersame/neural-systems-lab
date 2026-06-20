#include "runtime/runtime.hpp"

#include <exception>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>

namespace {

struct Arguments {
    std::filesystem::path scenario;
    std::filesystem::path report;
    std::filesystem::path event_log;
    std::string mode;
    std::string role;
    std::string coordinator_host{"coordinator"};
    std::string worker_id{"worker"};
    std::uint16_t port{50051};
    bool print_netem{};
};

[[nodiscard]] std::uint16_t parse_port(const std::string& value) {
    const auto parsed = std::stoul(value);
    if (parsed == 0 || parsed > 65535) {
        throw std::runtime_error("port must be between 1 and 65535");
    }
    return static_cast<std::uint16_t>(parsed);
}

[[nodiscard]] Arguments parse_arguments(int argc, char** argv) {
    Arguments arguments;
    for (int index = 1; index < argc; ++index) {
        const std::string option = argv[index];
        if (option == "--scenario" || option == "--report" || option == "--event-log" || option == "--mode" || option == "--role" ||
            option == "--coordinator-host" || option == "--worker-id" || option == "--port") {
            if (index + 1 >= argc) {
                throw std::runtime_error("missing value for " + option);
            }
            const std::string value = argv[++index];
            if (option == "--scenario") {
                arguments.scenario = value;
            } else if (option == "--report") {
                arguments.report = value;
            } else if (option == "--event-log") {
                arguments.event_log = value;
            } else if (option == "--mode") {
                arguments.mode = value;
            } else if (option == "--role") {
                arguments.role = value;
            } else if (option == "--coordinator-host") {
                arguments.coordinator_host = value;
            } else if (option == "--worker-id") {
                arguments.worker_id = value;
            } else {
                arguments.port = parse_port(value);
            }
        } else if (option == "--print-netem") {
            arguments.print_netem = true;
        } else if (option == "--help" || option == "-h") {
            std::cout
                << "Usage: runtime --scenario PATH [--mode local | --role coordinator | --role worker] [options]\n"
                << "  --report PATH             Write JSON report for local/coordinator runs\n"
                << "  --event-log PATH          Append versioned NDJSON runtime events\n"
                << "  --port PORT               Coordinator TCP port (default 50051)\n"
                << "  --coordinator-host HOST   Worker target host (default coordinator)\n"
                << "  --worker-id ID            Worker identity (default worker)\n"
                << "  --print-netem             Print tc netem arguments for the scenario\n";
            std::exit(0);
        } else {
            throw std::runtime_error("unknown option: " + option);
        }
    }

    if (arguments.scenario.empty()) {
        throw std::runtime_error("--scenario is required");
    }
    return arguments;
}

[[nodiscard]] std::string json_escape(const std::string& value) {
    std::string escaped;
    escaped.reserve(value.size());
    for (const char character : value) {
        switch (character) {
        case '\\': escaped += "\\\\"; break;
        case '"': escaped += "\\\""; break;
        case '\n': escaped += "\\n"; break;
        case '\r': escaped += "\\r"; break;
        case '\t': escaped += "\\t"; break;
        default: escaped += character; break;
        }
    }
    return escaped;
}

class EventLog {
public:
    explicit EventLog(const std::filesystem::path& path) {
        if (!path.empty()) {
            std::filesystem::create_directories(path.parent_path());
            stream_.open(path, std::ios::out | std::ios::app);
            if (!stream_) {
                throw std::runtime_error("unable to open event log: " + path.string());
            }
        }
    }

    void emit(const distributed_runtime::RuntimeEvent& event) {
        if (!stream_) {
            return;
        }
        stream_ << "{\"schema_version\":1,\"sequence\":" << ++sequence_
                << ",\"kind\":\"" << json_escape(event.kind) << "\""
                << ",\"worker_id\":\"" << json_escape(event.worker_id) << "\""
                << ",\"task_id\":\"" << json_escape(event.task_id) << "\""
                << ",\"row_start\":" << event.row_start
                << ",\"rows\":" << event.rows
                << ",\"message\":\"" << json_escape(event.message) << "\"}\n";
        stream_.flush();
    }

private:
    std::ofstream stream_;
    std::uint64_t sequence_{};
};

void print_summary(const distributed_runtime::RunReport& report) {
    std::cout << "scenario=" << report.scenario_name << " mode=" << report.mode
              << " success=" << (report.success ? "true" : "false")
              << " checksum=" << report.output_checksum
              << " p95_ms=" << report.p95_task_latency_ms
              << " throughput_flops_per_second=" << report.throughput_flops_per_second
              << " heat=" << report.heat_score << "\n";
    if (!report.error.empty()) {
        std::cerr << "error=" << report.error << "\n";
    }
}

} // namespace

int main(int argc, char** argv) {
    try {
        const Arguments arguments = parse_arguments(argc, argv);
        const auto scenario = distributed_runtime::load_scenario(arguments.scenario);
        EventLog event_log(arguments.event_log);
        const auto emit_event = [&event_log](const distributed_runtime::RuntimeEvent& event) { event_log.emit(event); };

        if (arguments.print_netem) {
            std::cout << distributed_runtime::netem_arguments(scenario) << "\n";
            return 0;
        }

        if (arguments.mode == "local") {
            auto outcome = distributed_runtime::run_local(scenario, emit_event);
            if (!arguments.report.empty()) {
                distributed_runtime::write_report(outcome.report, arguments.report);
            }
            print_summary(outcome.report);
            return outcome.report.success ? 0 : 1;
        }

        if (arguments.role == "coordinator") {
            auto outcome = distributed_runtime::run_coordinator(scenario, arguments.port, emit_event);
            if (!arguments.report.empty()) {
                distributed_runtime::write_report(outcome.report, arguments.report);
            }
            print_summary(outcome.report);
            return outcome.report.success ? 0 : 1;
        }

        if (arguments.role == "worker") {
            distributed_runtime::run_worker(
                arguments.coordinator_host,
                arguments.port,
                arguments.worker_id,
                scenario.task_timeout_ms);
            return 0;
        }

        throw std::runtime_error("choose --mode local, --role coordinator, or --role worker");
    } catch (const std::exception& error) {
        std::cerr << "runtime error: " << error.what() << "\n";
        return 1;
    }
}
