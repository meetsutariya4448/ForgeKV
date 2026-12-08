execute_process(
    COMMAND "${SERVER}" --workers 1 --workers 2
    RESULT_VARIABLE value_result
    OUTPUT_VARIABLE value_output
    ERROR_VARIABLE value_error
)
if(value_result EQUAL 0)
    message(FATAL_ERROR "server accepted a duplicate valued option")
endif()
if(NOT value_error MATCHES "duplicate server option: --workers")
    message(FATAL_ERROR "server reported an unexpected error: ${value_output}${value_error}")
endif()

execute_process(
    COMMAND "${SERVER}" --no-background-compaction --no-background-compaction
    RESULT_VARIABLE flag_result
    OUTPUT_VARIABLE flag_output
    ERROR_VARIABLE flag_error
)
if(flag_result EQUAL 0)
    message(FATAL_ERROR "server accepted a duplicate flag")
endif()
if(NOT flag_error MATCHES "duplicate server option: --no-background-compaction")
    message(FATAL_ERROR "server reported an unexpected error: ${flag_output}${flag_error}")
endif()

execute_process(
    COMMAND "${SERVER}" --port 0 --data --no-background-compaction
    WORKING_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}"
    RESULT_VARIABLE missing_result
    OUTPUT_VARIABLE missing_output
    ERROR_VARIABLE missing_error
    TIMEOUT 2
)
if(NOT missing_result STREQUAL "1" OR NOT missing_error MATCHES "missing value for server option: --data")
    message(FATAL_ERROR
        "server did not diagnose the missing data directory: ${missing_result}: ${missing_output}${missing_error}")
endif()
