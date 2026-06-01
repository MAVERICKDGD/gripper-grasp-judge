cmake_minimum_required(VERSION 3.10)
project(arx_x5_python VERSION 1.0 LANGUAGES CXX)

find_package(pybind11 REQUIRED)

pybind11_add_module(arx_x5_python src/single_arm_interface.cpp)
target_include_directories(
  arx_x5_python
  PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}/lib/arx_x5_src/include"
    "${CMAKE_CURRENT_SOURCE_DIR}/lib/arx_hardware_interface/include"
)

if(CMAKE_SYSTEM_PROCESSOR MATCHES "aarch64")
  set(ARX_LIBRARY "${CMAKE_CURRENT_SOURCE_DIR}/runtime/aarch64/libarx_x5_src.so")
else()
  set(ARX_LIBRARY "${CMAKE_CURRENT_SOURCE_DIR}/runtime/x86_64/libarx_x5_src.so")
endif()

target_link_libraries(arx_x5_python PRIVATE "${ARX_LIBRARY}" pybind11::module)
set_target_properties(
  arx_x5_python
  PROPERTIES LIBRARY_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/python"
)
