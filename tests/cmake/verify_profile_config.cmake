execute_process(
    COMMAND
        "${CMAKE_COMMAND}" -E env
        "FORGEKV_PROFILE_RUN_ID=../outside-evidence"
        /bin/sh "${PROFILE_RUNNER}"
    RESULT_VARIABLE run_id_result
    OUTPUT_VARIABLE run_id_output
    ERROR_VARIABLE run_id_error
)
if(run_id_result EQUAL 0)
    message(FATAL_ERROR "profile runner accepted a path-traversing run id")
endif()
if(NOT run_id_error MATCHES "FORGEKV_PROFILE_RUN_ID must be a safe filename component")
    message(FATAL_ERROR
        "profile runner reported an unexpected run-id error: ${run_id_output}${run_id_error}")
endif()

execute_process(
    COMMAND
        "${CMAKE_COMMAND}" -E env
        "FORGEKV_PROFILE_PORT=70000"
        /bin/sh "${PROFILE_RUNNER}"
    RESULT_VARIABLE port_result
    OUTPUT_VARIABLE port_output
    ERROR_VARIABLE port_error
)
if(port_result EQUAL 0)
    message(FATAL_ERROR "profile runner accepted an invalid TCP port")
endif()
if(NOT port_error MATCHES "FORGEKV_PROFILE_PORT must be an integer from 1 to 65535")
    message(FATAL_ERROR
        "profile runner reported an unexpected port error: ${port_output}${port_error}")
endif()

execute_process(
    COMMAND
        "${CMAKE_COMMAND}" -E env
        "FORGEKV_PROFILE_PORT=017431"
        /bin/sh "${PROFILE_RUNNER}"
    RESULT_VARIABLE noncanonical_port_result
    OUTPUT_VARIABLE noncanonical_port_output
    ERROR_VARIABLE noncanonical_port_error
)
if(noncanonical_port_result EQUAL 0)
    message(FATAL_ERROR "profile runner accepted a noncanonical TCP port")
endif()
if(NOT noncanonical_port_error MATCHES "FORGEKV_PROFILE_PORT must be an integer from 1 to 65535")
    message(FATAL_ERROR
        "profile runner reported an unexpected noncanonical port error: "
        "${noncanonical_port_output}${noncanonical_port_error}")
endif()

execute_process(
    COMMAND
        "${CMAKE_COMMAND}" -E env
        "FORGEKV_PROFILE_DURATION=08"
        /bin/sh "${PROFILE_RUNNER}"
    RESULT_VARIABLE duration_result
    OUTPUT_VARIABLE duration_output
    ERROR_VARIABLE duration_error
)
if(duration_result EQUAL 0)
    message(FATAL_ERROR "profile runner accepted a noncanonical duration")
endif()
if(NOT duration_error MATCHES "must be canonical positive integers")
    message(FATAL_ERROR
        "profile runner reported an unexpected duration error: "
        "${duration_output}${duration_error}")
endif()

execute_process(
    COMMAND
        "${CMAKE_COMMAND}" -E env
        "FORGEKV_PERF=/definitely/missing/forgekv-perf"
        /bin/sh "${PROFILE_RUNNER}"
    RESULT_VARIABLE perf_result
    OUTPUT_VARIABLE perf_output
    ERROR_VARIABLE perf_error
)
if(perf_result EQUAL 0)
    message(FATAL_ERROR "profile runner accepted a missing configured profiler")
endif()
if(NOT perf_error MATCHES "FORGEKV_PERF must name an executable profiler")
    message(FATAL_ERROR
        "profile runner reported an unexpected profiler error: ${perf_output}${perf_error}")
endif()

set(profile_test_root "${CMAKE_CURRENT_BINARY_DIR}/profile-output-reservation")
set(fake_bin "${profile_test_root}/bin")
set(fake_build "${profile_test_root}/build")
set(output_dir "${profile_test_root}/evidence")
file(REMOVE_RECURSE "${profile_test_root}")
file(MAKE_DIRECTORY "${fake_bin}" "${fake_build}" "${output_dir}")
file(WRITE "${fake_bin}/uname" "#!/bin/sh\necho Linux\n")
execute_process(COMMAND chmod +x "${fake_bin}/uname")
foreach(binary forgekv-server forgekv-bench forgekv-cli)
    file(WRITE "${fake_build}/${binary}" "#!/bin/sh\nexit 0\n")
    execute_process(COMMAND chmod +x "${fake_build}/${binary}")
endforeach()
file(WRITE "${fake_build}/CMakeCache.txt" "CMAKE_BUILD_TYPE:STRING=Release\n")

execute_process(
    COMMAND
        "${CMAKE_COMMAND}" -E env
        "PATH=${fake_bin}:$ENV{PATH}"
        "FORGEKV_PROFILE_BUILD_DIR=${fake_build}"
        "FORGEKV_PROFILE_OUTPUT_DIR=${output_dir}"
        /bin/sh "${PROFILE_RUNNER}"
    RESULT_VARIABLE output_result
    OUTPUT_VARIABLE output_output
    ERROR_VARIABLE output_error
)
if(output_result EQUAL 0)
    message(FATAL_ERROR "profile runner reused an existing output directory")
endif()
if(NOT output_error MATCHES "refusing to overwrite profiling output")
    message(FATAL_ERROR
        "profile runner reported an unexpected output error: ${output_output}${output_error}")
endif()

file(WRITE "${fake_bin}/perf" "#!/bin/sh\nexit 1\n")
file(WRITE "${fake_bin}/timeout" "#!/bin/sh\nshift\nexec \"$@\"\n")
file(WRITE "${fake_bin}/strace" [=[#!/bin/sh
while [ "$1" != "-o" ]; do shift; done
printf 'partial summary\n' > "$2"
exit "$STRACE_TEST_STATUS"
]=])
execute_process(COMMAND chmod +x "${fake_bin}/perf" "${fake_bin}/timeout" "${fake_bin}/strace")

set(archive_scripts "${profile_test_root}/source-archive/scripts")
file(MAKE_DIRECTORY "${archive_scripts}")
file(COPY "${PROFILE_RUNNER}" DESTINATION "${archive_scripts}")
get_filename_component(profile_runner_name "${PROFILE_RUNNER}" NAME)

foreach(tracer_exit IN ITEMS 1 124)
    set(nested_output "${profile_test_root}/nested/evidence/run-${tracer_exit}")
    execute_process(
        COMMAND
            "${CMAKE_COMMAND}" -E env
            "PATH=${fake_bin}:$ENV{PATH}"
            "TMPDIR=${profile_test_root}"
            "FORGEKV_PROFILE_BUILD_DIR=${fake_build}"
            "FORGEKV_PROFILE_OUTPUT_DIR=${nested_output}"
            "FORGEKV_PERF=${fake_bin}/perf"
            "STRACE_TEST_STATUS=${tracer_exit}"
            /bin/sh "${archive_scripts}/${profile_runner_name}"
        RESULT_VARIABLE nested_result
        OUTPUT_VARIABLE nested_output_text
        ERROR_VARIABLE nested_error
    )
    if(NOT nested_result EQUAL 0)
        message(FATAL_ERROR
            "profile runner rejected a nested output path: ${nested_output_text}${nested_error}")
    endif()

    set(expected_status "failed")
    if(tracer_exit EQUAL 124)
        set(expected_status "recorded")
    endif()
    file(STRINGS "${nested_output}/metadata.txt" strace_status REGEX "^strace=")
    if(NOT strace_status STREQUAL "strace=${expected_status}")
        message(FATAL_ERROR
            "profile runner mislabeled strace exit ${tracer_exit}: ${strace_status}")
    endif()
endforeach()

file(STRINGS "${nested_output}/metadata.txt" provenance REGEX "^(git_sha|working_tree_dirty)=")
if(NOT provenance STREQUAL "git_sha=unknown;working_tree_dirty=true")
    message(FATAL_ERROR "profile runner reported misleading archive provenance: ${provenance}")
endif()
