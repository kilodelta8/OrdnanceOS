cmake_minimum_required(VERSION 3.18)
project(ordnance-core-bus VERSION 0.2.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(Threads REQUIRED)
find_package(PkgConfig REQUIRED)
pkg_check_modules(ZMQ REQUIRED IMPORTED_TARGET libzmq)

find_package(nlohmann_json QUIET)

add_executable(ordnanced src/ordnanced.cpp)
target_compile_options(ordnanced PRIVATE -Wall -Wextra -Werror)
target_link_libraries(ordnanced PRIVATE PkgConfig::ZMQ Threads::Threads)
if(nlohmann_json_FOUND)
    target_link_libraries(ordnanced PRIVATE nlohmann_json::nlohmann_json)
endif()

add_executable(ordnance-ctl src/ordnance-ctl.cpp)
target_compile_options(ordnance-ctl PRIVATE -Wall -Wextra -Werror)
target_link_libraries(ordnance-ctl PRIVATE PkgConfig::ZMQ Threads::Threads)
if(nlohmann_json_FOUND)
    target_link_libraries(ordnance-ctl PRIVATE nlohmann_json::nlohmann_json)
endif()

include(GNUInstallDirs)
install(TARGETS ordnanced ordnance-ctl RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR})
