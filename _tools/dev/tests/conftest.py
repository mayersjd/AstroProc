"""What dev's tests share."""


def pytest_configure(config):
    config.addinivalue_line("markers", "thorough: a slow test that a quicker one backs up; run on main, on Sundays "
                                       "and by hand (#1636)")
