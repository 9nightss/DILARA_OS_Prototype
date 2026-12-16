import json
import tempfile
import unittest
from pathlib import Path

from services.app_folders import AppFolderStore


class NestedAppFolderTests(unittest.TestCase):
    def make_store(self, root):
        return AppFolderStore(Path(root) / "app_folders.json", Path(root))

    def test_legacy_folder_layout_migrates_without_losing_shortcuts(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "app_folders.json"
            path.write_text(json.dumps({
                "version": 1, "seeded": [], "migrations": [],
                "containers": {"grp-existing": [
                    {"id": "entry-1", "name": "DSPACE", "kind": "module",
                     "target": "DSPACE LIST", "note": "resource directory"}
                ]},
                "layout": {"order": ["grp-existing"], "expanded": {"grp-existing": True},
                           "folders": [{"key": "grp-existing", "title": "CORE"}]}
            }), encoding="utf-8")
            store = AppFolderStore(path, Path(td))
            self.assertEqual(store.folders()[0]["parent"], None)
            self.assertEqual(store.entries("grp-existing")[0]["id"], "entry-1")
            self.assertEqual(store.child_folders("grp-existing"), [])

    def test_nested_folder_creation_and_recursive_delete(self):
        with tempfile.TemporaryDirectory() as td:
            store = self.make_store(td)
            root = store.create_folder("CORE")
            child = store.create_folder("RESEARCH", parent=root)
            grandchild = store.create_folder("ARCHIVE", parent=child)
            store.add(grandchild, "Example", "url", "https://example.com")
            self.assertEqual([f["key"] for f in store.child_folders(root)], [child])
            self.assertEqual([f["key"] for f in store.child_folders(child)], [grandchild])
            removed = store.delete_folder(child)
            self.assertEqual(removed, 1)
            self.assertEqual(store.child_folders(root), [])
            self.assertEqual({f["key"] for f in store.folders()}, {root})

    def test_nested_folder_order_is_independent_per_parent(self):
        with tempfile.TemporaryDirectory() as td:
            store = self.make_store(td)
            root = store.create_folder("CORE")
            first = store.create_folder("ONE", parent=root)
            second = store.create_folder("TWO", parent=root)
            self.assertTrue(store.move_in_order(second, -1, [first, second], parent=root))
            self.assertEqual([f["key"] for f in store.child_folders(root)], [second, first])


if __name__ == "__main__":
    unittest.main()
