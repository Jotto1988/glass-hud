import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from glasshud.memory import GitMemory, GitMemoryError, _git_env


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

    def test_init_raises_clearly_if_the_first_commit_silently_fails(self):
        # Regression test for a real bug hit live: on a machine with no
        # git user.name/user.email configured yet, the initial commit
        # failed silently (commit() swallows failure by design, to cover
        # the routine "nothing changed" case) — leaving a repo that
        # *looked* set up (files present, remote set) but had zero
        # commits. `sync` then failed much later with a confusing
        # "src refspec master does not match any", nowhere near the
        # actual cause. init() must catch this itself, right away.
        other = Path(tempfile.mkdtemp())
        try:
            with patch.object(GitMemory, "commit", return_value=False):
                with self.assertRaises(GitMemoryError) as ctx:
                    GitMemory.init(other)
            self.assertIn("git config --global user.name", str(ctx.exception))
        finally:
            shutil.rmtree(other, ignore_errors=True)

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


class TestGitEnv(unittest.TestCase):
    """Regression tests for a real bug hit live: the first-ever sync to
    a new private GitHub repo over SSH failed with 'Host key verification
    failed' — git's SSH subprocess has no terminal to answer yes/no on,
    so a brand-new host's key needs to be auto-accepted (not auto-
    trusted forever, see _git_env's docstring)."""

    def test_sets_accept_new_when_nothing_configured(self):
        old = os.environ.pop("GIT_SSH_COMMAND", None)
        try:
            env = _git_env()
            self.assertIn("StrictHostKeyChecking=accept-new", env["GIT_SSH_COMMAND"])
        finally:
            if old is not None:
                os.environ["GIT_SSH_COMMAND"] = old

    def test_leaves_an_existing_git_ssh_command_alone(self):
        with patch.dict(os.environ, {"GIT_SSH_COMMAND": "ssh -i /my/custom/key"}):
            env = _git_env()
            self.assertEqual(env["GIT_SSH_COMMAND"], "ssh -i /my/custom/key")


class TestGitMemoryRemote(unittest.TestCase):
    """GitMemory's whole point is surviving a machine upgrade: memory
    lives in a repo you push to and pull from, not on one disk. These use
    a real local bare repo as a stand-in for "your private GitHub repo" —
    no network needed, but it's real git push/pull/fast-forward, not
    mocked, since this is the part the project actually depends on."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.remote_path = self.tmp / "remote.git"
        subprocess.run(["git", "init", "--bare", "-q", str(self.remote_path)], check=True)
        self.machine_a = GitMemory.init(self.tmp / "machine-a")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_push_without_remote_configured_fails_honestly(self):
        ok, reason = self.machine_a.push()
        self.assertFalse(ok)
        self.assertIn("no remote configured", reason)

    def test_set_remote_then_push_lands_in_the_remote(self):
        self.machine_a.set_remote(str(self.remote_path))
        ok, reason = self.machine_a.push()
        self.assertTrue(ok, reason)

        # confirm the bare repo now actually has a commit at its tip
        rev = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.remote_path,
                              capture_output=True, text=True)
        self.assertEqual(rev.returncode, 0)
        self.assertTrue(rev.stdout.strip())

    def test_second_machine_pulls_facts_from_the_first(self):
        # machine A: add a fact, push
        self.machine_a.set_remote(str(self.remote_path))
        self.machine_a.add_fact("prefers dark mode")
        self.machine_a.commit("glasshud: remember a fact")
        ok, reason = self.machine_a.push()
        self.assertTrue(ok, reason)

        # machine B: clone the same remote fresh (simulating a new/upgraded
        # machine with no local history yet), then pull
        machine_b_path = self.tmp / "machine-b"
        subprocess.run(["git", "clone", "-q", str(self.remote_path), str(machine_b_path)], check=True)
        machine_b = GitMemory(machine_b_path)
        ok, reason = machine_b.pull()
        self.assertTrue(ok, reason)

        facts = [f["text"] for f in machine_b.all_facts()]
        self.assertIn("prefers dark mode", facts)

    def test_sync_commits_pulls_and_pushes_in_one_call(self):
        self.machine_a.set_remote(str(self.remote_path))
        self.machine_a.add_fact("runs a floor-tier machine")
        ok, reason = self.machine_a.sync("glasshud: sync")
        self.assertTrue(ok, reason)

        rev = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.remote_path,
                              capture_output=True, text=True)
        self.assertTrue(rev.stdout.strip())

    def test_sync_without_a_remote_still_commits_locally(self):
        # No GitHub repo configured yet shouldn't block using memory
        # locally — that's the "works offline first" part of the design.
        self.machine_a.add_fact("a fact with no remote configured yet")
        ok, reason = self.machine_a.sync("glasshud: sync")
        self.assertTrue(ok, reason)
        self.assertIn("a fact with no remote configured yet",
                       [f["text"] for f in self.machine_a.all_facts()])


if __name__ == "__main__":
    unittest.main()
