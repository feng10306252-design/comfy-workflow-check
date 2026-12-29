from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

from comfy_workflow_check import check_document, check_file
from comfy_workflow_check.h3 import snapped_frames, timeline

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def read(name):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def codes(report):
    return {x.code for x in report.diagnostics}


class VisualTests(unittest.TestCase):
    def test_legacy_valid(self):
        r = check_file(EXAMPLES / "healthy-workflow.json")
        self.assertEqual((r.format, r.nodes, r.links, r.errors, r.warnings),
                         ("workflow", 2, 1, 0, 0))

    def test_v1_object_links(self):
        data = read("healthy-workflow.json")
        data["version"] = 1
        data["links"] = [dict(zip(("id", "origin_id", "origin_slot", "target_id",
                                  "target_slot", "type"), data["links"][0]))]
        self.assertEqual(check_document(data).errors, 0)

    def test_dangling_and_backpointer(self):
        r = check_file(EXAMPLES / "broken-workflow.json")
        self.assertTrue({"LINK_NODE_MISSING", "INPUT_LINK_MISMATCH"} <= codes(r))

    def test_duplicate_nodes_and_links(self):
        data = read("healthy-workflow.json")
        data["nodes"].append(copy.deepcopy(data["nodes"][0]))
        data["links"].append(copy.deepcopy(data["links"][0]))
        self.assertTrue({"NODE_DUPLICATE", "LINK_DUPLICATE"} <= codes(check_document(data)))

    def test_wrong_slot(self):
        data = read("healthy-workflow.json")
        data["links"][0][2] = 9
        self.assertIn("LINK_PORT_MISSING", codes(check_document(data)))

    def test_known_datatype_mismatch(self):
        data = read("healthy-workflow.json")
        data["nodes"][1]["inputs"][0]["type"] = "AUDIO"
        self.assertIn("LINK_TYPE", codes(check_document(data)))

    def test_multiple_links_one_input(self):
        data = read("healthy-workflow.json")
        data["links"].append([2, 1, 0, 2, 0, "IMAGE"])
        data["nodes"][0]["outputs"][0]["links"].append(2)
        self.assertIn("INPUT_MULTIPLE_LINKS", codes(check_document(data)))

    def test_subgraph_boundary_uses_linkids(self):
        graph = {"id":"sample","nodes":[{"id":1, "type":"Example",
                 "inputs":[{"name":"value","type":"INT","link":1}],
                 "outputs":[{"name":"value","type":"INT","links":[2]}]}],
                 "inputNode":{"id":-10},"outputNode":{"id":-20},
                 "inputs":[{"name":"value","type":"INT","linkIds":[1]}],
                 "outputs":[{"name":"value","type":"INT","linkIds":[2]}],
                 "links":[[1,-10,0,1,0,"INT"],[2,1,0,-20,0,"INT"]]}
        data = {"nodes":[],"links":[],"version":0.4,"definitions":{"subgraphs":[graph]}}
        r = check_document(data)
        self.assertEqual((r.graphs,r.links,r.errors),(2,2,0))
        graph["outputs"][0]["linkIds"] = []
        self.assertIn("INPUT_LINK_MISMATCH", codes(check_document(data)))

    def test_malformed_ports_no_exception(self):
        data = read("healthy-workflow.json")
        data["nodes"][0]["outputs"] = [None]
        self.assertIn("PORT_FORMAT", codes(check_document(data)))

    def test_visual_widget_h3(self):
        data = {"nodes":[{"id":1,"mode":0,"type":"MiniMaxH3ImageToVideo",
                          "inputs":[{"name":n,"type":"INT","widget":{"name":n},"link":None}
                                    for n in ("width","height","length")],
                          "widgets_values":[960,544,240]}],"links":[],"version":0.4}
        r = check_document(data)
        self.assertIn("H3_FRAME_GRID", codes(r))
        data["nodes"][0]["widgets_values"] = [12,960,544,240]
        r = check_document(data)
        self.assertIn("H3_DYNAMIC_VALUES", codes(r))
        self.assertNotIn("H3_FRAME_GRID", codes(r))

    def test_linked_h3_widget_never_uses_stale_default(self):
        data = {"nodes":[
            {"id":1,"type":"MathExpression","outputs":[{"name":"v","type":"INT","links":[1]}]},
            {"id":2,"type":"MiniMaxH3ImageToVideo","inputs":[
                {"name":"length","type":"INT","widget":{"name":"length"},"link":1}],
             "widgets_values":[240]}],"links":[[1,1,0,2,0,"INT"]],"version":0.4}
        r = check_document(data)
        self.assertIn("H3_DYNAMIC_VALUES",codes(r))
        self.assertNotIn("H3_FRAME_GRID",codes(r))


class ApiTests(unittest.TestCase):
    def test_api_valid_and_wrapped(self):
        for data in (read("h3-api.json"), {"prompt":read("h3-api.json")}):
            r = check_document(data)
            self.assertEqual((r.format,r.h3_nodes,r.errors,r.warnings),("api",2,0,0))
            self.assertIn("H3_GUIDE_POSITION", codes(r))
            mapping = next(x.message for x in r.diagnostics if x.code=="H3_REF_BINDINGS")
            self.assertIn("<Audio 1> -> ref_video_audios.ref_video_audio_0", mapping)
            self.assertIn("<Audio 2> -> ref_audios.ref_audio_0", mapping)

    def test_api_missing_source(self):
        data = read("h3-api.json")
        data["8"]["inputs"]["latent"] = ["missing", 0]
        self.assertIn("API_SOURCE_MISSING", codes(check_document(data)))

    def test_api_cycle(self):
        data = {"1":{"class_type":"X","inputs":{"x":["2",0]}},
                "2":{"class_type":"X","inputs":{"x":["1",0]}}}
        self.assertIn("GRAPH_CYCLE", codes(check_document(data)))

    def test_snapshot_missing_type_and_port(self):
        data = {"1":{"class_type":"A","inputs":{}},
                "2":{"class_type":"B","inputs":{"x":["1",1]}},
                "3":{"class_type":"Unknown","inputs":{}}}
        info = {"A":{"output":["IMAGE"]},"B":{"input":{"required":{"y":["INT"]}}}}
        self.assertTrue({"API_NODE_UNAVAILABLE","API_PORT_MISSING","API_REQUIRED_INPUT"}
                        <= codes(check_document(data,info)))

    def test_negative_h3_anchor(self):
        data = read("h3-api.json")
        data["8"]["inputs"]["frame_idx"] = -1
        r = check_document(data)
        self.assertEqual(r.errors,0)
        self.assertTrue(any("frame 242 of 243" in x.message for x in r.diagnostics))

    def test_broken_h3_tags_grid_and_guide(self):
        r = check_file(EXAMPLES / "h3-broken-api.json")
        self.assertTrue({"H3_TAG_UNBOUND","H3_TAG_SYNTAX","H3_AUDIO_ORPHAN",
                         "H3_FRAME_GRID","H3_GUIDE_OUT_OF_RANGE"} <= codes(r))

    def test_prompt_never_echoed(self):
        data = read("h3-api.json")
        data["6"]["inputs"]["prompt"] = "secret-prompt-xyz <Picture 99>"
        self.assertNotIn("secret-prompt-xyz",json.dumps(check_document(data).as_dict()))

    def test_dynamic_values_not_invented(self):
        data = read("h3-api.json")
        data["6"]["inputs"]["length"] = ["5",0]
        data["6"]["inputs"]["prompt"] = ["5",0]
        r = check_document(data)
        self.assertTrue({"H3_DYNAMIC_VALUES","H3_PROMPT_DYNAMIC","H3_GUIDE_LENGTH_UNKNOWN"}
                        <= codes(r))


class InputTests(unittest.TestCase):
    def test_frame_grid(self):
        for requested in range(5, 3601):
            n = snapped_frames(requested)
            self.assertTrue(n >= requested and n-requested < 17 and n % 17 == 5)
        self.assertEqual(timeline("10")["middle_index"],121)
        for value in ("nan","Infinity","0","-2","151","hello"):
            with self.assertRaises(ValueError):
                timeline(value)

    def test_duplicate_keys_unicode_and_invalid(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "\u6d4b\u8bd5.json"
            path.write_text('{"a":1,"a":2}', encoding="utf-8")
            self.assertIn("JSON_DUPLICATE_KEY", codes(check_file(path)))
            path.write_text("{",encoding="utf-8")
            self.assertIn("JSON_PARSE", codes(check_file(path)))
            path.write_text('{"nodes":[],"links":[],"version":0.4}',encoding="utf-8-sig")
            self.assertEqual(check_file(path).errors,0)

    def test_small_random_malformed_documents(self):
        f = random.Random(9)
        samples = [None, True, 1, "bad", {}, [], {"id":1}, [1,1,0,2,0,"IMAGE"]]
        for _ in range(250):
            data = {"nodes":[f.choice(samples) for _ in range(3)],
                    "links":[f.choice(samples) for _ in range(3)],
                    "version":0.4}
            self.assertIsInstance(check_document(data).errors,int)

    def test_cli_exits(self):
        env = {**os.environ, "PYTHONIOENCODING":"utf-8"}
        args = [sys.executable,"-m","comfy_workflow_check","check","--json","--redact-names"]
        for name,expected in (("healthy-workflow.json",0),("broken-workflow.json",1)):
            r = subprocess.run(args+[str(EXAMPLES/name)],cwd=ROOT,env=env,
                               capture_output=True,text=True,encoding="utf-8")
            self.assertEqual(r.returncode,expected,r.stderr)
            self.assertEqual(json.loads(r.stdout)[0]["file"],"file-1")


if __name__ == "__main__":
    unittest.main()
