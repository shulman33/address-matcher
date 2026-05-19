import sys

import pytest


def test_placeholder() -> None:
    assert True


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
