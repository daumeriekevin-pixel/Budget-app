import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "budget"))
import server


class FolderTest(unittest.TestCase):
    def setUp(self):
        self.share = tempfile.mkdtemp()
        os.mkdir(os.path.join(self.share, "budget"))  # reste d'un montage raté
        os.mkdir(os.path.join(self.share, "Budget"))
        server.SHARE = self.share
        server.OPTIONS = os.path.join(self.share, "options.json")
        server.MOUNTS = os.path.join(self.share, "mounts")

    def mounts(self, *names):
        with open(server.MOUNTS, "w") as f:
            for n in names:
                f.write(f"nas:/x {os.path.join(self.share, n)} nfs4 rw 0 0\n")

    def test_choisit_le_dossier_monte(self):
        self.mounts("Budget")
        self.assertTrue(server.folder().endswith("Budget"))

    def test_refuse_sans_nas(self):
        self.mounts()
        with self.assertRaises(server.Unavailable):
            server.folder()


if __name__ == "__main__":
    unittest.main()
