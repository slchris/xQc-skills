import unittest

from arith import power
from listutil import chunk
from textutil import slugify
from timeutil import seconds_to_hms


class TestModules(unittest.TestCase):
    def test_power(self):
        self.assertEqual(power(2, 3), 8)

    def test_slugify(self):
        self.assertEqual(slugify("Hello World  Again"), "hello-world-again")

    def test_chunk(self):
        self.assertEqual(chunk([1, 2, 3, 4, 5], 2), [[1, 2], [3, 4], [5]])

    def test_seconds_to_hms(self):
        self.assertEqual(seconds_to_hms(3661), "1:01:01")


if __name__ == "__main__":
    unittest.main()
