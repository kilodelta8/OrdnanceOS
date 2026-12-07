cmake_minimum_required(VERSION 3.18)
project(kilocw-ordnance-bus VERSION 0.1.0 LANGUAGES CXX)

option(ENABLE_ORDNANCE_BUS "Enable native OrdnanceBus (ZeroMQ UDS) integration" ON)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_library(kilocw_bus_client STATIC core/bus_client.cpp)
target_include_directories(kilocw_bus_client PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_compile_options(kilocw_bus_client PRIVATE -Wall -Wextra -Werror)

if(ENABLE_ORDNANCE_BUS)
    find_package(Threads REQUIRED)
    find_package(PkgConfig REQUIRED)
    pkg_check_modules(ZMQ REQUIRED IMPORTED_TARGET libzmq)
    find_package(nlohmann_json QUIET)

    target_compile_definitions(kilocw_bus_client PUBLIC ENABLE_ORDNANCE_BUS=1)
    target_link_libraries(kilocw_bus_client PUBLIC PkgConfig::ZMQ Threads::Threads)
    if(nlohmann_json_FOUND)
        target_link_libraries(kilocw_bus_client PUBLIC nlohmann_json::nlohmann_json)
    endif()
endif()
