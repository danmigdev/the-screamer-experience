"""Tests of the content tools (no game data, CPU only by default):

    python tools/content/test_content.py [-v]

glTF reader/writer (both .gltf and .glb, data URIs, strides, normalized and sparse accessors,
strips and fans, matrices), the CC0 samples in both container formats, the pack builder's
checks, the .scpk round trip, the start paths, and the front-face winding as the engine's
camera (XMMatrixLookAtLH + PerspectiveFovLH, back-face culling, clockwise = front) sees it.
Samples are generated into a temporary folder. To also render them with a DXR-capable
GPU and the D3D12 debug layer, set TSE_DXR_TEST_EXE to the built tse.exe.
"""

import base64
import copy
import io
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import gltf_io as gl  # noqa: E402
import make_samples  # noqa: E402
import pack_build  # noqa: E402
import scpk  # noqa: E402

TMP = None


def setUpModule():
    global TMP
    TMP = tempfile.mkdtemp(prefix="content_test_")
    make_samples.make_car(TMP)
    make_samples.make_track(TMP)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def car_dir():
    return os.path.join(TMP, "cars", "cc0_roadster")


def track_dir():
    return os.path.join(TMP, "tracks", "cc0_greenhill_ring")


def build_ok(test, src, out):
    rep, path = pack_build.build(src, out)
    test.assertFalse(rep.errors, rep.text())
    test.assertEqual(path, out)
    return rep, scpk.read(out)


def png_bytes(color, size=(4, 4)):
    buf = io.BytesIO()
    Image.new("RGBA", size, color).save(buf, "PNG")
    return buf.getvalue()


# ---- engine camera math (DirectXMath replicas) ------------------------------------------------

def look_at_lh(eye, at, up=(0.0, 1.0, 0.0)):
    eye, at, up = (np.asarray(v, float) for v in (eye, at, up))
    z = at - eye
    z /= np.linalg.norm(z)
    x = np.cross(up, z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    return eye, x, y, z


def project(points, cam, fov=math.radians(62), width=1600, height=900):
    """Render-target pixel coordinates (x right, y down) of engine-space points."""
    eye, x, y, z = cam
    rel = points - eye
    vx, vy, vz = rel @ x, rel @ y, rel @ z
    f = 1.0 / math.tan(fov / 2)
    nx = vx / vz * f / (width / height)
    ny = vy / vz * f
    return np.stack([(nx + 1) / 2 * width, (1 - ny) / 2 * height], axis=-1), vz


def front_facing(tri_px):
    """D3D12 default rasterizer (FrontCounterClockwise = FALSE): clockwise in render-target
    space = front. In y-down coordinates clockwise means a positive signed area."""
    a, b, c = tri_px[:, 0], tri_px[:, 1], tri_px[:, 2]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    return area > 0


class GltfReaderWriter(unittest.TestCase):
    def make_asset(self):
        b = gl.GltfBuilder()
        tex = b.add_image(png_bytes((255, 0, 0, 255)), "image/png", "red", uri="tex/red.png")
        mat = b.add_material("m", (0.5, 0.5, 0.5, 1.0), tex, roughness=0.3, metallic=0.1, alpha_mode="MASK",
                             cutoff=0.4, double_sided=True)
        P = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0]], float)
        N = np.tile([0, 0, 1.0], (4, 1))
        UV = np.array([[0, 0], [2, 0], [0, 3], [2, 3]], float)
        C = np.array([[1, 1, 1, 1], [1, 0, 0, 1], [0, 1, 0, 1], [0, 0, 1, 0.5]], float)
        T = np.array([[0, 1, 2], [1, 3, 2]])
        mesh = b.add_mesh("quad", [{"positions": P, "normals": N, "uvs": UV, "colors": C, "indices": T,
                                    "material": mat}])
        child = b.add_node("child", mesh, translation=(1, 2, 3), rotation=(0, math.sin(0.3), 0, math.cos(0.3)),
                           scale=(2, 2, 2), root=False)
        b.add_node("root", children=[child], translation=(10, 0, 0))
        return b, (P, N, UV, C, T)

    def check_asset(self, g, ref):
        P, N, UV, C, T = ref
        nodes = {n.get("name"): (n, w) for _, n, w, _ in g.walk()}
        self.assertEqual(set(nodes), {"root", "child"})
        node, world = nodes["child"]
        prim = next(g.primitives(node["mesh"]))
        np.testing.assert_allclose(prim["positions"], P, atol=1e-6)
        np.testing.assert_allclose(prim["normals"], N, atol=1e-6)
        np.testing.assert_allclose(prim["uvs"][0], UV, atol=1e-6)
        np.testing.assert_allclose(prim["colors"], C, atol=1e-6)
        np.testing.assert_array_equal(prim["indices"], T.reshape(-1))
        # world = T(10,0,0) @ T(1,2,3) @ R(0.6 rad about Y) @ S(2)
        expect = np.eye(4)
        expect[:3, 3] = (11, 2, 3)
        c, s = math.cos(0.6), math.sin(0.6)
        expect[:3, :3] = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]) * 2
        np.testing.assert_allclose(world, expect, atol=1e-9)
        mat = g.json["materials"][prim["material"]]
        self.assertEqual(mat["alphaMode"], "MASK")
        self.assertTrue(mat["doubleSided"])
        data, mime, _ = g.image(0)
        self.assertEqual(mime, "image/png")
        self.assertEqual(Image.open(io.BytesIO(data)).getpixel((0, 0)), (255, 0, 0, 255))

    def test_gltf_and_glb(self):
        b, ref = self.make_asset()
        d = tempfile.mkdtemp(dir=TMP)
        b.write_gltf(os.path.join(d, "a.gltf"))
        g = gl.Gltf(os.path.join(d, "a.gltf"))
        self.check_asset(g, ref)
        self.assertEqual(len(g.files), 2, "external .bin and image are listed")
        gl.repack(os.path.join(d, "a.gltf"), os.path.join(d, "b.glb"))
        g2 = gl.Gltf(os.path.join(d, "b.glb"))
        self.check_asset(g2, ref)
        self.assertEqual(g2.files, [], "a .glb is self-contained")
        gl.repack(os.path.join(d, "b.glb"), os.path.join(d, "c.gltf"))
        self.check_asset(gl.Gltf(os.path.join(d, "c.gltf")), ref)

    def test_accessor_features(self):
        # Interleaved positions + normalized u8 colours (stride 16), u16 strip / fan indices,
        # a sparse accessor, a node matrix; buffer as a base64 data URI.
        verts = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0), (2, 0, 0)]
        inter = b"".join(struct.pack("<3f4B", *p, 255, 128, 0, 255) for p in verts)
        idx = struct.pack("<5H", 0, 1, 2, 3, 4) + b"\0\0"
        sp_idx = struct.pack("<2H", 1, 3)
        sp_val = struct.pack("<6f", 9, 9, 9, 8, 8, 8)
        buf = inter + idx + sp_idx + sp_val
        o_idx, o_si, o_sv = len(inter), len(inter) + len(idx), len(inter) + len(idx) + len(sp_idx)
        js = {
            "asset": {"version": "2.0"},
            "buffers": [{"byteLength": len(buf),
                         "uri": "data:application/octet-stream;base64," + base64.b64encode(buf).decode()}],
            "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(inter), "byteStride": 16},
                            {"buffer": 0, "byteOffset": o_idx, "byteLength": 10},
                            {"buffer": 0, "byteOffset": o_si, "byteLength": 4},
                            {"buffer": 0, "byteOffset": o_sv, "byteLength": 24}],
            "accessors": [{"bufferView": 0, "componentType": 5126, "count": 5, "type": "VEC3"},
                          {"bufferView": 0, "byteOffset": 12, "componentType": 5121, "normalized": True, "count": 5,
                           "type": "VEC4"},
                          {"bufferView": 1, "componentType": 5123, "count": 5, "type": "SCALAR"},
                          {"componentType": 5126, "count": 5, "type": "VEC3",
                           "sparse": {"count": 2, "indices": {"bufferView": 2, "componentType": 5123},
                                      "values": {"bufferView": 3}}}],
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "COLOR_0": 1}, "indices": 2, "mode": 5},
                                       {"attributes": {"POSITION": 0}, "indices": 2, "mode": 6},
                                       {"attributes": {"POSITION": 3}, "mode": 0}]}],
            "nodes": [{"mesh": 0, "matrix": [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 5, 6, 7, 1]}],
        }
        path = os.path.join(TMP, "features.gltf")
        with open(path, "w") as f:
            json.dump(js, f)
        g = gl.Gltf(path)
        (k, node, world, _), = list(g.walk())
        np.testing.assert_allclose(world[:3, 3], (5, 6, 7))
        strip, fan, points = list(g.primitives(0))
        np.testing.assert_allclose(strip["positions"], verts)
        np.testing.assert_allclose(strip["colors"][0], (1, 128 / 255, 0, 1))
        np.testing.assert_array_equal(gl.triangles_from(5, strip["indices"], 5), [[0, 1, 2], [2, 1, 3], [2, 3, 4]])
        np.testing.assert_array_equal(gl.triangles_from(6, fan["indices"], 5), [[0, 1, 2], [0, 2, 3], [0, 3, 4]])
        np.testing.assert_allclose(points["positions"], [(0, 0, 0), (9, 9, 9), (0, 0, 0), (8, 8, 8), (0, 0, 0)])

    def test_bad_files(self):
        path = os.path.join(TMP, "bad.gltf")
        with open(path, "w") as f:
            json.dump({"asset": {"version": "1.0"}}, f)
        with self.assertRaises(gl.GltfError):
            gl.Gltf(path)
        with open(path, "w") as f:
            json.dump({"asset": {"version": "2.0"}, "buffers": [{"byteLength": 4, "uri": "../outside.bin"}]}, f)
        with self.assertRaises(gl.GltfError):
            gl.Gltf(path)


class Samples(unittest.TestCase):
    def test_counts_match_generator(self):
        car = gl.Gltf(os.path.join(car_dir(), "models", "roadster.glb"))
        track = gl.Gltf(os.path.join(track_dir(), "models", "track.gltf"))
        for g, expect_nodes in ((car, {"body", "lamp_brake", "wheel_FL", "wheel_FR", "wheel_RL", "wheel_RR"}),
                                (track, {"road_asphalt", "terrain", "grandstand", "start_gantry", "grid_01"})):
            names = {n.get("name") for _, n, _, _ in g.walk()}
            self.assertTrue(expect_nodes <= names)
        self.assertIn("5552 triangles", gl.summary(car.path))

    def test_both_container_formats_build_identically(self):
        """Car .glb vs .gltf and track .gltf vs .glb give byte-identical runtime data."""
        for src_dir, model in ((car_dir(), "models/roadster.glb"), (track_dir(), "models/track.gltf")):
            other = model.rsplit(".", 1)[0] + (".gltf" if model.endswith(".glb") else ".glb")
            copy_dir = src_dir + "_repacked"
            shutil.copytree(src_dir, copy_dir)
            gl.repack(os.path.join(src_dir, model), os.path.join(copy_dir, other))
            os.remove(os.path.join(copy_dir, model))
            if model.endswith(".gltf"):
                shutil.rmtree(os.path.join(copy_dir, "models", "textures"))
                os.remove(os.path.join(copy_dir, "models", "track.bin"))
            with open(os.path.join(copy_dir, "pack.json")) as f:
                m = json.load(f)
            m[m["type"]]["model"] = other
            with open(os.path.join(copy_dir, "pack.json"), "w") as f:
                json.dump(m, f)
            _, a = build_ok(self, src_dir, os.path.join(TMP, "a.scpk"))
            rep, b = build_ok(self, copy_dir, os.path.join(TMP, "b.scpk"))
            self.assertEqual(a["vertices"].tobytes(), b["vertices"].tobytes())
            self.assertTrue(np.array_equal(a["indices"], b["indices"]))
            self.assertEqual(a["textures"], b["textures"])
            self.assertEqual(len(a["paths"]), len(b["paths"]))
            for p, q in zip(a["paths"], b["paths"]):
                self.assertTrue(np.array_equal(p, q))
            shutil.rmtree(copy_dir)


class CarPack(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rep, cls.path = pack_build.build(car_dir(), os.path.join(TMP, "car.scpk"))
        assert not rep.errors, rep.text()
        cls.pack = scpk.read(cls.path)

    def test_structure(self):
        p = self.pack
        self.assertEqual(scpk.validate(p), [])
        self.assertEqual(p["type"], scpk.TYPE_CAR)
        kinds = [q["kind"] for q in p["parts"]]
        self.assertEqual(kinds, [scpk.KIND_BODY] + [scpk.KIND_WHEEL] * 4 + [scpk.KIND_BRAKE_LAMP])
        self.assertEqual(p["meta"]["license"], "CC0-1.0")
        self.assertEqual(len(p["indices"]) // 3, 5552)
        self.assertEqual(p["texture_size"], 512)
        self.assertAlmostEqual(p["car"]["top_speed"] * pack_build.KMH_PER_MS, 255.0, places=3)
        self.assertAlmostEqual(p["car"]["wheelbase"], 2.58, places=2)

    def test_engine_axes(self):
        """Engine space: nose at -Z, front wheels at -Z, left wheels at +X, wheels on y = 0."""
        wheels = {q["name"]: q for q in self.pack["parts"] if q["kind"] == scpk.KIND_WHEEL}
        self.assertLess(wheels["wheel_FL"]["offset"][2], wheels["wheel_RL"]["offset"][2])
        self.assertGreater(wheels["wheel_FL"]["offset"][0], 0)
        self.assertLess(wheels["wheel_FR"]["offset"][0], 0)
        for w in wheels.values():
            self.assertAlmostEqual(w["offset"][1] - w["radius"], 0.0, places=2)
        v = self.pack["vertices"]
        rgb = np.stack([v["color"] & 255, (v["color"] >> 8) & 255, (v["color"] >> 16) & 255], axis=1)
        head = np.all(np.abs(rgb.astype(int) - (226, 232, 238)) <= 1, axis=1)  # headlight lenses
        self.assertGreater(head.sum(), 0)
        self.assertLess(v["pos"][head, 2].mean(), -1.5, "headlights at the nose (-Z)")
        lamp = self.pack["parts"][-1]
        idx = self.pack["indices"][lamp["start"]:lamp["start"] + lamp["count"]]
        self.assertGreater(v["pos"][idx, 2].mean(), 1.5, "brake lamps at the tail (+Z)")

    def test_winding_with_engine_camera(self):
        """Faces whose normal points to the camera are front faces for the D3D12 rasterizer."""
        v = self.pack["vertices"]
        idx = self.pack["indices"].reshape(-1, 3)
        body = self.pack["parts"][0]
        tris = idx[body["start"] // 3:(body["start"] + body["count"]) // 3]
        P = v["pos"].astype(np.float64)
        N = v["nrm"].astype(np.float64)
        a, b, c = P[tris[:, 0]], P[tris[:, 1]], P[tris[:, 2]]
        geo_n = np.cross(b - a, c - a)
        area = np.linalg.norm(geo_n, axis=1)
        # 1. Stored normals agree with the winding (cross(b - a, c - a) points outward).
        agree = np.einsum("ij,ij->i", geo_n, N[tris].mean(axis=1)) > 0
        self.assertGreater(area[agree].sum() / area.sum(), 0.99)
        # 2. The rasterizer keeps exactly the faces turned towards the camera.
        cen = (a + b + c) / 3
        for eye in ((6, 3, -6), (-6, 2, 5), (0, 8, 0.01), (7, 0.6, 0)):
            cam = look_at_lh(eye, (0, 0.5, 0))
            px, vz = project(P, cam)
            towards = np.einsum("ij,ij->i", geo_n, np.asarray(eye, float)[None, :] - cen) > 0
            ok = area > 1e-10
            self.assertTrue(np.array_equal(front_facing(px[tris])[ok], towards[ok]), "eye %s" % (eye,))
            self.assertGreater(towards.mean(), 0.2)

    def test_textures_round_trip(self):
        for png in self.pack["textures"]:
            im = Image.open(io.BytesIO(png))
            self.assertEqual(im.size, (512, 512))


class TrackPack(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rep, cls.path = pack_build.build(track_dir(), os.path.join(TMP, "track.scpk"))
        assert not rep.errors, rep.text()
        cls.pack = scpk.read(cls.path)

    def test_structure(self):
        p = self.pack
        self.assertEqual(scpk.validate(p), [])
        self.assertEqual(len(p["paths"]), 8)
        self.assertEqual(len(p["grid"]), 8)
        self.assertIsNotNone(p["sky"])
        self.assertEqual(Image.open(io.BytesIO(p["sky"])).size, (512, 256))
        self.assertEqual(p["environment"]["laps"], 3)

    def test_paths_start_at_slots(self):
        for path, slot in zip(self.pack["paths"], self.pack["grid"]):
            self.assertLess(np.linalg.norm(path[0, :3] - slot[:3]), 0.05)
            step = np.linalg.norm(np.diff(path[:, :3], axis=0), axis=1)
            self.assertLess(step.max(), 1.6)
            self.assertGreater(step.min(), 0.5)
            self.assertLess(np.linalg.norm(path[-1, :3] - path[0, :3]), 1.6, "closed: the end returns to the slot")
        # Away from the grid every path is the racing line itself.
        base = self.pack["paths"][0]
        for path in self.pack["paths"][1:]:
            mid = path[len(path) // 2, :3]
            self.assertLess(np.min(np.linalg.norm(base[:, :3] - mid[None, :], axis=1)), 0.75)

    def test_road_faces_up_in_engine_space(self):
        v, idx = self.pack["vertices"], self.pack["indices"].reshape(-1, 3)
        P = v["pos"].astype(np.float64)
        # Triangles under the racing line (the road): seen from above, they must be front faces.
        line = self.pack["paths"][0]
        sel = idx
        cen = P[sel].mean(axis=1)
        near = np.zeros(len(sel), bool)
        for q in line[::25, :3]:
            near |= np.linalg.norm(cen - q[None, :], axis=1) < 3.0
        tri = P[sel[near]]
        self.assertGreater(len(tri), 50)
        up = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])[:, 1]
        self.assertTrue((up > 0).all(), "cross(b - a, c - a) points up for every road triangle")
        for q in line[::200, :3]:
            cam = look_at_lh(q + np.array([0.0, 30.0, 0.01]), q)
            inview = np.linalg.norm(tri.mean(axis=1) - q[None, :], axis=1) < 25.0
            px, vz = project(tri[inview].reshape(-1, 3), cam)
            self.assertTrue(inview.any())
            self.assertTrue(front_facing(px.reshape(-1, 3, 2)).all(), "seen from above, the road is front-facing")


class BuilderChecks(unittest.TestCase):
    def variant(self, edit, src=None):
        """Copy of the car pack with edit(manifest, folder) applied; returns the report."""
        src = src or car_dir()
        d = tempfile.mkdtemp(dir=TMP)
        dst = os.path.join(d, os.path.basename(src))
        shutil.copytree(src, dst)
        with open(os.path.join(dst, "pack.json")) as f:
            m = json.load(f)
        edit(m, dst)
        with open(os.path.join(dst, "pack.json"), "w") as f:
            json.dump(m, f)
        rep, path = pack_build.build(dst, check_only=True)
        self.assertIsNone(path)
        return rep

    def assert_error(self, rep, text):
        self.assertTrue(any(text in e for e in rep.errors), "%r not in %s" % (text, rep.errors))

    def test_original_work_required(self):
        self.assert_error(self.variant(lambda m, d: m.update(original_work=False)), "original_work")

    def test_forward_axis(self):
        self.assert_error(self.variant(lambda m, d: m["car"].update(forward="-Z")), "front wheels are behind")

    def test_units(self):
        def centimetres(m, d):
            path = os.path.join(d, "models", "roadster.glb")
            g = gl.Gltf(path)
            js = g.json
            root = js["scenes"][0]["nodes"][0]
            js["nodes"][root]["scale"] = [100.0, 100.0, 100.0]
            text = json.dumps(js, separators=(",", ":")).encode()
            text += b" " * ((4 - len(text) % 4) % 4)
            binary = g.buffers[0]
            with open(path, "wb") as f:
                f.write(struct.pack("<III", gl.GLB_MAGIC, 2, 28 + len(text) + len(binary)))
                f.write(struct.pack("<II", len(text), gl.CHUNK_JSON) + text)
                f.write(struct.pack("<II", len(binary), gl.CHUNK_BIN) + binary)
        self.assert_error(self.variant(centimetres), "must be in metres")

    def test_missing_wheel_node(self):
        self.assert_error(self.variant(lambda m, d: m["car"]["wheels"].update(FL="nope")), "car.wheels.FL")

    def test_forbidden_file(self):
        def add(m, d):
            with open(os.path.join(d, "SKY.MLB"), "wb") as f:
                f.write(b"x" * 64)
        self.assert_error(self.variant(add), "original game's formats")

    def test_licence_file(self):
        self.assert_error(self.variant(lambda m, d: m.update(license_file="../LICENSE.txt")), "relative path")

    def test_dimensions_mismatch(self):
        self.assert_error(self.variant(lambda m, d: m["car"]["dimensions"].update(length=3.0)), "dimensions.length")

    def test_track_line_off_road(self):
        def shift(m, d):
            p = os.path.join(d, "lines", "racing_line.json")
            with open(p) as f:
                js = json.load(f)
            js["points"] = [[x + 40.0, y, z, b] for x, y, z, b in js["points"]]
            with open(p, "w") as f:
                json.dump(js, f)
        self.assert_error(self.variant(shift, track_dir()), "lies on the road")

    def test_zip_input(self):
        z = os.path.join(TMP, "car_pack.zip")
        shutil.make_archive(z[:-4], "zip", os.path.dirname(car_dir()), "cc0_roadster")
        rep, path = pack_build.build(z, os.path.join(TMP, "from_zip.scpk"))
        self.assertFalse(rep.errors, rep.text())
        rep, ref = pack_build.build(car_dir(), os.path.join(TMP, "from_folder.scpk"))
        with open(path, "rb") as f, open(ref, "rb") as g:
            self.assertEqual(f.read(), g.read(), "zip and folder give the same .scpk")


@unittest.skipUnless(os.name == "nt" and os.environ.get("TSE_DXR_TEST_EXE"), "Set TSE_DXR_TEST_EXE for DXR validation")
class DxrBuffers(unittest.TestCase):
    def render(self, *options, runtime="disabled"):
        track = os.path.join(TMP, "dxr_track.scpk")
        car = os.path.join(TMP, "dxr_car.scpk")
        build_ok(self, track_dir(), track)
        build_ok(self, car_dir(), car)
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        engine = os.path.abspath(os.environ["TSE_DXR_TEST_EXE"])
        if runtime == "missing":
            # Test a package before optional components are installed. Never
            # rename a library in the user's working installation.
            folder = tempfile.mkdtemp(dir=TMP)
            engine = shutil.copyfile(engine, os.path.join(folder, "tse.exe"))
        elif runtime == "disabled":
            options = (*options, "--no-streamline")
        else:
            self.assertEqual(runtime, "default")
        args = [engine, "--track-pack", track, "--car-pack", car,
                "--debug-layer", *options, "--frames", "8", "--width", "640",
                "--height", "480", "--music", "off", "--settings", os.path.join(TMP, "settings.json")]
        run = subprocess.run(args, cwd=TMP, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             errors="replace", timeout=120, startupinfo=startup, creationflags=subprocess.CREATE_NO_WINDOW)
        self.assertEqual(run.returncode, 0, run.stdout)
        self.assertIn("D3D12 debug layer enabled", run.stdout)
        self.assertIn("D3D12 debug layer: 0 warnings / errors in total", run.stdout)
        return run.stdout

    def test_scratch_initial_states(self):
        self.assertRegex(self.render("--allow-uma-dxr", "--mode", "off"), r"Ray tracing: [1-9]\d* BLAS")

    def test_forced_raster_without_streamline(self):
        for mode in ("dlaa", "quality"):
            with self.subTest(mode=mode):
                log = self.render("--force-raster", "--allow-uma-dxr", "--mode", mode)
                self.assertIn("disabled by --force-raster", log)
                self.assertNotRegex(log, r"Ray tracing: \d+ BLAS")
                self.assertIn("Rendering: Raster lighting (ray tracing disabled)", log)
                self.assertIn("Rendering: Native resolution (Streamline disabled)", log)
                self.assertIn("Rendered 8 frames, final mode Off, render 640x480", log)

    def test_missing_optional_runtime_preserves_native_output(self):
        for mode in ("dlaa", "quality"):
            with self.subTest(mode=mode):
                log = self.render("--mode", mode, runtime="missing")
                if not re.search(r"Adapter \d+: .*? \(vendor 0x10DE,", log, re.I):
                    self.skipTest("Missing runtime lookup requires an NVIDIA adapter")
                self.assertIn("DLSS status: sl.interposer.dll not found", log)
                self.assertIn("Rendering: Native resolution (DLSS and DLAA unavailable)", log)
                self.assertIn("Rendered 8 frames, final mode Off, render 640x480", log)

    def test_selected_non_nvidia_adapter_skips_dlss_plugin(self):
        baseline = self.render("--force-raster", "--mode", "off")
        adapters = re.findall(r"Adapter (\d+): .*? \(vendor 0x([\da-fA-F]+),", baseline)
        self.assertTrue(adapters, baseline)
        index = next((i for i, vendor in adapters if int(vendor, 16) != 0x10DE), None)
        if index is None:
            self.skipTest("No non-NVIDIA adapter available for the fallback check")
        log = self.render("--adapter", index, "--mode", "quality", runtime="default")
        self.assertIn(f"Using adapter {index}:", log)
        self.assertIn("DLSS status: unavailable on selected adapter", log)
        self.assertNotIn("Missing NGX context", log)
        self.assertIn("Rendering: Native resolution (DLSS and DLAA unavailable)", log)
        self.assertIn("Rendered 8 frames, final mode Off, render 640x480", log)


class ScpkFormat(unittest.TestCase):
    def test_truncated(self):
        src = os.path.join(TMP, "car.scpk")
        if not os.path.exists(src):
            pack_build.build(car_dir(), src)
        with open(src, "rb") as f:
            data = f.read()
        bad = os.path.join(TMP, "truncated.scpk")
        with open(bad, "wb") as f:
            f.write(data[:len(data) // 2])
        with self.assertRaises(scpk.ScpkError):
            scpk.read(bad)

    def test_unknown_chunk_skipped(self):
        w = scpk.ScpkWriter(scpk.TYPE_CAR)
        w.chunk("ZZZZ", b"abc")
        w.meta({"id": "x"})
        path = os.path.join(TMP, "unknown.scpk")
        w.write(path)
        p = scpk.read(path)
        self.assertEqual(p["tags"], ["ZZZZ", "META"])
        self.assertEqual(p["meta"]["id"], "x")


if __name__ == "__main__":
    unittest.main()
