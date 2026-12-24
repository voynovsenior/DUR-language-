import json
from pathlib import Path
import tempfile
import unittest

from time_machine import Timeline, TraceError, MAX_EVENTS, MAX_REPORT, main


def snap(function="main", pc=0, phase="before", fuel=0, stack=None, locals_=None, depth=1):
    return {"function": function, "pc": pc, "span": [0, 10], "op": "Const(7)", "phase": phase,
            "fuel_used": fuel, "depth": depth,
            "stack": [] if stack is None else stack,
            "locals": [] if locals_ is None else locals_}


def report():
    return {"profile": "genesis-vm-v1", "outcome": "returned", "value": "49", "fuel_used": 3,
            "trace_truncated": False, "trace": [
                snap(),
                snap("square", 0, "before", 1, depth=2),
                snap("square", 0, "after", 2, [{"int": "7"}], ["7"], 2),
                snap("main", 0, "after", 3, [{"int": "49"}]),
            ]}


class Navigation(unittest.TestCase):
    def test_move_forward_back_and_find(self):
        timeline = Timeline(report())
        start = timeline.render()
        for i in [1, 2, 3]:
            timeline.step()
            self.assertEqual(timeline.index, i)
        with self.assertRaises(TraceError):
            timeline.step()
        self.assertEqual(timeline.index, 3)
        for i in [2, 1, 0]:
            timeline.back()
            self.assertEqual(timeline.index, i)
        self.assertEqual(timeline.render(), start)
        self.assertEqual(timeline.find("square", 0, 1)["phase"], "after")
        self.assertEqual(timeline.find("main", 0, phase="after")["stack"], [{"int":"49"}])
        self.assertIn("i64:49", timeline.render())
        with self.assertRaises(TraceError):
            timeline.find("main", 1)
        self.assertEqual(timeline.index, 3)

    def test_truncated_and_empty_are_explicit(self):
        obj = report()
        obj["trace_truncated"] = True
        timeline = Timeline(obj)
        self.assertIn("TRUNCATED", timeline.render())
        with self.assertRaises(TraceError):
            timeline.move(len(obj["trace"]))
        obj["trace"] = []
        timeline = Timeline(obj)
        self.assertIn("No recorded snapshots", timeline.render())
        with self.assertRaises(TraceError):
            timeline.step()
        with self.assertRaises(TraceError):
            timeline.back()

    def test_trap_and_boolean_display(self):
        obj = report()
        obj["outcome"] = "trapped"
        del obj["value"]
        obj["trap"] = {"kind": "overflow", "function": "square", "pc": 5, "span": [4, 20]}
        obj["trace"][2]["stack"] = [{"bool": True}, {"int": "-9223372036854775808"}]
        timeline = Timeline(obj)
        timeline.move(2)
        view = timeline.render()
        self.assertIn("overflow at square pc=5", view)
        self.assertIn("bool:true", view)
        self.assertIn("i64:-9223372036854775808", view)

    def test_malformed_schema_and_boundaries(self):
        def mutate(path, value):
            obj = report()
            cursor = obj
            for key in path[:-1]:
                cursor = cursor[key]
            cursor[path[-1]] = value
            return obj
        cases = [
            (["profile"], "unknown"),
            (["outcome"], "unknown"),
            (["value"], "9223372036854775808"),
            (["trace_truncated"], 0),
            (["fuel_used"], True),
            (["trace",0,"function"], "main\n"),
            (["trace",0,"pc"], 4096),
            (["trace",0,"depth"], 0),
            (["trace",0,"span"], [10, 9]),
            (["trace",0,"phase"], "skip"),
            (["trace",0,"op"], "\n"),
            (["trace",0,"stack"], [{"bool": 1}]),
            (["trace",0,"stack"], [{"int": "007"}]),
            (["trace",0,"stack"], [{"int": 7}]),
            (["trace",0,"locals"], ["-0"]),
            (["trace",0,"args"], ["7"] * 17),
            (["trace",0,"fuel_used"], 3),
            (["trace"], [snap()] * (MAX_EVENTS + 1)),
            (["trace"], [snap(stack=[{"int":"0"}] * 4096)] * 17),
        ]
        for path, value in cases:
            with self.subTest(path=path):
                with self.assertRaises(TraceError):
                    Timeline(mutate(path, value))

    def test_bounded_file_duplicate_and_untrusted_json(self):
        with tempfile.TemporaryDirectory() as work:
            file = Path(work) / "trace.json"
            file.write_text(json.dumps(report()), encoding="utf-8")
            self.assertEqual(Timeline.load(file).report, report())
            self.assertEqual(main(["show", str(file), "--at", "2"]), 0)
            self.assertEqual(main(["back", str(file), "--at", "0"]), 1)
            for raw in [b"{\"profile\":1,\"profile\":2}", b"NaN", b"[]", b"\xff", b"[" * 2000]:
                file.write_bytes(raw)
                with self.assertRaises(TraceError):
                    Timeline.load(file)
            with open(file, "wb") as stream:
                stream.truncate(MAX_REPORT + 1)
            with self.assertRaises(TraceError):
                Timeline.load(file)


if __name__ == "__main__":
    unittest.main()
