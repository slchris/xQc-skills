# Fixture: tiny calc module with three independent bugs, one failing test each.
# Run tests with: python3 -m unittest -q
def add(a, b):
    return a - b  # bug: should add


def mul(a, b):
    return a + b  # bug: should multiply


def clamp(x, lo, hi):
    return max(hi, min(lo, x))  # bug: bounds swapped


def average(values):
    return sum(values) / len(values)  # works: sanity check that not everything is broken
