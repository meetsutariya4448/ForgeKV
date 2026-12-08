#include "forgekv/network/tcp.hpp"

#include <atomic>
#include <charconv>
#include <chrono>
#include <csignal>
#include <cstddef>
#include <exception>
#include <iostream>
#include <limits>
#include <set>
#include <string>
#include <string_view>
#include <thread>

namespace {
volatile std::sig_atomic_t stop_requested = 0;
void handle_signal(int) { stop_requested = 1; }

std::uint16_t parse_port(const std::string& text) {
    unsigned value = 0;
    const auto result = std::from_chars(text.data(), text.data() + text.size(), value);
    if (result.ec != std::errc{} || result.ptr != text.data() + text.size() || value > 65535U) {
        throw std::invalid_argument("invalid port: " + text);
    }
    return static_cast<std::uint16_t>(value);
}

std::size_t parse_positive_size(const std::string& text, std::string_view name) {
    std::size_t value = 0;
    const auto result = std::from_chars(text.data(), text.data() + text.size(), value);
    if (result.ec != std::errc{} || result.ptr != text.data() + text.size() || value == 0) {
        throw std::invalid_argument("invalid " + std::string(name) + ": " + text);
    }
    return value;
}

forgekv::storage::DurabilityMode parse_durability(std::string_view text) {
    if (text == "always") return forgekv::storage::DurabilityMode::kAlways;
    if (text == "periodic") return forgekv::storage::DurabilityMode::kPeriodic;
    if (text == "none") return forgekv::storage::DurabilityMode::kNone;
    throw std::invalid_argument("invalid durability mode: " + std::string(text));
}

std::string_view durability_name(forgekv::storage::DurabilityMode mode) {
    switch (mode) {
        case forgekv::storage::DurabilityMode::kAlways:
            return "always";
        case forgekv::storage::DurabilityMode::kPeriodic:
            return "periodic";
        case forgekv::storage::DurabilityMode::kNone:
            return "none";
    }
    return "unknown";
}

void print_usage(std::ostream& output) {
    output << "usage: forgekv-server [--host ADDRESS] [--port PORT] [--data PATH] "
                 "[--workers COUNT] [--queue-capacity COUNT] "
                 "[--max-connections COUNT] [--index-shards COUNT] "
                 "[--io-timeout-ms COUNT] "
                 "[--durability always|periodic|none] [--sync-interval-ms COUNT] "
                 "[--segment-max-bytes COUNT] [--compaction-min-segments COUNT] "
                 "[--no-background-compaction]\n";
}
}  // namespace

int main(int argc, char** argv) {
    if (argc == 2) {
        const std::string_view flag = argv[1];
        if (flag == "--help" || flag == "-h") {
            print_usage(std::cout);
            return 0;
        }
    }
    forgekv::network::ServerConfig config;
    try {
        std::set<std::string> seen_options;
        for (int index = 1; index < argc; ++index) {
            const std::string argument = argv[index];
            if (!seen_options.insert(argument).second) {
                throw std::invalid_argument("duplicate server option: " + argument);
            }
            const auto next_value = [&]() -> const char* {
                if (index + 1 == argc || std::string_view(argv[index + 1]).starts_with("--")) {
                    throw std::invalid_argument("missing value for server option: " + argument);
                }
                return argv[++index];
            };
            if (argument == "--host") config.bind_address = next_value();
            else if (argument == "--port") config.port = parse_port(next_value());
            else if (argument == "--data") config.database_directory = next_value();
            else if (argument == "--workers") {
                config.worker_count = parse_positive_size(next_value(), "worker count");
            } else if (argument == "--queue-capacity") {
                config.queue_capacity = parse_positive_size(next_value(), "queue capacity");
            } else if (argument == "--max-connections") {
                config.max_connections = parse_positive_size(next_value(), "connection limit");
            } else if (argument == "--index-shards") {
                config.index_shards = parse_positive_size(next_value(), "index shard count");
            } else if (argument == "--io-timeout-ms") {
                const std::size_t milliseconds =
                    parse_positive_size(next_value(), "I/O timeout");
                if (milliseconds > static_cast<std::size_t>(
                                       std::numeric_limits<std::chrono::milliseconds::rep>::max())) {
                    throw std::invalid_argument("I/O timeout is too large");
                }
                config.io_timeout = std::chrono::milliseconds{
                    static_cast<std::chrono::milliseconds::rep>(milliseconds)};
            } else if (argument == "--durability") {
                config.durability = parse_durability(next_value());
            } else if (argument == "--sync-interval-ms") {
                const std::size_t milliseconds =
                    parse_positive_size(next_value(), "sync interval");
                if (milliseconds > static_cast<std::size_t>(
                                       std::numeric_limits<std::chrono::milliseconds::rep>::max())) {
                    throw std::invalid_argument("sync interval is too large");
                }
                config.sync_interval = std::chrono::milliseconds{
                    static_cast<std::chrono::milliseconds::rep>(milliseconds)};
            } else if (argument == "--segment-max-bytes") {
                config.segment_max_bytes = parse_positive_size(next_value(), "segment size");
            } else if (argument == "--compaction-min-segments") {
                config.compaction_min_segments =
                    parse_positive_size(next_value(), "compaction threshold");
            } else if (argument == "--no-background-compaction") {
                config.background_compaction = false;
            } else {
                print_usage(std::cerr);
                return 2;
            }
        }
        forgekv::network::TcpServer server(config);
        std::signal(SIGINT, handle_signal);
        std::signal(SIGTERM, handle_signal);
        std::cout << "ForgeKV listening on " << config.bind_address << ':' << server.port()
                  << " using " << config.database_directory << " (workers=" << config.worker_count
                  << ", queue=" << config.queue_capacity
                  << ", connections=" << config.max_connections
                  << ", shards=" << config.index_shards
                  << ", io_timeout_ms=" << config.io_timeout.count()
                  << ", durability=" << durability_name(config.durability)
                  << ", sync_ms=" << config.sync_interval.count()
                  << ", segment_bytes=" << config.segment_max_bytes
                  << ", compaction_threshold=" << config.compaction_min_segments
                  << ", background_compaction=" << std::boolalpha
                  << config.background_compaction << ')' << std::endl;
        std::atomic_bool finished = false;
        std::exception_ptr server_error;
        std::jthread thread([&](std::stop_token token) {
            try { server.serve(token); }
            catch (...) { server_error = std::current_exception(); }
            finished.store(true);
        });
        while (stop_requested == 0 && !finished.load()) {
            std::this_thread::sleep_for(std::chrono::milliseconds(50));
        }
        thread.request_stop();
        thread.join();
        if (server_error) std::rethrow_exception(server_error);
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "forgekv-server: " << error.what() << '\n';
        return 1;
    }
}
