import os


def is_local() -> bool:
    return os.environ.get("AWS_SAM_LOCAL") == "true"
