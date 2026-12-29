"""Strict edition checks with one invented day circuit and two different rosters."""

import contextlib
from copy import deepcopy
from hashlib import sha256
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zlib

import numpy as np
from PIL import Image

from test_s2_verify import gates, write_sources, write_synthetic_hd, write_track
import s2_verify_edition as edition
import scrm_io
import s2_export
import surfaces


def chunk(name, data):
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))


def synthetic_png(size, channels, raw, interlace=0, *, truncate=False):
    header = struct.pack(">IIBBBBB", *size, 8, 6 if channels == 4 else 0, 0, 0, interlace)
    data = zlib.compress(raw)
    if truncate:
        data = data[:-1]  # remove a checksum byte after all the pixels
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", data[:1])
            + chunk(b"IDAT", data[1:]) + chunk(b"IEND", b""))


class EditionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "output"
        self.gates = self.root / "measured.json"
        self.day = self.root / "S2MAP8D.scrm"
        self.other = self.root / "S2MAP8D_cars2.scrm"
        self.enterContext(mock.patch.multiple(edition.s2_track, TRACKS={"MAP8": ("test",)},
                                              OPTIONAL_ARCHIVES={"MAP8H11.DAT"}))
        self.enterContext(mock.patch.multiple(edition.s2_cars, DEFAULT_CARS=[(9, 1)],
                                              TEAMS={9: "test"}, MODELS={1: "test"}))
        write_sources(self.root)
        for path, model in ((self.day, "s2_91"), (self.other, "s2_92")):
            scene = write_track(path)
            scene.parts[1][0] = model + "_body"
            scene.surf.entries[1].flags = surfaces.FLAG_ROAD
            scene.surf.entries[1].grip_raw = (1., 1., 1.)
            scrm_io.save_scrm(scene, path)

    def check_run(self, *, measured=None, hd=False, compare_hd=None, error=None):
        args = [str(self.root), str(self.root), str(self.out)]
        if measured is None:
            args.append("--structure-only")
        else:
            text = measured if isinstance(measured, str) else json.dumps(measured)
            self.gates.write_text(text, encoding="utf-8")
            args.extend(["--gates", str(self.gates)])
        if hd:
            args.append("--require-hd")
        if compare_hd:
            args.extend(["--compare-hd", str(compare_hd)])
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = edition.main(args)
        report = json.loads((self.out / "edition.json").read_bytes())
        self.assertEqual(code, int(error is not None), report)
        self.assertEqual(report["failed"], bool(code))
        if error is not None:
            self.assertIn(error, json.dumps(report))
        return report

    def test_require_both_rosters_in_recipe_order(self):
        report = self.check_run()
        self.assertEqual(report["scope"], "structure only")
        self.assertNotIn("gate_reference_sha256", report)
        self.assertEqual(report["optional_absent"], ["S2MAP8N"])
        self.assertEqual([r["gates"] for r in report["entries"]], ["SKIP", "SKIP"])
        self.other.write_bytes(self.day.read_bytes())
        self.check_run(error="unexpected car identities")
        self.other.unlink()
        rows = self.check_run(error="missing required export")["entries"]
        self.assertEqual([r["cpu"] for r in rows], ["PASS", "FAIL"])

    def test_unknown_or_partial_optional_layout_is_not_an_omission(self):
        self.other.rename(self.root / "S2MAP9N.scrm")
        self.check_run(error="unknown export identifier")
        (self.root / "S2MAP9N.scrm").rename(self.other)
        Path(edition.s2_track.gfx_dir(self.root, "MAP8", True, 2)).mkdir()
        self.check_run(error="day-only circuit")

    def test_rosters_cannot_disagree_on_a_valid_track_or_duplicate_an_owner(self):
        scene = scrm_io.load_scrm(self.other)
        scene.vertices["pos"][0, 0] -= 1
        scrm_io.save_scrm(scene, self.other)
        self.check_run(error="different track geometry")
        scene.vertices["pos"][0, 0] += 1
        scene.paths[1][8, 0] += 0.1
        scrm_io.save_scrm(scene, self.other)
        self.check_run(error="different track geometry or racing lines")
        scene.parts.append(scene.parts[1].copy())
        scrm_io.save_scrm(scene, self.other)
        self.check_run(error="duplicate body for owner")

    def test_paired_layout_changes_are_visible_even_with_the_same_gate_reference(self):
        measured = {"S2MAP8D": gates()}

        def identities():
            report = self.check_run(measured=measured)
            rows = report["entries"]
            exports = [row["export_sha256"] for row in rows]
            self.assertEqual(exports, [sha256(p.read_bytes()).hexdigest() for p in (self.day, self.other)])
            self.assertNotEqual(exports[0], exports[1])
            layout, = {row["layout_sha256"] for row in rows}
            self.assertRegex(layout, r"^[0-9a-f]{64}$")
            return report["gate_reference_sha256"], layout

        reference, previous = identities()
        for edit in ("line", "triangle"):
            for path in (self.day, self.other):
                scene = scrm_io.load_scrm(path)
                if edit == "line":
                    scene.paths[1][8, 0] += 0.1
                else:
                    scene.vertices["pos"][0, 0] -= 1
                scrm_io.save_scrm(scene, path)
            digest, changed = identities()
            self.assertEqual(digest, reference)
            self.assertNotEqual(changed, previous)
            previous = changed

    def test_changed_export_during_pack_check_cannot_identify_the_checked_layout(self):
        check_pack = edition.check_pack

        def replace(path, *args):
            status = check_pack(path, *args)
            if path == self.day:
                path.write_bytes(self.other.read_bytes())
            return status

        with mock.patch.object(edition, "check_pack", replace):
            report = self.check_run(measured={"S2MAP8D": gates()}, error="export changed during verification")
        failed, other = report["entries"]
        self.assertEqual((failed["cpu"], failed["hd"], failed["gates"]), ("FAIL", "SKIP", "SKIP"))
        self.assertEqual(other["cpu"], "PASS")
        self.assertNotIn("export_sha256", failed)
        self.assertNotIn("layout_sha256", failed)

    def glow_scene(self):
        # Two frames with a padding gap. Only the first has direct vertex
        # references. The palette contains haze, a neutral edge and a tint
        # with more green than blue.
        gfx = Path(edition.s2_track.gfx_dir(self.root, "MAP8", False))
        colours = bytes([0, 0, 0, 1, 11, 11, 11, 21, 21, 1, 14, 13, 63, 0, 1])
        (gfx / "MAP8.COL").write_bytes(colours.ljust(768, b"\0"))
        frames = (80, 95)
        blob = bytearray(512)
        struct.pack_into("<8i", blob, 0, s2_export.MAT_GLOW, 16, 4, 1, 2, 0, *frames)
        for path in (self.day, self.other):
            scene = scrm_io.load_scrm(path)
            scene.vertices["tex_base"][:3] = frames[0]
            scene.vertices["pattern"][:3] = 0x106
            scene.vertices["tex_size"][:3] = 4 | (1 << 16)
            pixels = np.frombuffer(scene.atlas, np.uint8).reshape(-1, 4).copy()
            for base in frames:
                for row in (base, base + 256):
                    blob[row:row + 5] = bytes(range(5))
                    # Recolouring may replace RGB, but never coverage.
                    pixels[row:row + 5, :3] = (255, 255, 255)
                    pixels[row:row + 5, 3] = (0, 0, 255, 255, 255)
            scene.atlas = pixels.tobytes()
            scrm_io.save_scrm(scene, path)
        (gfx / "MAP8.MLB").write_bytes(blob)
        return frames

    def test_glow_cutout_checks_each_track_corner(self):
        self.glow_scene()
        self.check_run()
        scene = scrm_io.load_scrm(self.other)
        scene.vertices["pattern"][2] = 5
        scrm_io.save_scrm(scene, self.other)
        rows = self.check_run(error="glow cutout pattern")["entries"]
        self.assertEqual([row["cpu"] for row in rows], ["PASS", "FAIL"])

    def test_glow_triangle_cannot_lose_its_first_corner(self):
        for field in ("tex_base", "tex_size"):
            with self.subTest(field=field):
                self.glow_scene()
                scene = scrm_io.load_scrm(self.other)
                scene.vertices[field][0] -= 1
                scene.vertices["pattern"][0] = 5
                scrm_io.save_scrm(scene, self.other)
                self.check_run(error="inconsistent glow material")

    def test_glow_alpha_uses_source_palette_in_both_rosters(self):
        first, later = self.glow_scene()
        self.check_run()
        for address in (first, first + 1, first + 2, first + 3, later + 256 + 4):
            with self.subTest(address=address):
                for path in (self.day, self.other):
                    scene = scrm_io.load_scrm(path)
                    pixels = bytearray(scene.atlas)
                    pixels[address * 4 + 3] ^= 255
                    scene.atlas = bytes(pixels)
                    scrm_io.save_scrm(scene, path)
                rows = self.check_run(error="glow alpha")["entries"]
                self.assertEqual([row["cpu"] for row in rows], ["FAIL", "FAIL"])
                self.glow_scene()

    def test_surface_data_must_match_source_even_when_rosters_agree(self):
        baseline = [path.read_bytes() for path in (self.day, self.other)]
        for field, value in (("grip_raw", (1., 0.9, 1.)), ("bump", 2),
                             ("cls", surfaces.CID["water"]), ("flags", surfaces.FLAG_VERGE),
                             ("smoke", 1), ("dispersion", 1), ("roll", 1), ("skid", 1),
                             ("default_tyre", 1)):
            with self.subTest(field=field):
                for path, data in zip((self.day, self.other), baseline):
                    path.write_bytes(data)
                    scene = scrm_io.load_scrm(path)
                    target = scene.surf if field == "default_tyre" else scene.surf.entries[1]
                    setattr(target, field, value)
                    scrm_io.save_scrm(scene, path)
                rows = self.check_run(error="SURF")["entries"]
                self.assertEqual([r["cpu"] for r in rows], ["FAIL", "FAIL"])

    def test_surface_effects_follow_the_referenced_road_kind(self):
        source = self.root / "DATA/MAP8/MAP8DAT.DTR"
        source.write_text(source.read_text().replace("d0 d0 d0 d0 d0", "d0 d3 d17 d2 d5"))
        for path in (self.day, self.other):
            scene = scrm_io.load_scrm(path)
            entry = scene.surf.entries[1]
            entry.smoke, entry.dispersion, entry.roll, entry.skid = 3, 17, 2, 5
            # A material may refer to a derived class with its own defaults.
            scene.surf.entries.append(surfaces.Entry(1, flags=surfaces.FLAG_DERIVED, roll=4))
            scene.surf.materials[(0, 0)] = 2
            scrm_io.save_scrm(scene, path)
        self.check_run()
        # An unused entry is irrelevant until referenced, even if only by a material.
        unused = deepcopy(entry)
        unused.roll, unused.skid = entry.skid, entry.roll
        scene.surf.entries.append(unused)
        scrm_io.save_scrm(scene, self.other)
        self.check_run()
        scene.surf.materials[(0, 0)] = 3
        scrm_io.save_scrm(scene, self.other)
        rows = self.check_run(error="SURF entry 3")["entries"]
        self.assertEqual([r["cpu"] for r in rows], ["PASS", "FAIL"])

    def test_float32_source_grip_and_material_only_tag(self):
        source = self.root / "DATA/MAP8/MAP8DAT.DTR"
        source.write_text(source.read_text().replace("f1 f1 f1", "f1.2 f1.3 f1.4"))
        for path in (self.day, self.other):
            scene = scrm_io.load_scrm(path)
            scene.surf.entries[1].grip_raw = (1.2, 1.3, 1.4)
            scrm_io.save_scrm(scene, path)
        self.check_run()
        scene.surf.entries.append(surfaces.Entry(1, kind=33, flags=surfaces.FLAG_ROAD,
                                                grip_raw=(1.2, 1.3, 1.5)))
        scene.surf.materials[(0, 0)] = 2
        scrm_io.save_scrm(scene, self.other)
        rows = self.check_run(error="SURF entry 2")["entries"]
        self.assertEqual([r["cpu"] for r in rows], ["PASS", "FAIL"])

    def test_material_only_source_zero_and_derived_grip(self):
        source = self.root / "DATA/MAP8/MAP8DAT.DTR"
        source.write_text(source.read_text().replace("END_LIST", "* extra\nd0 f0 f0 f0 d0 d0 d0 d7 d0\nEND_LIST"))
        scene = scrm_io.load_scrm(self.other)
        surf = scene.surf
        # A source ID of zero with zero grip still has source-backed effects.
        road = surfaces.Entry(surfaces.CID["asphalt"], flags=surfaces.FLAG_ROAD, kind=0, roll=7)
        unused = deepcopy(surf.entries[1])
        unused.kind, unused.roll = -1, 8
        unused.flags |= surfaces.FLAG_DERIVED
        surf.entries.extend([road, unused])
        surf.materials[(0, 0)] = 2
        scrm_io.save_scrm(scene, self.other)
        self.check_run()
        road.roll = 8
        scrm_io.save_scrm(scene, self.other)
        self.check_run(error="source road kind")
        # A derived row needs its marker and cannot retain source-only grip.
        road.kind = -1
        for index in (2, 3):
            with self.subTest(index=index):
                surf.materials[(0, 0)] = index
                scrm_io.save_scrm(scene, self.other)
                rows = self.check_run(error=f"SURF entry {index}")["entries"]
                self.assertEqual([r["cpu"] for r in rows], ["PASS", "FAIL"])

    def two_faces(self, path):
        scene = scrm_io.load_scrm(path)
        extra = len(scene.vertices)
        scene.vertices = np.concatenate((scene.vertices, scene.vertices[:1]))
        scene.vertices["pos"][[0, 1, 2, extra]] = [(-140, 0, -140), (-140, 0, 140),
                                                  (140, 0, 140), (140, 0, -140)]
        scene.indices = np.insert(scene.indices, 3, [0, 2, extra])
        scene.parts[0][2] += 3
        scene.parts[1][1] += 3
        scene.surf.track_tris = 2
        scene.surf.tri_keys = scene.indices[:6].reshape(2, 3)
        return scene

    def test_empty_and_derived_faces_even_when_rosters_agree(self):
        scenes = {path: self.two_faces(path) for path in (self.day, self.other)}
        for path, scene in scenes.items():
            scene.surf.face_ids = np.array([1, 0], np.uint8)
            scene.surf.entries.append(surfaces.Entry(surfaces.CID["grass"], flags=surfaces.FLAG_DERIVED,
                                                      grip=(1., .5, .25), roll=4))
            scene.surf.materials[(0, 0)] = 2
            scrm_io.save_scrm(scene, path)
        self.check_run()
        for index, field, value in ((0, "grip_raw", (0., .5, 0.)), (0, "skid", 1), (0, "bump", 1),
                                    (0, "grip", (0., 0., .5)), (0, "flags", surfaces.FLAG_DERIVED),
                                    (2, "grip_raw", (0., 0., 1e-35)), (2, "cls", 0)):
            with self.subTest(index=index, field=field):
                for path, scene in scenes.items():
                    scene.surf.face_ids[1] = index
                    with mock.patch.object(scene.surf.entries[index], field, value):
                        scrm_io.save_scrm(scene, path)
                rows = self.check_run(error=f"SURF entry {index}")["entries"]
                self.assertEqual([r["cpu"] for r in rows], ["FAIL", "FAIL"])

    def test_compare_surface_assignments_in_face_order_independent_of_entry_ids(self):
        # Two adjacent triangles have distinct tags. The second roster
        # stores the same entries in a different order.
        for path in (self.day, self.other):
            scene = self.two_faces(path)
            surf = scene.surf
            surf.entries.append(surfaces.Entry(surfaces.CID["grass"], flags=surfaces.FLAG_DERIVED,
                                               smoke=1, dispersion=19, roll=2, skid=4))
            surf.face_ids = np.array([1, 2], np.uint8)
            if path == self.other:
                surf.entries[1:] = surf.entries[:0:-1]
                surf.face_ids = surf.face_ids[::-1]
            scrm_io.save_scrm(scene, path)
        self.check_run()
        surf.face_ids = surf.face_ids[::-1]
        scrm_io.save_scrm(scene, self.other)
        self.check_run(error="different surface assignments")
        surf.face_ids = surf.face_ids[::-1]
        for field in ("grip", "smoke", "dispersion", "roll", "skid"):
            with self.subTest(field=field):
                with mock.patch.object(surf.entries[1], field, (0., 0., 0.75) if field == "grip" else 0):
                    scrm_io.save_scrm(scene, self.other)
                self.check_run(error="different surface assignments")

    def test_orphan_pane_mask_cannot_hide_in_an_optional_layout(self):
        Image.new("L", (1, 1)).save(self.root / "S2MAP8N_hd_panes.png")
        self.check_run(error="HD mask without export")

    def test_broken_scene_does_not_hide_second_roster(self):
        data = bytearray(self.day.read_bytes())
        struct.pack_into("<I", data, data.index(b"SURF") + 24, 2)
        self.day.write_bytes(data)
        rows = self.check_run(error="SURF")["entries"]
        self.assertEqual([r["cpu"] for r in rows], ["FAIL", "PASS"])
        self.day.write_bytes(self.day.read_bytes()[:42])
        self.check_run(error="invalid .scrm header")

    def test_gates_are_complete_typed_and_forward(self):
        e = gates()
        report = self.check_run(measured={"S2MAP8D": e})
        rows = report["entries"]
        self.assertEqual(report["scope"], "structure and supplied gates")
        self.assertEqual(report["gate_reference_sha256"], sha256(self.gates.read_bytes()).hexdigest())
        self.assertEqual([r["gates"] for r in rows], ["PASS", "PASS"])
        self.assertEqual([r["checked_lines"] for r in rows], [10, 10])
        self.assertEqual([r["checked_checkpoints_per_line"] for r in rows], [2, 2])
        self.check_run(measured={}, error="missing measured planes")
        self.check_run(measured={"S2MAP8D": e, "S2MAP8N": e}, error="unexpected gate identifiers")
        for key, bad in (("normal", [False, 1]), ("half_width", "20"), ("point", [28, None])):
            broken = gates()
            broken["finish"][key] = bad
            self.check_run(measured={"S2MAP8D": broken}, error="finite numbers")
        e["finish"]["normal"] = [0, -1]
        self.check_run(measured={"S2MAP8D": e}, error="reversed finish")
        e = gates()
        e["checkpoints"].reverse()
        self.check_run(measured={"S2MAP8D": e}, error="checkpoint order")

    def test_crossing_must_be_a_point_on_the_finite_gate(self):
        evidence = dict(finish=dict(point=[1, 0], normal=[0, 1], half_width=0.5),
                        checkpoints=[dict(id="top", point=[0, 1], normal=[-1, 0], half_width=0.5)])
        # A single sample exactly on the finish is valid. The two samples
        # along its infinite extension on the opposite side are irrelevant.
        path = np.array([(1, 0, -1), (1, 0, 0), (1, 0, 1), (-1, 0, 1),
                         (-1, 0, 0), (-2, 0, 0), (-2, 0, -1)], dtype=float)
        edition.check_planes([path], evidence)
        along = np.insert(path, 2, [1.25, 0, 0], axis=0)
        with self.assertRaisesRegex(ValueError, "line 1 runs along finish"):
            edition.check_planes([path, np.roll(along, -2, axis=0)], evidence)
        top = np.insert(path, 3, [[0, 0, 1], [0, 0, 1.25]], axis=0)
        with self.assertRaisesRegex(ValueError, "runs along top"):
            edition.check_planes([top], evidence)

    def test_diagonal_overlap_and_adjacent_forward_crossing(self):
        evidence = dict(finish=dict(point=[0, 0], normal=[1, 3], half_width=7),
                        checkpoints=[dict(id="top", point=[0, 6], normal=[-1, 0], half_width=1)])
        path = np.array([(0, 0, -1), (3, 0, -1), (6, 0, -2), (6, 0, 6),
                         (-30, 0, 6), (-30, 0, -5)], dtype=np.float32)
        with self.assertRaisesRegex(ValueError, "runs along finish"):
            edition.check_planes([path], evidence)
        # A single float32 step off the gate is a distinct sample.
        path[2, 2] = np.nextafter(path[2, 2], np.float32(0))
        edition.check_planes([path], evidence)

    def test_coincident_crossings_are_not_progress_under_normal_scaling(self):
        path = np.array([(1, 0, -1), (1, 0, 1), (-2, 0, 1), (-2, 0, -1)], dtype=np.float32)
        finish = dict(point=[1, -0.5], normal=[0, 1], half_width=0.25)
        a = dict(point=[0, 0], normal=[1, 3], half_width=1.5)
        # All three finite gates cross the first edge at exactly one third.
        for b in (dict(a, normal=[7, 21]), dict(a, point=[1.5, -0.5])):
            for start, gates in ((finish, [dict(a, id="first"), dict(b, id="second")]),
                                 (a, [dict(b, id="second")])):
                with self.subTest(start=start, gates=gates), self.assertRaisesRegex(ValueError, "checkpoint order"):
                    edition.check_planes([path], dict(finish=start, checkpoints=gates))

        # A representable step along the normal is real progress on the same edge.
        for z in (np.float32(-0.5), np.float64(-0.75)):
            start = dict(finish, point=[1, float(z)])
            after = float(np.nextafter(z, type(z)(0)))
            adjacent = dict(finish, point=[1, after], id="next")
            edition.check_planes([path], dict(finish=start, checkpoints=[adjacent]))

    def test_disjoint_finite_gates_can_share_a_supporting_line(self):
        path = np.array([(1, 0, -1), (1, 0, 1), (0, 0, 1), (0, 0, -1),
                         (-1, 0, -1), (-1, 0, 1), (-2, 0, 1), (-2, 0, -1)], dtype=np.float32)
        finish = dict(point=[1, 0], normal=[0, 1], half_width=0.25)
        other = dict(id="return", point=[-1, 0], normal=[0, 7], half_width=0.25)
        edition.check_planes([path], dict(finish=finish, checkpoints=[other]))

    def test_finite_width_uses_stored_endpoints_before_subtraction(self):
        # At Z=0, one fifth of the way along the first edge, the stored
        # coordinates give X=1+2**-27. A float32 edge delta puts X below 1.
        path = np.array([(0.01, 0, -1), (4.96, 0, 4), (-3, 0, 4), (-3, 0, -1)], dtype=np.float32)
        narrow = dict(point=[0, 0], normal=[0, 1], half_width=1)
        top = dict(point=[0, 4], normal=[-1, 0], half_width=0.25)
        for line in (path, np.roll(path, -1, axis=0)):
            for finish, other in ((narrow, top), (top, narrow)):
                with self.subTest(wrap=line[0, 2] == 4, finish=finish):
                    with self.assertRaisesRegex(ValueError, "half-width"):
                        edition.check_planes([line], dict(finish=finish, checkpoints=[dict(other, id="next")]))
            for width in (1 + 2**-27, 1.25):
                edition.check_planes([line], dict(finish=dict(narrow, half_width=width),
                                                  checkpoints=[dict(top, id="next")]))
            for change in (dict(half_width=0.5), dict(half_width=1.25, normal=[0, -1])):
                with self.assertRaises(ValueError):
                    edition.check_planes([line], dict(finish=dict(narrow, **change),
                                                      checkpoints=[dict(top, id="next")]))

    def test_finite_width_cannot_hide_a_reverse_or_second_forward_hit(self):
        # Both extra crossings are at X=1-2**-25 in the stored coordinates.
        # Subtracting the edge endpoints in float32 puts them outside X=1.
        reverse = [(-0.5, -1), (-0.5, 4), (4.956, 4), (0.011, -1)]
        twice = [(-0.5, -1), (-0.5, 4), (-3, 4), (-3, -4), (4.956, -4), (0.011, 1), (3, 1), (3, -1)]
        for points, x, direction, error in ((reverse, 0, 1, "reversed"), (twice, -2, -1, "2 forward")):
            path = np.array([(a, 0, b) for a, b in points], dtype=np.float32)
            top = dict(id="top", point=[x, 4], normal=[direction, 0], half_width=0.25)
            finish = dict(point=[0, 0], normal=[0, 1], half_width=1)
            for width in (1, 1 - 2**-25):
                with self.subTest(error=error, width=width), self.assertRaisesRegex(ValueError, error):
                    edition.check_planes([path], dict(finish=dict(finish, half_width=width), checkpoints=[top]))
            finish["half_width"] = 1 - 2**-24
            edition.check_planes([path], dict(finish=finish, checkpoints=[top]))

    def test_diagonal_width_includes_exact_endpoint(self):
        # One third along this edge is exactly (3, 4). Even interpolation
        # in double precision can place it just beyond the radius of five.
        path = np.array([(1.2, 0, -2.5), (6.6, 0, 17), (8, 0, 15), (15, 0, 0)], dtype=np.float32)
        finish = dict(point=[0, 0], normal=[-4, 3], half_width=5)
        other = dict(id="top", point=[7.3, 16], normal=[1, 0], half_width=0.5)
        edition.check_planes([path, np.roll(path, -1, axis=0)], dict(finish=finish, checkpoints=[other]))

    def test_gate_side_uses_original_vertex_near_plane(self):
        # At (1, -1) the small shift of the centre disappears in a double
        # subtraction. Only a positive shift takes the vertex behind the gate.
        path = np.array([(0, 0, -1), (0, 0, 1), (3, 0, 1), (1, 0, -1),
                         (4, 0, 1), (5, 0, -1), (5, 0, -6), (0, 0, -6)], dtype=np.float32)
        finish = dict(point=[2**-54, 0], normal=[1, 1], half_width=1.5)
        top = dict(id="top", point=[2, 1], normal=[1, 0], half_width=0.25)
        with self.assertRaisesRegex(ValueError, "reversed"):
            edition.check_planes([path], dict(finish=finish, checkpoints=[top]))
        for x in (0, -2**-54):
            edition.check_planes([path], dict(finish=dict(finish, point=[x, 0]), checkpoints=[top]))

    def test_exact_endpoint_followed_by_the_outside_extension(self):
        path = np.array([(1, 0, -1), (1, 0, 0), (2, 0, 0), (2, 0, 1),
                         (-2, 0, 1), (-2, 0, -1)], dtype=np.float32)
        finish = dict(point=[0, 0], normal=[0, 1], half_width=1)
        other = dict(id="top", point=[0, 1], normal=[-1, 0], half_width=0.5)
        edition.check_planes([path, np.roll(path, -1, axis=0)], dict(finish=finish, checkpoints=[other]))
        # The sample is just outside the gate even if rounding hides the offset.
        with self.assertRaisesRegex(ValueError, "half-width"):
            edition.check_planes([path], dict(finish=dict(finish, point=[-2**-54, 0]), checkpoints=[other]))

    def packs(self, folder):
        for name in ("S2MAP8D", "S2MAP8D_CARS2"):
            write_synthetic_hd(folder, name)
            path = folder / (name + "_hd_materials.json")
            info = json.loads(path.read_bytes())
            info["pane_mask"] = name + "_hd_panes.png"
            path.write_text(json.dumps(info), encoding="utf-8")
            mask = folder / info["pane_mask"]
            Image.new("L", info["atlas_size"]).save(mask)
        return path, info, mask

    def hd_folder(self):
        folder = self.root / "hd"
        folder.mkdir()
        for path in (self.day, self.other):
            (folder / path.name).write_bytes(path.read_bytes())
        self.packs(folder)
        return folder

    def test_hd_needs_the_matching_mask_and_unambiguous_metadata(self):
        cpu = self.check_run()["entries"]
        self.check_run(hd=True, error="missing S2MAP8D_hd.bin")
        path, info, mask = self.packs(self.root)
        hd = self.check_run(hd=True)["entries"]
        self.assertEqual([r["hd"] for r in hd], ["PASS", "PASS"])
        for key in ("export_sha256", "layout_sha256"):
            self.assertEqual([r[key] for r in cpu], [r[key] for r in hd])
        for export in (self.day, self.other):
            scene = scrm_io.load_scrm(export)
            scene.paths[1][8, 0] += 0.1
            scrm_io.save_scrm(scene, export)
        changed = self.check_run(hd=True)["entries"]
        for before, after in zip(cpu, changed):
            self.assertNotEqual(before["layout_sha256"], after["layout_sha256"])
        Image.new("L", (1, 1)).save(mask)
        self.check_run(hd=True, error="invalid HD pane mask")
        mask.unlink()
        self.check_run(error="S2MAP8D_CARS2_hd_panes.png")
        path.write_text('{"track": "wrong", ' + json.dumps(info)[1:], encoding="utf-8")
        self.check_run(error="duplicate JSON key")

    def test_hd_rejects_bad_pixel_streams_and_bad_checksums_independently(self):
        _, info, mask = self.packs(self.root)
        for path in (self.root / info["atlas"], mask):
            valid = path.read_bytes()
            chunk = valid.index(b"IDAT")
            end = chunk + 4 + struct.unpack_from(">I", valid, chunk - 4)[0]
            with self.subTest(png=path.name, damage="checksum"):
                damaged = bytearray(valid)
                damaged[end] ^= 1
                path.write_bytes(damaged)
                self.check_run(hd=True, error="HD:")
            with self.subTest(png=path.name, damage="pixels"):
                # Break the zlib header, then repair the PNG chunk checksum.
                damaged = bytearray(valid)
                damaged[chunk + 4] = 0
                struct.pack_into(">I", damaged, end, zlib.crc32(damaged[chunk:end]))
                path.write_bytes(damaged)
                with Image.open(path) as image:
                    image.verify()
                rows = self.check_run(hd=True, error=f"cannot decode {path.name}")["entries"]
                self.assertEqual([(r["cpu"], r["hd"]) for r in rows], [("PASS", "PASS"), ("PASS", "FAIL")])
            path.write_bytes(valid)
        self.check_run(hd=True)

    def test_pane_mask_cannot_replace_the_hd_atlas(self):
        folder = self.hd_folder()
        atlas = folder / "S2MAP8D_CARS2_hd.png"
        atlas.write_bytes((folder / "S2MAP8D_CARS2_hd_panes.png").read_bytes())
        report = self.check_run(compare_hd=folder, error="invalid HD atlas")
        self.assertFalse(report["cpu"]["failed"])
        self.assertEqual([r["hd"] for r in report["hd"]["entries"]], ["PASS", "FAIL"])

    def test_hd_needs_all_scanlines_with_or_without_interlacing(self):
        _, info, mask = self.packs(self.root)
        size = width, height = info["atlas_size"]
        for path, channels in ((self.root / info["atlas"], 4), (mask, 1)):
            row = width * channels + 1
            for label, payload in (("one row", synthetic_png(size, channels, bytes(row))),
                                   ("extra row", synthetic_png(size, channels, bytes(row * (height + 1)))),
                                   ("truncated", synthetic_png(size, channels, bytes(row * height), truncate=True))):
                with self.subTest(png=path.name, payload=label):
                    path.write_bytes(payload)
                    rows = self.check_run(hd=True, error=path.name)["entries"]
                    self.assertEqual([(r["cpu"], r["hd"]) for r in rows], [("PASS", "PASS"), ("PASS", "FAIL")])
            # An 8x8 block uses 15 scanlines across the seven Adam7 passes.
            raw = bytes(width * height * channels + 15 * height // 8)
            path.write_bytes(synthetic_png(size, channels, raw, interlace=1))
            self.check_run(hd=True)

    def test_hd_needs_a_complete_terminal_chunk(self):
        _, info, mask = self.packs(self.root)
        for path in (self.root / info["atlas"], mask):
            valid = path.read_bytes()
            for label, payload in (("missing CRC", valid[:-4]),
                                   ("wrong CRC", valid[:-1] + bytes([valid[-1] ^ 1])),
                                   ("nonempty end", valid[:-12] + chunk(b"IEND", b"x")),
                                   ("after end", valid + chunk(b"IDAT", b"x"))):
                with self.subTest(png=path.name, damage=label):
                    path.write_bytes(payload)
                    self.check_run(hd=True, error="HD:")
            path.write_bytes(valid[:-12] + chunk(b"tEXt", b"key\0value") + valid[-12:])
            self.check_run(hd=True)

    def test_only_the_grayscale_mask_can_have_a_transparency_key(self):
        _, info, mask = self.packs(self.root)
        data = mask.read_bytes()
        gray = chunk(b"tRNS", struct.pack(">H", 255))
        rgb = chunk(b"tRNS", struct.pack(">3H", 1, 2, 3))
        for label, payload in (("RGB", data[:33] + rgb + data[33:]),
                               ("range", data[:33] + chunk(b"tRNS", struct.pack(">H", 256)) + data[33:]),
                               ("repeated", data[:33] + gray * 2 + data[33:]),
                               ("late", data[:-12] + gray + data[-12:])):
            with self.subTest(damage=label):
                mask.write_bytes(payload)
                self.check_run(hd=True, error="HD:")
        mask.write_bytes(data[:33] + gray + data[33:])
        self.check_run(hd=True)
        atlas = self.root / info["atlas"]
        data = atlas.read_bytes()
        atlas.write_bytes(data[:33] + rgb + data[33:])
        self.check_run(hd=True, error="HD:")

    def test_paired_reports_keep_structural_checks_separate_from_timing(self):
        folder = self.hd_folder()
        report = self.check_run(compare_hd=folder, measured={"S2MAP8D": gates()})
        self.assertEqual(report["gate_checks"], dict(passed=4, failed=0, skipped=0))
        self.assertEqual(report["cpu"]["gate_reference_sha256"], report["hd"]["gate_reference_sha256"])
        report = self.check_run(compare_hd=folder)
        self.assertEqual(report["scope"], "structure only")
        self.assertEqual(report["gate_checks"], dict(passed=0, failed=0, skipped=4))
        for tier in ("cpu", "hd"):
            self.assertNotIn("gate_reference_sha256", report[tier])
            self.assertEqual(report[tier]["optional_absent"], ["S2MAP8N"])
            self.assertEqual(report[tier]["require_hd"], tier == "hd")
        (folder / "S2MAP8D_hd.bin").unlink()
        self.check_run(compare_hd=folder, error="missing S2MAP8D_hd.bin")
        with self.assertRaises(SystemExit) as exc:
            self.check_run(compare_hd=self.root)
        self.assertEqual(exc.exception.code, 2)

    def test_paired_review_refuses_different_individually_valid_exports(self):
        folder = self.hd_folder()
        path = folder / self.day.name
        scene = scrm_io.load_scrm(path)
        scene.vertices["pos"][-1, 0] += 1
        scrm_io.save_scrm(scene, path)
        report = self.check_run(compare_hd=folder, error="differ in export_sha256")
        self.assertFalse(report["cpu"]["failed"] or report["hd"]["failed"])
        self.assertEqual(len(report["errors"]), 1)
        for name in (self.day.name, self.other.name):
            scene = scrm_io.load_scrm(folder / name)
            scene.paths[1][8, 0] += 0.1
            scrm_io.save_scrm(scene, folder / name)
        report = self.check_run(compare_hd=folder, error="differ in layout_sha256")
        self.assertFalse(report["cpu"]["failed"] or report["hd"]["failed"])

    def test_paired_review_checks_expected_sets_and_gate_coverage(self):
        report = self.check_run(compare_hd=self.hd_folder(), measured={"S2MAP8D": gates()})
        for change in ("missing", "duplicate", "foreign", "omission", "repeated omission"):
            with self.subTest(change=change):
                cpu, hd = deepcopy(report["cpu"]), deepcopy(report["hd"])
                for tier in (cpu, hd):
                    rows = tier["entries"]
                    if change == "missing":
                        rows.pop()
                    elif change == "duplicate":
                        rows.append(rows[0])
                    elif change == "foreign":
                        rows[0]["layout"] = "S2MAP9D"
                    elif change == "omission":
                        tier["optional_absent"].clear()
                    else:
                        tier["optional_absent"] *= 2
                self.assertTrue(edition.compare(cpu, hd, True))
        for key, value in (("gates", "SKIP"), ("checked_lines", 9), ("checked_checkpoints_per_line", 1)):
            with self.subTest(key=key):
                hd = deepcopy(report["hd"])
                hd["entries"][1][key] = value
                self.assertTrue(edition.compare(report["cpu"], hd, True))

    def test_paired_review_rejects_duplicate_gate_keys_in_both_tiers(self):
        data = json.dumps({"S2MAP8D": gates()})
        report = self.check_run(compare_hd=self.hd_folder(), measured=data[:-1] + "," + data[1:],
                                error="duplicate JSON key")
        self.assertTrue(report["cpu"]["failed"] and report["hd"]["failed"])

    def test_paired_review_rejects_an_edited_reference_between_checks(self):
        folder = self.hd_folder()
        review = edition.review

        def between(args, prefix):
            report = review(args, prefix)
            if not args.require_hd:
                self.gates.write_bytes(self.gates.read_bytes() + b"\n")
            return report

        with mock.patch.object(edition, "review", between):
            report = self.check_run(compare_hd=folder, measured={"S2MAP8D": gates()}, error="same gate reference")
        self.assertFalse(report["cpu"]["failed"] or report["hd"]["failed"])

    def test_nonzero_process_result_and_separate_timing_input(self):
        command = [sys.executable, "-B", "-I", edition.__file__, str(self.root), str(self.root), str(self.out)]
        result = subprocess.run(command, capture_output=True)
        self.assertEqual(result.returncode, 2)
        result = subprocess.run(command + ["--structure-only"], capture_output=True)
        self.assertEqual(result.returncode, 1)
        report = self.out / "edition.json"
        before = report.read_bytes()
        self.assertTrue(json.loads(before)["failed"])
        result = subprocess.run(command + ["--gates", str(report)], capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(report.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
