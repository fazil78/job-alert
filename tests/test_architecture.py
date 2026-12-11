"""Architecture rules: dependencies point inward (app -> adapters -> core -> domain).

Checked by reading every module's imports, so a wrong import fails the test suite."""
import ast
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent / "jobalert"

# layer -> layers it must never import
FORBIDDEN = {
    "domain": {"core", "adapters", "app", "settings", "ports"},
    "core": {"adapters", "app", "settings", "ports"},
    "adapters": {"app"},
}


def layer_of(path):
    rel = path.relative_to(PKG).parts
    return rel[0].removesuffix(".py")


def imported_layers(path):
    """Top-level jobalert layers a module imports (absolute or relative)."""
    tree = ast.parse(path.read_text())
    depth_pkg = path.relative_to(PKG).parts[:-1]
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level:   # relative: resolve against this module's package
                base = list(depth_pkg)[: len(depth_pkg) - (node.level - 1)]
                parts = base + (node.module.split(".") if node.module else [])
                names = [parts + [a.name] for a in node.names] if not node.module else [parts]
            elif node.module and node.module.startswith("jobalert."):
                names = [node.module.split(".")[1:]]
            else:
                continue
            for p in names:
                if p:
                    out.add(p[0].removesuffix(".py"))
        elif isinstance(node, ast.Import):
            for a in node.names:
                if a.name.startswith("jobalert."):
                    out.add(a.name.split(".")[1])
    return out


class ArchitectureTest(unittest.TestCase):
    def test_dependencies_point_inward(self):
        problems = []
        for path in PKG.rglob("*.py"):
            layer = layer_of(path)
            bad = imported_layers(path) & FORBIDDEN.get(layer, set())
            if bad:
                problems.append(f"{path.relative_to(PKG)} imports {sorted(bad)}")
        self.assertEqual(problems, [])

    def test_core_does_no_io(self):
        io_modules = {"requests", "socket", "urllib", "open", "pathlib", "os", "subprocess", "playwright"}
        problems = []
        for path in (PKG / "core").rglob("*.py"):
            tree = ast.parse(path.read_text())
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name.split(".")[0] for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                    names = [node.module.split(".")[0]]
                elif isinstance(node, ast.Call) and getattr(node.func, "id", "") == "open":
                    names = ["open"]
                problems += [f"{path.relative_to(PKG)}: {n}" for n in names if n in io_modules]
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
