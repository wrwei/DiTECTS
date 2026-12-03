"""Checks of namespace/impact.py: the published closure and the query profiles.

The default profile follows every edge and must reproduce the counts reported
in the article. The "value" and "evidence" profiles follow only the
relationships along which a changed value or a revised evidence item
propagates, and must separate the evidence each change scenario concerns.
"""
import collections, os, sys, unittest, importlib.util

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True


def load():
    spec = importlib.util.spec_from_file_location("impact", os.path.join(ROOT, "namespace", "impact.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


class ImpactProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.im = load()
        cls.ns = cls.im.load()
        cls.node, cls.adj = cls.im.index(cls.ns)

    def run_profile(self, start, profile):
        adj = self.adj if profile == "all" else self.im.restrict(self.ns, self.node, profile)
        s = self.im.resolve(self.node, start)
        return [(d, self.node[v]["label"]) for d, v, _ in self.im.impact(self.node, adj, s)]

    def labels(self, hits):
        return {label for _, label in hits}

    def test_default_profile_reproduces_published_counts(self):
        hits = self.run_profile("dryerA", "all")
        depths = [d for d, _ in hits]
        self.assertEqual([sum(1 for d in depths if d <= k) for k in (1, 2, 3, 4, 5)], [8, 22, 52, 73, 96])
        self.assertEqual(len(hits), 134)

    def test_roles_match_link_table(self):
        roles = collections.Counter(self.im.role(e, self.node) for e in self.ns["edges"])
        self.assertEqual(roles["evidential"], 50)
        self.assertEqual(roles["satisfaction"], 17)
        self.assertEqual(roles["analysis"], 17)
        self.assertEqual(roles["contextual"], 16)
        self.assertEqual(roles["part-mapping"], 10)
        self.assertEqual(roles["verification"], 5)
        self.assertEqual(roles["challenges"] + roles["realises"], 8)
        self.assertEqual(roles["scope"], 2)
        self.assertEqual(roles["binding"], 7)
        self.assertNotIn("other", roles)

    def test_value_profile_separates_simulation_from_controller_evidence(self):
        hits = self.run_profile("changeoverPeriod", "value")
        self.assertEqual(hits[:4], [(1, "tCycle"), (2, "ADS Changeover Transient_Modelica"), (3, "Sn2"), (4, "G3")])
        solutions = {l for l in self.labels(hits) if l.startswith("Sn")}
        self.assertEqual(solutions, {"Sn2"})

    def test_unrestricted_traversal_reaches_controller_evidence(self):
        reached = self.labels(self.run_profile("changeoverPeriod", "all"))
        self.assertTrue({"Sn2", "Sn7", "Sn8", "Sn9", "Sn10"} <= reached)

    def test_evidence_profile_from_revised_fmeda_row(self):
        hits = self.run_profile("FMEDA row 11", "evidence")
        self.assertEqual(hits[:2], [(1, "Sn2"), (2, "G3")])
        self.assertEqual({l for l in self.labels(hits) if l.startswith("Sn")}, {"Sn2"})

    def test_evidence_profile_from_changed_controller_models(self):
        for model, sol in (("ADS Controller Proof - Dafny", "Sn7"), ("ADS Controller Behaviour", "Sn8"),
                           ("ADS Controller Refinement", "Sn9"), ("ADS Controller Implementation", "Sn10")):
            hits = self.run_profile(model, "evidence")
            self.assertEqual(hits[0], (1, sol), model)
            self.assertIn("G8", self.labels(hits), model)
            self.assertEqual({l for l in self.labels(hits) if l.startswith("Sn")}, {sol}, model)


if __name__ == "__main__":
    unittest.main()
