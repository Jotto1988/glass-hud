import unittest

from glasshud.hardware import Hardware
from glasshud.tiers import select_tier, tier_by_rank


def hw(ram_gb, vram_gb, platform="linux"):
    return Hardware(
        platform=platform, cpu_model="test-cpu", cpu_cores=4,
        ram_gb=ram_gb, gpu_name="test-gpu" if vram_gb else None, vram_gb=vram_gb,
    )


class TestTierSelection(unittest.TestCase):
    def test_floor_spec_gets_floor_tier(self):
        # the project's stated minimum: i5 / 16GB RAM / 2GB VRAM
        tier = select_tier(hw(ram_gb=16, vram_gb=2))
        self.assertEqual(tier.name, "floor")

    def test_six_gb_vram_unlocks_mid(self):
        tier = select_tier(hw(ram_gb=16, vram_gb=6))
        self.assertEqual(tier.name, "mid")

    def test_undetected_vram_is_conservative_not_a_guess(self):
        tier = select_tier(hw(ram_gb=64, vram_gb=None))
        self.assertEqual(tier.name, "floor")

    def test_ceiling_requires_both_ram_and_vram(self):
        # plenty of RAM but a small card should NOT get the ceiling tier
        tier = select_tier(hw(ram_gb=64, vram_gb=4))
        self.assertNotEqual(tier.name, "ceiling")

    def test_top_end_hardware_gets_ceiling(self):
        tier = select_tier(hw(ram_gb=64, vram_gb=24))
        self.assertEqual(tier.name, "ceiling")

    def test_floor_tier_does_not_use_gpu(self):
        # This is the fact ollama.py's CUDA_VISIBLE_DEVICES override
        # depends on — a real GPU/driver crash happened on hardware this
        # tier was never supposed to hand to the GPU in the first place.
        self.assertFalse(tier_by_rank(0).uses_gpu)

    def test_other_tiers_do_use_gpu(self):
        for rank in (1, 2, 3):
            self.assertTrue(tier_by_rank(rank).uses_gpu)


if __name__ == "__main__":
    unittest.main()
