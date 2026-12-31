add_library(usermod_radio INTERFACE)
target_sources(usermod_radio INTERFACE ${CMAKE_CURRENT_LIST_DIR}/modradio.c)
target_link_libraries(usermod INTERFACE usermod_radio)
