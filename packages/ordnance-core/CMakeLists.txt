#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: CMakeLists.txt
# @description: CMake build specification for the OrdnanceBus C++20 daemon (ordnanced) and CLI control tool (ordnance-ctl).
# @andMore: Part of packages/ordnance-core (OrdnanceOS). Enforces strict C++20 (-Wall -Wextra -Werror), links libzmq via pkg-config and POSIX Threads, supports header-only nlohmann/json, and installs binaries into CMAKE_INSTALL_BINDIR for debhelper packaging. Offline-first, GPLv3.
#==========================================

# @brief Minimum CMake version and project metadata for ordnance-core-bus.
cmake_minimum_required(VERSION 3.18)
project(ordnance-core-bus VERSION 0.2.0 LANGUAGES CXX)

# @brief Enforce ISO C++20 without compiler-specific extensions.
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# @brief Locate required threading, ZeroMQ (libzmq), and optional CMake nlohmann_json targets.
# @note On Debian/Ubuntu systems without a CMake config for nlohmann-json3-dev, the header
#       is resolved directly from standard system include paths (/usr/include/nlohmann/json.hpp).
find_package(Threads REQUIRED)
find_package(PkgConfig REQUIRED)
pkg_check_modules(ZMQ REQUIRED IMPORTED_TARGET libzmq)

find_package(nlohmann_json QUIET)

# @brief Build ordnanced: ZeroMQ UDS IPC broker, EMCON controller, and inotify config watcher.
# @warning Warnings are treated as errors (-Wall -Wextra -Werror) to keep daemon code clean.
add_executable(ordnanced src/ordnanced.cpp)
target_compile_options(ordnanced PRIVATE -Wall -Wextra -Werror)
target_link_libraries(ordnanced PRIVATE PkgConfig::ZMQ Threads::Threads)
if(nlohmann_json_FOUND)
    target_link_libraries(ordnanced PRIVATE nlohmann_json::nlohmann_json)
endif()

# @brief Build ordnance-ctl: CLI utility for monitor, pub, emcon, status, panic-arm, and theme commands.
add_executable(ordnance-ctl src/ordnance-ctl.cpp)
target_compile_options(ordnance-ctl PRIVATE -Wall -Wextra -Werror)
target_link_libraries(ordnance-ctl PRIVATE PkgConfig::ZMQ Threads::Threads)
if(nlohmann_json_FOUND)
    target_link_libraries(ordnance-ctl PRIVATE nlohmann_json::nlohmann_json)
endif()

# @brief Install compiled executables to standard GNU binary directory (typically /usr/bin).
include(GNUInstallDirs)
install(TARGETS ordnanced ordnance-ctl RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR})
