#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: CMakeLists.txt
# @description: CMake build specification for the KiloCW static C++20 OrdnanceBus client library (kilocw_bus_client) with optional compile-time ZeroMQ IPC integration.
# @andMore: Part of clients/kilocw (OrdnanceOS). Controlled by ENABLE_ORDNANCE_BUS (ON by default): links libzmq, POSIX Threads, and optional nlohmann_json when enabled; compiles cleanly as a zero-dependency stub when disabled. Enforces -std=c++20 -Wall -Wextra -Werror. Offline-first, GPLv3.
#==========================================

# @brief Minimum CMake version and project metadata for the KiloCW OrdnanceBus client.
cmake_minimum_required(VERSION 3.18)
project(kilocw-ordnance-bus VERSION 0.1.0 LANGUAGES CXX)

# @brief Feature toggle enabling ZeroMQ UDS connectivity to ordnanced.
# @note Set -DENABLE_ORDNANCE_BUS=OFF for standalone KiloCW builds without libzmq/nlohmann_json.
option(ENABLE_ORDNANCE_BUS "Enable native OrdnanceBus (ZeroMQ UDS) integration" ON)

# @brief Enforce strict ISO C++20 without compiler extensions.
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# @brief Build static library exposing kilocw::OrdnanceBusClient under strict warning hygiene.
add_library(kilocw_bus_client STATIC core/bus_client.cpp)
target_include_directories(kilocw_bus_client PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_compile_options(kilocw_bus_client PRIVATE -Wall -Wextra -Werror)

# @brief Attach libzmq, Threads, and nlohmann/json dependencies when ENABLE_ORDNANCE_BUS is ON.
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
