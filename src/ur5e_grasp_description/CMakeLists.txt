cmake_minimum_required(VERSION 3.8)
project(ur5e_grasp_description)

find_package(ament_cmake REQUIRED)

install(
  DIRECTORY urdf launch models
  DESTINATION share/${PROJECT_NAME}
)

install(PROGRAMS scripts/basket_cycle.py DESTINATION lib/${PROJECT_NAME})
ament_package()
