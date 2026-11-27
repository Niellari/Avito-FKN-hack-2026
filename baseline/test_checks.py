"""Contract checks against edge cases, malformed input, and alternative valid answers."""

from itertools import product
import unittest

from checks import InvalidInput, _valid_tournament_output, validate_input


VALID = {
    1: b"1000000 1000000 1000000 1 1\n",
    2: b"1000000000\n999999999\n",
    4: b"2 10000\n100 1\n100 1\n",
    5: b"2\n23 59 0 0\n12 0 12 0\n",
    6: b"1000000000\n" + b"1000000000 " * 30 + b"1000000000\n",
    7: b"4\n3 3 3 3\n",
    8: b"3 3\n1 2\n1 2\n2 3\n1 3\n",
    9: b"2\n-" + b"9" * 5000 + b"\n1\n",
}


class InputContractTests(unittest.TestCase):
    def test_boundary_inputs(self):
        for problem, data in VALID.items():
            with self.subTest(problem=problem):
                validate_input(problem, data)

    def test_truncated_and_extra_tokens(self):
        for problem, data in VALID.items():
            with self.subTest(problem=problem, kind="truncated"):
                with self.assertRaises(InvalidInput):
                    validate_input(problem, data.rsplit(None, 1)[0])
            with self.subTest(problem=problem, kind="extra"):
                with self.assertRaises(InvalidInput):
                    validate_input(problem, data + b" 17\n")

    def test_structural_violations(self):
        cases = {
            1: b"1 1 1 1 0\n",
            2: b"1 2\n",
            4: b"2 10\n1 1\n0 2\n",
            5: b"1\n24 0 0 0\n",
            6: b"1\n" + b"1 " * 29 + b"1\n",
            7: b"4\n6 6 0 0\n",
            8: b"3 1\n1 2\n1 3\n",
            9: b"1\n--1\n",
        }
        for problem, data in cases.items():
            with self.subTest(problem=problem):
                with self.assertRaises(InvalidInput):
                    validate_input(problem, data)

    def test_tournament_checker_accepts_distinct_valid_tables(self):
        data = VALID[7]
        all_draws = b"0 1 1 1\n1 0 1 1\n1 1 0 1\n1 1 1 0\n"
        other = b"0 2 0 1\n0 0 2 1\n2 0 0 1\n1 1 1 0\n"
        self.assertTrue(_valid_tournament_output(data, all_draws))
        self.assertTrue(_valid_tournament_output(data, other))
        self.assertFalse(_valid_tournament_output(data, other.replace(b"2 0 0 1", b"2 0 0 2")))

    def test_tournament_feasibility_against_small_enumeration(self):
        edges = [(i, j) for i in range(4) for j in range(i + 1, 4)]
        reachable = set()
        for outcomes in product(range(3), repeat=len(edges)):
            scores = [0] * 4
            for (i, j), points in zip(edges, outcomes):
                scores[i] += points
                scores[j] += 2 - points
            reachable.add(tuple(sorted(scores, reverse=True)))
        for scores in product(range(7), repeat=4):
            if scores != tuple(sorted(scores, reverse=True)) or sum(scores) != 12:
                continue
            data = ("4\n" + " ".join(map(str, scores)) + "\n").encode()
            try:
                validate_input(7, data)
                allowed = True
            except InvalidInput:
                allowed = False
            self.assertEqual(allowed, scores in reachable, scores)


if __name__ == "__main__":
    unittest.main()
