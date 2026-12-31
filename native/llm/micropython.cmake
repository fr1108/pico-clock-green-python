add_library(usermod_llm INTERFACE)
target_sources(usermod_llm INTERFACE
    ${CMAKE_CURRENT_LIST_DIR}/engine.c
    ${CMAKE_CURRENT_LIST_DIR}/modllm.c)
target_include_directories(usermod_llm INTERFACE ${CMAKE_CURRENT_LIST_DIR})
target_compile_definitions(usermod_llm INTERFACE
    LLM_MODEL_PATH="${CMAKE_CURRENT_LIST_DIR}/model.bin")
set_source_files_properties(${CMAKE_CURRENT_LIST_DIR}/engine.c PROPERTIES COMPILE_OPTIONS "-O3")
set_source_files_properties(${CMAKE_CURRENT_LIST_DIR}/modllm.c PROPERTIES
    OBJECT_DEPENDS ${CMAKE_CURRENT_LIST_DIR}/model.bin)
target_link_libraries(usermod INTERFACE usermod_llm)
