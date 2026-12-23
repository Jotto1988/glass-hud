import shutil
import tempfile
import unittest
from pathlib import Path

from glasshud.memory import GitMemory


class TestGitMemory(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.mem = GitMemory.init(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_init_creates_schema_and_first_commit(self):
        self.assertTrue((self.tmp / ".git").exists())
        self.assertTrue((self.tmp / "memory" / "config.yaml").exists())
        self.assertTrue((self.tmp / "memory" / "facts.jsonl").exists())
        self.assertTrue((self.tmp / "memory" / "parked.jsonl").exists())

    def test_add_and_read_fact(self):
        fid = self.mem.add_fact("prefers dark mode", tags=["preference"])
        facts = self.mem.all_facts()
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0]["id"], fid)
        self.assertEqual(facts[0]["text"], "prefers dark mode")

    def test_parked_question_not_pending_below_required_tier(self):
        self.mem.log_parked("deep legal question", required_rank=2)
        self.assertEqual(self.mem.pending_parked(current_rank=1), [])
        pending = self.mem.pending_parked(current_rank=2)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0].question, "deep legal question")

    def test_resolving_removes_it_from_pending_without_rewriting_history(self):
        qid = self.mem.log_parked("deep legal question", required_rank=2)
        self.mem.resolve_parked(qid, answer="here's the answer")

        # still an append-only log — both events present
        raw = self.mem._read_jsonl("parked.jsonl")
        self.assertEqual(len(raw), 2)
        self.assertEqual(raw[0]["event"], "parked")
        self.assertEqual(raw[1]["event"], "resolved")

        # but folded state shows it's no longer pending
        self.assertEqual(self.mem.pending_parked(current_rank=3), [])

    def test_commit_is_a_no_op_when_nothing_changed(self):
        # a fresh commit right after init, with no new writes, commits nothing
        committed = self.mem.commit("nothing to see here")
        self.assertFalse(committed)


if __name__ == "__main__":
    unittest.main()
