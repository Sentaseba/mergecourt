"""Stubbed-GenVM tests for MergeCourt verdict reduction. Run: python3 tests/test_mergecourt.py"""
import sys, types, importlib.util, pathlib

# Minimal genlayer stub: enough to import the contract and exercise _reduce.
gl = types.SimpleNamespace()
class Contract: pass
gl.Contract = Contract
gl.public = types.SimpleNamespace(write=lambda f: f, view=lambda f: f)
gl.vm = types.SimpleNamespace(UserError=Exception, Return=object)
mod = types.ModuleType("genlayer")
mod.gl = gl; mod.u256 = int; mod.TreeMap = dict
mod.__all__ = ["gl", "u256", "TreeMap"]
sys.modules["genlayer"] = mod

path = pathlib.Path(__file__).parent.parent / "contracts" / "mergecourt.py"
spec = importlib.util.spec_from_file_location("mergecourt", path)
mc = importlib.util.module_from_spec(spec); spec.loader.exec_module(mc)
court = mc.MergeCourt.__new__(mc.MergeCourt)

cases = [
    ({"state":"closed","merged":True,"merged_at":"2017-02-10T23:10:14Z",
      "merge_commit_sha":"79ab8be","user":{"login":"brettcannon"},
      "base":{"ref":"master"},"title":"t","html_url":"u"}, "MERGED"),
    ({"state":"closed","merged":False}, "CLOSED_UNMERGED"),
    ({"state":"open","merged":False}, "OPEN"),
    (None, "NOT_FOUND"),
    ({"message":"Not Found"}, "NOT_FOUND"),
    ("garbage", "NOT_FOUND"),
]
for payload, want in cases:
    got = court._reduce(payload)["verdict"]
    assert got == want, (payload, got, want)
assert court._key("Python","CPython",1) == "python/cpython#1"
assert court._valid_name("genlayer-js") and not court._valid_name("a/b")
assert not court._valid_name("") and not court._valid_name("a b")
r = court._reduce(cases[0][0])
assert r["author"] == "brettcannon" and r["base_ref"] == "master" and r["merged"] is True
print(f"OK: {len(cases)+5} checks passed")
