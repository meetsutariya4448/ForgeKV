include(FetchContent)

option(FORGEKV_USE_SYSTEM_GTEST "Use a preinstalled GoogleTest package" OFF)

if(FORGEKV_USE_SYSTEM_GTEST)
    find_package(GTest CONFIG REQUIRED)
else()
    message(STATUS "Fetching pinned GoogleTest v1.15.2 (b514bdc)")
    FetchContent_Declare(
        googletest
        GIT_REPOSITORY https://github.com/google/googletest.git
        GIT_TAG b514bdc898e2951020cbdca1304b75f5950d1f59
        GIT_SHALLOW TRUE
    )
    set(INSTALL_GTEST OFF CACHE BOOL "" FORCE)
    FetchContent_MakeAvailable(googletest)
endif()

add_executable(
    forgekv_unit_tests
    integration/network_test.cpp
    integration/storage_engine_test.cpp
    stress/reference_model_test.cpp
    unit/benchmark/output_test.cpp
    unit/cluster/hash_ring_test.cpp
    unit/cluster/replication_test.cpp
    unit/concurrency/worker_pool_test.cpp
    unit/index/sharded_index_test.cpp
    unit/protocol/frame_test.cpp
    unit/storage/record_test.cpp
    unit/version_test.cpp
)
target_compile_features(forgekv_unit_tests PRIVATE cxx_std_20)
target_link_libraries(
    forgekv_unit_tests
    PRIVATE
        ForgeKV::forgekv
        GTest::gtest_main
        forgekv_warnings
        forgekv_sanitizers
)

add_executable(forgekv_crash_writer helpers/crash_writer.cpp)
target_compile_features(forgekv_crash_writer PRIVATE cxx_std_20)
target_link_libraries(
    forgekv_crash_writer
    PRIVATE ForgeKV::forgekv forgekv_warnings forgekv_sanitizers
)
add_dependencies(forgekv_unit_tests forgekv_crash_writer)

add_executable(forgekv_lock_holder helpers/lock_holder.cpp)
target_compile_features(forgekv_lock_holder PRIVATE cxx_std_20)
target_link_libraries(
    forgekv_lock_holder
    PRIVATE ForgeKV::forgekv forgekv_warnings forgekv_sanitizers
)
add_dependencies(forgekv_unit_tests forgekv_lock_holder)
target_compile_definitions(
    forgekv_unit_tests
    PRIVATE
        FORGEKV_CRASH_WRITER_PATH="$<TARGET_FILE:forgekv_crash_writer>"
        FORGEKV_LOCK_HOLDER_PATH="$<TARGET_FILE:forgekv_lock_holder>"
)

include(GoogleTest)
set(FORGEKV_TEST_TIMEOUT_SECONDS 30)
gtest_discover_tests(
    forgekv_unit_tests
    DISCOVERY_MODE PRE_TEST
    DISCOVERY_TIMEOUT 15
    PROPERTIES TIMEOUT ${FORGEKV_TEST_TIMEOUT_SECONDS}
)

add_test(
    NAME ForgeKVBenchTest.RejectsDurationOutsideChronoRange
    COMMAND
        ${CMAKE_COMMAND}
        "-DBENCHMARK=$<TARGET_FILE:forgekv-bench>"
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_benchmark_duration.cmake
)

add_test(
    NAME ForgeKVBenchTest.RejectsMalformedShardLists
    COMMAND
        ${CMAKE_COMMAND}
        "-DBENCHMARK=$<TARGET_FILE:forgekv-bench>"
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_benchmark_shards.cmake
)
add_test(
    NAME ForgeKVBenchTest.RejectsUnsafeRunIds
    COMMAND
        ${CMAKE_COMMAND}
        "-DMATRIX_RUNNER=${CMAKE_SOURCE_DIR}/scripts/run-benchmark-matrix.sh"
        "-DBUILD_DIR=$<TARGET_FILE_DIR:forgekv-bench>"
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_benchmark_run_id.cmake
)
add_test(
    NAME ForgeKVBenchTest.RejectsInvalidMatrixConfiguration
    COMMAND
        ${CMAKE_COMMAND}
        "-DMATRIX_RUNNER=${CMAKE_SOURCE_DIR}/scripts/run-benchmark-matrix.sh"
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_benchmark_matrix_config.cmake
)
add_test(
    NAME ForgeKVBenchTest.RejectsInvalidM3ContentionConfiguration
    COMMAND
        ${CMAKE_COMMAND}
        "-DM3_RUNNER=${CMAKE_SOURCE_DIR}/scripts/run-m3-contention-benchmark.sh"
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_m3_contention_config.cmake
)
add_test(
    NAME ForgeKVBenchTest.RejectsInvalidProfileConfiguration
    COMMAND
        ${CMAKE_COMMAND}
        "-DPROFILE_RUNNER=${CMAKE_SOURCE_DIR}/scripts/profile-read-heavy.sh"
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_profile_config.cmake
)
add_test(
    NAME ForgeKVBenchTest.ValidatesSummaryMetadata
    COMMAND
        ${CMAKE_COMMAND}
        "-DSUMMARY_SCRIPT=${CMAKE_SOURCE_DIR}/scripts/summarize-benchmark.py"
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_benchmark_summary.cmake
)
add_test(
    NAME ForgeKVBenchTest.RejectsPreloadRequestIdExhaustion
    COMMAND
        ${CMAKE_COMMAND}
        "-DBENCHMARK=$<TARGET_FILE:forgekv-bench>"
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_benchmark_request_ids.cmake
)
add_test(
    NAME ForgeKVBenchTest.RejectsOverflowingContentionOperationCount
    COMMAND
        ${CMAKE_COMMAND}
        "-DBENCHMARK=$<TARGET_FILE:forgekv-bench>"
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_benchmark_operations.cmake
)
add_test(
    NAME ForgeKVBenchTest.RejectsUnsupportedThreadCounts
    COMMAND
        ${CMAKE_COMMAND}
        "-DBENCHMARK=$<TARGET_FILE:forgekv-bench>"
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_benchmark_threads.cmake
)
add_test(
    NAME ForgeKVBenchTest.RejectsEmptyOutputPrefix
    COMMAND
        ${CMAKE_COMMAND}
        "-DBENCHMARK=$<TARGET_FILE:forgekv-bench>"
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_benchmark_output.cmake
)
add_test(
    NAME ForgeKVBenchTest.RejectsDuplicateOptions
    COMMAND
        ${CMAKE_COMMAND}
        "-DBENCHMARK=$<TARGET_FILE:forgekv-bench>"
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_benchmark_duplicate_options.cmake
)
add_test(
    NAME ForgeKVBenchTest.ContentionCompletes
    COMMAND
        ${CMAKE_COMMAND}
        "-DBENCHMARK=$<TARGET_FILE:forgekv-bench>"
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_contention_completes.cmake
)
add_test(
    NAME ForgeKVBenchTest.RejectsWarmupWithoutPreload
    COMMAND
        ${CMAKE_COMMAND}
        "-DBENCHMARK=$<TARGET_FILE:forgekv-bench>"
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_benchmark_warmup.cmake
)
add_test(
    NAME ForgeKVBenchTest.RejectsUnknownDurabilityLabels
    COMMAND
        ${CMAKE_COMMAND}
        "-DBENCHMARK=$<TARGET_FILE:forgekv-bench>"
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_benchmark_durability.cmake
)
add_test(
    NAME ForgeKVServerTest.RejectsDuplicateOptions
    COMMAND
        ${CMAKE_COMMAND}
        "-DSERVER=$<TARGET_FILE:forgekv-server>"
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_server_duplicate_options.cmake
)
add_test(NAME ForgeKVServerTest.HelpDoesNotStartServer COMMAND forgekv-server --help)
add_test(
    NAME ForgeKVServerTest.ReportsAssignedPortThroughPipe
    COMMAND python3 ${CMAKE_CURRENT_SOURCE_DIR}/python/verify_server_startup.py
        $<TARGET_FILE:forgekv-server> $<TARGET_FILE:forgekv-cli>
)
add_test(NAME ForgeKVCliTest.HelpDoesNotRequireEndpoint COMMAND forgekv-cli --help)
add_test(
    NAME ForgeKVCliTest.RejectsInvalidRequestsBeforeConnecting
    COMMAND
        ${CMAKE_COMMAND}
        "-DCLI=$<TARGET_FILE:forgekv-cli>"
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_cli_request.cmake
)
add_test(
    NAME ForgeKVScenarioTest.CleansUpFailedLaunch
    COMMAND
        ${CMAKE_COMMAND}
        "-DOVERLOAD_SCRIPT=${CMAKE_SOURCE_DIR}/scripts/run-overload-scenario.py"
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/verify_overload_cleanup.cmake
)
add_test(
    NAME ForgeKVScenarioTest.ValidatesPingResponses
    COMMAND python3 ${CMAKE_CURRENT_SOURCE_DIR}/python/test_overload_scenario.py
)
add_test(
    NAME ForgeKVBenchTest.ValidatesContentionEvidence
    COMMAND python3 ${CMAKE_CURRENT_SOURCE_DIR}/python/test_contention_output_validator.py
)
add_test(
    NAME ForgeKVBenchTest.IdentifiesBuildProvenance
    COMMAND python3 ${CMAKE_CURRENT_SOURCE_DIR}/python/verify_build_metadata.py
        "${CMAKE_COMMAND}" "${CMAKE_SOURCE_DIR}/cmake/GenerateBuildMetadata.cmake"
)
if(CMAKE_BUILD_TYPE STREQUAL "Release" AND EXISTS "${CMAKE_SOURCE_DIR}/.git")
    add_test(
        NAME ForgeKVBenchTest.PublishesRealContentionEvidence
        COMMAND python3
            ${CMAKE_CURRENT_SOURCE_DIR}/python/verify_contention_runner.py
            ${CMAKE_SOURCE_DIR}/scripts/run-m3-contention-benchmark.sh
            $<TARGET_FILE_DIR:forgekv-bench>
    )
    set_tests_properties(
        ForgeKVBenchTest.PublishesRealContentionEvidence
        PROPERTIES TIMEOUT ${FORGEKV_TEST_TIMEOUT_SECONDS}
    )
endif()
set_tests_properties(
    ForgeKVBenchTest.RejectsDurationOutsideChronoRange
    ForgeKVBenchTest.RejectsMalformedShardLists
    ForgeKVBenchTest.RejectsUnsafeRunIds
    ForgeKVBenchTest.RejectsInvalidMatrixConfiguration
    ForgeKVBenchTest.RejectsInvalidM3ContentionConfiguration
    ForgeKVBenchTest.RejectsInvalidProfileConfiguration
    ForgeKVBenchTest.ValidatesSummaryMetadata
    ForgeKVBenchTest.RejectsPreloadRequestIdExhaustion
    ForgeKVBenchTest.RejectsOverflowingContentionOperationCount
    ForgeKVBenchTest.RejectsUnsupportedThreadCounts
    ForgeKVBenchTest.RejectsEmptyOutputPrefix
    ForgeKVBenchTest.RejectsDuplicateOptions
    ForgeKVBenchTest.ContentionCompletes
    ForgeKVBenchTest.RejectsWarmupWithoutPreload
    ForgeKVBenchTest.RejectsUnknownDurabilityLabels
    ForgeKVServerTest.RejectsDuplicateOptions
    ForgeKVServerTest.HelpDoesNotStartServer
    ForgeKVServerTest.ReportsAssignedPortThroughPipe
    ForgeKVCliTest.HelpDoesNotRequireEndpoint
    ForgeKVCliTest.RejectsInvalidRequestsBeforeConnecting
    ForgeKVScenarioTest.CleansUpFailedLaunch
    ForgeKVScenarioTest.ValidatesPingResponses
    ForgeKVBenchTest.ValidatesContentionEvidence
    ForgeKVBenchTest.IdentifiesBuildProvenance
    PROPERTIES TIMEOUT ${FORGEKV_TEST_TIMEOUT_SECONDS}
)

if(FORGEKV_BUILD_FUZZERS)
    if(NOT CMAKE_CXX_COMPILER_ID MATCHES "AppleClang|Clang")
        message(FATAL_ERROR "ForgeKV fuzz targets currently require Clang and libFuzzer")
    endif()

    add_executable(fuzz_record_decoder fuzz/record_decoder_fuzz.cpp)
    target_compile_features(fuzz_record_decoder PRIVATE cxx_std_20)
    target_compile_options(fuzz_record_decoder PRIVATE -fsanitize=fuzzer)
    target_link_options(fuzz_record_decoder PRIVATE -fsanitize=fuzzer)
    target_link_libraries(
        fuzz_record_decoder
        PRIVATE ForgeKV::forgekv forgekv_warnings forgekv_sanitizers
    )

    add_executable(fuzz_frame_parser fuzz/frame_parser_fuzz.cpp)
    target_compile_features(fuzz_frame_parser PRIVATE cxx_std_20)
    target_compile_options(fuzz_frame_parser PRIVATE -fsanitize=fuzzer)
    target_link_options(fuzz_frame_parser PRIVATE -fsanitize=fuzzer)
    target_link_libraries(
        fuzz_frame_parser
        PRIVATE ForgeKV::forgekv forgekv_warnings forgekv_sanitizers
    )
endif()

add_test(
    NAME ForgeKVBenchTest.MatrixRunnerCleansScratchOnFailure
    COMMAND python3 ${CMAKE_CURRENT_SOURCE_DIR}/python/verify_matrix_runner.py
        ${CMAKE_SOURCE_DIR}/scripts/run-benchmark-matrix.sh
)
