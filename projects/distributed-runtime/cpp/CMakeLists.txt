cmake_minimum_required(VERSION 3.20)

project(distributed_runtime LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

include(CTest)
include(FetchContent)

find_package(yaml-cpp 0.8.0 CONFIG QUIET)
if(NOT yaml-cpp_FOUND)
    set(YAML_CPP_BUILD_TESTS OFF CACHE BOOL "" FORCE)
    set(YAML_CPP_BUILD_TOOLS OFF CACHE BOOL "" FORCE)
    set(YAML_CPP_BUILD_CONTRIB OFF CACHE BOOL "" FORCE)
    set(CMAKE_POLICY_VERSION_MINIMUM 3.5 CACHE STRING "" FORCE)
    FetchContent_Declare(
        yaml-cpp
        GIT_REPOSITORY https://github.com/jbeder/yaml-cpp.git
        # yaml-cpp 0.8.0 tag, pinned to its immutable upstream commit.
        GIT_TAG f7320141120f720aecc4c32be25586e7da9eb978
        GIT_SHALLOW TRUE
    )
    FetchContent_MakeAvailable(yaml-cpp)
endif()

add_library(runtime_core
    src/runtime.cpp
)
target_include_directories(runtime_core PUBLIC include)
target_link_libraries(runtime_core PUBLIC yaml-cpp)
target_compile_features(runtime_core PUBLIC cxx_std_20)

if(WIN32)
    target_link_libraries(runtime_core PRIVATE ws2_32)
endif()

add_executable(runtime src/main.cpp)
target_link_libraries(runtime PRIVATE runtime_core)

if(BUILD_TESTING)
    add_executable(runtime_tests tests/runtime_tests.cpp)
    target_link_libraries(runtime_tests PRIVATE runtime_core)
    target_compile_definitions(runtime_tests PRIVATE RUNTIME_SOURCE_DIR="${CMAKE_CURRENT_SOURCE_DIR}/..")
    add_test(NAME runtime_tests COMMAND runtime_tests)
endif()
