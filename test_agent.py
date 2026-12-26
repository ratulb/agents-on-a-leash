"""Offline tests: a fake kubectl and a scripted model. No cluster needed."""
import json
import unittest
from types import SimpleNamespace as NS
from unittest import mock

import agent
import tools


class Cluster:
    def __init__(self):
        self.ready, self.rev, self.undos = "0", "2", 0
        self.fail_undo = False
        self.fix_works = True

    def run(self, cmd, **kw):
        args = cmd[3:]
        text = " ".join(args)
        if "rollout undo" in text:
            if self.fail_undo:
                return NS(returncode=1, stdout="", stderr="connection lost")
            self.undos += 1
            self.rev = str(int(self.rev) + 1)
            if self.fix_works:
                self.ready = "1"
            out = "rolled back"
        elif "readyReplicas" in text:
            out = f"{self.ready}/1"
        elif "revision" in text:
            out = self.rev
        elif "restartCount" in text:
            out = "checkout-abc123-x1y2z=0\n"
        elif args[0] == "logs":
            out = "password=hunter2 boom"
        else:
            out = "ok"
        return NS(returncode=0, stdout=out, stderr="")


def call(name, **args):
    fn = NS(name=name, arguments=json.dumps(args))
    return NS(content="", tool_calls=[NS(id="c1", function=fn)])


DONE = NS(content="Here is what I found.", tool_calls=None)
UNDO = call("rollout_undo", deployment="checkout")


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.cluster = Cluster()
        for patch in (mock.patch("subprocess.run", self.cluster.run),
                      mock.patch("time.sleep")):
            patch.start()
            self.addCleanup(patch.stop)
        self.db = agent.open_log(":memory:")

    def go(self, *replies, approve=lambda *a: True):
        script = iter(replies)
        return agent.run("down", "checkout", ask=lambda m: next(script),
                         approver=approve, db=self.db)

    def test_fix(self):
        self.assertEqual(self.go(call("list_pods"), UNDO)[0], "FIXED")
        self.assertEqual(self.cluster.undos, 1)

    def test_rejected(self):
        self.go(UNDO, DONE, approve=lambda *a: False)
        self.assertEqual(self.cluster.undos, 0)

    def test_wrong_target(self):
        self.go(call("rollout_undo", deployment="payments"), DONE)
        self.assertEqual(self.cluster.undos, 0)

    def test_healthy_is_left_alone(self):
        self.cluster.ready = "1"
        self.go(UNDO, DONE)
        self.assertEqual(self.cluster.undos, 0)

    def test_changed_during_approval(self):
        def approve(*a):
            self.cluster.rev = "9"
            return True
        self.go(UNDO, DONE, approve=approve)
        self.assertEqual(self.cluster.undos, 0)

    def test_failed_verification_never_rolls_back_twice(self):
        self.cluster.fix_works = False
        self.assertEqual(self.go(UNDO, UNDO)[0], "ESCALATE")
        self.assertEqual(self.cluster.undos, 1)

    def test_unknown_effect_blocks_later_runs(self):
        self.cluster.fail_undo = True
        self.assertIn("may have happened", self.go(UNDO)[1])
        self.assertIn("Unfinished", self.go(DONE)[1])

    def test_repeat(self):
        read = call("list_pods")
        self.assertIn("Repeating", self.go(read, read, read)[1])

    def test_redaction_and_bad_name(self):
        self.assertNotIn("hunter2", tools.get_logs("checkout"))
        with self.assertRaises(ValueError):
            tools.describe_pod("x; rm -rf /")


if __name__ == "__main__":
    unittest.main()