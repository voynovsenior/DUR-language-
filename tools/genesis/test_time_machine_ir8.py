"""Typed timeline reports remain distinct from legacy integer locals."""
import unittest
import time_machine as tm

class TypedTimeline(unittest.TestCase):
    def fixture(self):
        event={"function":"flip","pc":0,"span":[1,2],"op":"Bool(false)","phase":"after","depth":1,"fuel_used":1,"stack":[{"bool":False}],"locals":[{"int":"1"},{"bool":True}]}
        return {"profile":"genesis-typed-vm-v1","outcome":"returned","value":{"bool":False},"fuel_used":2,"trace_truncated":False,"trace":[event]}
    def test_typed_cells_and_bool_return(self):
        timeline=tm.Timeline(self.fixture());s=timeline.render()
        self.assertIn('returned (bool:false)',s)
        self.assertIn('stack: [bool:false]',s)
        self.assertIn('locals: [i64:1, bool:true]',s)
    def test_no_implicit_types_or_new_ops_in_old_profile(self):
        for change in (lambda r:r.update(value='0'),lambda r:r.update(value={'bool':0}),lambda r:r['trace'][0].update(locals=['0']),lambda r:r.update(profile='genesis-vm-v1')):
            r=self.fixture();change(r)
            with self.assertRaises(tm.TraceError):tm.Timeline(r)
if __name__=='__main__':unittest.main()
