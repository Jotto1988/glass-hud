import unittest

from glasshud.prompt import build_prompt
from glasshud.tiers import tier_by_rank


class TestBuildPrompt(unittest.TestCase):
    def test_includes_tier_name_model_and_question(self):
        tier = tier_by_rank(0)
        prompt = build_prompt(tier, "what tier am I running?")
        self.assertIn(tier.name, prompt)
        self.assertIn(tier.model, prompt)
        self.assertIn("what tier am I running?", prompt)

    def test_different_tiers_produce_different_prompts(self):
        floor_prompt = build_prompt(tier_by_rank(0), "hello")
        ceiling_prompt = build_prompt(tier_by_rank(3), "hello")
        self.assertNotEqual(floor_prompt, ceiling_prompt)


if __name__ == "__main__":
    unittest.main()
