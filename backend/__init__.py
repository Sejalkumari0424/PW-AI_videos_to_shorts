"""Configure UTF-8 console before any backend submodule runs."""

from backend.utils.encoding import configure_utf8, patch_console_writes

configure_utf8()
patch_console_writes()
