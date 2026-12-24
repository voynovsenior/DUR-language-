"""IR7 shifts and distinct invalid_shift remain read-only VM trace snapshots."""
import copy
import unittest

from time_machine import Timeline, TraceError
from test_time_machine import snap


def report(op, result=None, fault=None):
    before=snap(pc=2,phase="before",fuel=2,stack=[{"int":"-8"},{"int":"1"}])
    before["op"]=op
    events=[before]
    outcome={"outcome":"returned","value":result}
    if fault:
        outcome={"outcome":"trapped","trap":{"kind":fault,"function":"main","pc":2,"span":[0,10]}}
    else:
        after=snap(pc=2,phase="after",fuel=3,stack=[{"int":result}])
        after["op"]=op
        events.append(after)
    return {"profile":"genesis-vm-v1","fuel_used":3,"trace_truncated":False,"trace":events,**outcome}


class ShiftSnapshots(unittest.TestCase):
    def test_signed_shifts_navigation(self):
        for op,value in (("Shl","-16"),("Shr","-4")):
            obj=report(op,value)
            original=copy.deepcopy(obj)
            timeline=Timeline(obj)
            self.assertIn(op,timeline.render())
            self.assertEqual(timeline.step()["stack"],[{"int":value}])
            self.assertEqual(timeline.back()["phase"],"before")
            self.assertEqual(timeline.find("main",2,phase="after")["stack"],[{"int":value}])
            self.assertEqual(obj,original)

    def test_invalid_shift_distinct_from_overflow(self):
        for op,kind in (("Shl","invalid_shift"),("Shr","invalid_shift"),("Shl","overflow")):
            obj=report(op,fault=kind)
            timeline=Timeline(obj)
            self.assertIn(kind+" at main pc=2",timeline.render())
            with self.assertRaises(TraceError):
                timeline.step()
        for bad in ("InvalidShift","shift_overflow","unknown"):
            with self.assertRaises(TraceError):
                Timeline(report("Shr",fault=bad))

    def test_shift_token_and_schema_still_strict(self):
        for op in ("Shl(1)","Shr ","ShiftRight","shr","Shl\n"):
            with self.assertRaises(TraceError):
                Timeline(report(op,"-4"))


if __name__=="__main__":
    unittest.main()
