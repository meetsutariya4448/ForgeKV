execute_process(
    COMMAND "${CLI}" 127.0.0.1 0 GET ""
    RESULT_VARIABLE result
    OUTPUT_VARIABLE output
    ERROR_VARIABLE error
)
if(NOT result EQUAL 1 OR NOT error MATCHES "invalid key or value for GET")
    message(FATAL_ERROR "CLI failed to reject an empty key before using the endpoint: ${result}: ${output}${error}")
endif()

execute_process(
    COMMAND "${CLI}" 127.0.0.1 0 PING
    RESULT_VARIABLE result
    OUTPUT_VARIABLE output
    ERROR_VARIABLE error
)
if(NOT result EQUAL 1 OR NOT error MATCHES "invalid port: 0")
    message(FATAL_ERROR "CLI failed to reject destination port zero: ${result}: ${output}${error}")
endif()
