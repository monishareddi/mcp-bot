"""Builds the C++ engine in place: python setup.py build_ext --inplace"""
from pybind11.setup_helpers import Pybind11Extension, build_ext
from setuptools import setup

setup(
    name="mcp-assistant",
    version="1.0.0",
    packages=["assistant", "assistant.servers"],
    ext_modules=[Pybind11Extension("assistant._engine", ["cpp/engine.cpp"], cxx_std=17)],
    cmdclass={"build_ext": build_ext},
)
