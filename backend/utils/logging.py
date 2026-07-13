from backend.utils.encoding import install_root_logging


def setup_logging(level: str = "INFO") -> None:
    install_root_logging(level)
