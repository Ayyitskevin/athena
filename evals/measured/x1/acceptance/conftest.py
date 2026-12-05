def pytest_configure(config):
    config.addinivalue_line("markers", "issue(key): the issue this hidden test scores")
