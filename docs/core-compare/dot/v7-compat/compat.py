import ast, copy, importlib.util, json, sys
from pathlib import Path

def load(name, path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec)
    sys.modules[name]=module
    spec.loader.exec_module(module)
    return module

root=Path(__file__).resolve().parent
old=load("old_core",root/"old/coordinator-pilot/core.py")
new=load("new_core",root/"new/coordinator-pilot/core.py")
fixture=root/"old/docs/chat-history/reservations-v7.json"
legacy=json.loads(fixture.read_bytes())
extended=new.migrate_v7_for_dot_pilot(legacy)
old.validate_v7(legacy)
new.validate_v7(legacy)
new.validate_v7(extended)
try:
    old.validate_v7(extended)
except old.InvalidState:
    print("BLOCKER: original integrated runtime rejects extended V7; updated runtime accepts both")
else:
    raise AssertionError("original runtime unexpectedly accepts extended V7")

code=(root/"legacy-queue.py").read_text()
tree=ast.parse(code)
tick=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="tick")
loop=next(n for n in tick.body if isinstance(n,ast.For))
legacy_gate=compile(ast.fix_missing_locations(ast.Module(body=[loop],type_ignores=[])),"legacy-gate","exec")

def test_runner(gate, plans):
    try:
        gate(plans)
    except RuntimeError:
        return "blocked"
    return "allowed"

def checked_gate(plans):
    if not isinstance(plans,dict):
        raise RuntimeError("Invalid V7 plans")
    for plan in plans.values():
        if plan is None:
            continue
        if not isinstance(plan,dict) or not isinstance(plan.get("status"),str) or not plan["status"].strip():
            raise RuntimeError("Invalid V7 slot")
        if not plan["status"].startswith("ПРИЗУПИНЕНО"):
            raise RuntimeError("V7 plan requires coordination")

old_gate=lambda p:exec(legacy_gate,{"plans":p})
real=legacy["plans"]
assert real["android"]["id"]=="ANDROID-0156"
only_dot={o:None for o in extended["plans"]}
only_dot["dot"]={"owner":"dot","id":"FIXTURE-DOT","status":"ПРАЦЮЄ"}
paused=copy.deepcopy(only_dot); paused["dot"]["status"]="ПРИЗУПИНЕНО"
only_gemini={o:None for o in legacy["plans"]}
only_gemini["gemini"]={"owner":"gemini","id":"FIXTURE-GEMINI","status":"ПРАЦЮЄ"}
cases = [("current Android plan",real,"blocked","blocked"),
         ("active Dot only",only_dot,"allowed","blocked"),
         ("paused Dot only",paused,"allowed","allowed"),
         ("active Gemini only",only_gemini,"allowed","blocked")]
for label,plans,was,should in cases:
    assert test_runner(old_gate,plans)==was
    assert test_runner(checked_gate,plans)==should
    print(f"Historical queue / proposed gate: {label}: {was} -> {should}")
assert test_runner(checked_gate,{"dot":{"status":None}})=="blocked"
print("Proposed queue gate rejects malformed plan; GitHub publish/dispatch not executed")
