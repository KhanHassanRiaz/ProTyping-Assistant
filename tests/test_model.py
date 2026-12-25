"""Runs the real model; skipped where it has not been downloaded."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine
import grammar

ENGINE = engine.Engine(os.path.join(os.environ.get("LOCALAPPDATA", ""), "ProTyping Assistant", "engine"))


@unittest.skipUnless(ENGINE.is_ready(), "grammar model not downloaded")
class RealModelTest(unittest.TestCase):
    def test_common_mistakes_are_corrected(self):
        model = grammar.GrammarModel(ENGINE)
        for wrong, right in (("He have a car.", "He has a car."),
                             ("there is many people here", "There are many people here"),
                             ("where you are going", "Where are you going?")):
            self.assertEqual(model.correct(wrong, set()), right)


if __name__ == "__main__":
    unittest.main()
