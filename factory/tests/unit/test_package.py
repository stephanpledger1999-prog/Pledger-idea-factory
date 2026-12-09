import idea_factory


def test_package_imports_and_has_version() -> None:
    assert idea_factory.__version__ == "0.0.0"
