"""Shared test helpers: load a composer MCP server module from its path."""
import importlib.util
import os

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_server(name="ace_music"):
    path = os.path.join(REPO_ROOT, "src", name, "server.py")
    spec = importlib.util.spec_from_file_location("%s_server" % name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
