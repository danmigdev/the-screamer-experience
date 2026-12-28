"""Independent fleet checks on invented records and meshes, without any game input."""

import contextlib
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent / "s2"))
import s2_fleet as fleet
import scrm_io


BRAKE, FRONT_BLUR, REAR_BLUR = 1, 2, 64


def table(high=False, *, controls=BRAKE | FRONT_BLUR, damaged=True):
    """Invented intact on/off frames and an optional final damaged frame."""
    width = 32 if high else 16
    record = 2 * width
    tile = record + 8 + 4 * fleet.STATES
    frames = [tile + bool(state & controls) for state in range(fleet.STATES)]
    if damaged:
        frames[-1] = tile + 2
    data = bytearray(tile + 3)
    struct.pack_into("<4i", data, width, fleet.export_track.MAT_REFLECTION, record, 0, 0)
    struct.pack_into("<2i", data, record, len(frames), 0)
    struct.pack_into(f"<{len(frames)}i", data, record + 8, *frames)
    palette = struct.pack("<2I", 512, 1) + bytes(512) if high else bytes(768)
    return data, palette


def mesh(position, disc=False):
    vertices = [(1, -3, -3), (1, -3, 3), (1, 3, 3), (1, 3, -3)]
    if disc:
        vertices = [(x if position[0] > 0 else -x, y, z) for x, y, z in vertices]
    else:
        vertices[0] = (-2, -3, -3)
    face = fleet.s2_3d.Face(16, 0, 0, [0, 1, 2, 3], (1, 0, 0), 0)
    return fleet.s2_3d.Mesh("same", 1, 0, vertices, [(0, 0, 0)] * 4, [face], position)


def blocks():
    parts = [mesh((0, 0, 0))]
    for x, z in ((12, -30), (-12, -30), (12, 30), (-12, 30)):
        parts += [mesh((x, 5, z)), mesh((x, 5, z), True)]
    return parts


def generated(path, entries):
    """A synthetic SCRM with explicit model owners, in the exporter's role order."""
    s = scrm_io.Scrm()
    s.atlas_w, s.atlas_h = 256, 1
    s.atlas = bytes(1024)
    s.paths = [np.zeros((4, 4), dtype=np.float32)]
    s.vertices = np.zeros(3, scrm_io.VERTEX_DTYPE)
    s.parts = [["road", 0, 3, 0, 0, (0, 0, 0), 0]]
    for i, car in enumerate(entries):
        roles = [("body", 1), ("lamps", 4)]
        for corner in ("bl", "br", "fl", "fr"):
            roles.extend([(corner, 2), (corner + "_hub", 3)])
        for suffix, kind in roles:
            s.parts.append([car["part"] + "_" + suffix, len(s.parts) * 3, 3, kind, i, (0, 0, 0), 0])
    s.indices = np.tile([0, 1, 2], len(s.parts))
    scrm_io.save_scrm(s, path)
    return s


class FleetTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_all_state_combinations_and_last_damaged_frame(self):
        for high, step in ((False, 16), (True, 32)):
            data, palette = table(high, controls=0)
            material = fleet.materials(data, palette, high)[step]
            self.assertEqual(material.changes, fleet.STATE_BITS)
            self.assertEqual(material.intact_controls, ())
            data.pop()
            with self.assertRaisesRegex(ValueError, "frame 127"):
                fleet.materials(data, palette, high)
            struct.pack_into("<i", data, step * 2, 3)
            with self.assertRaisesRegex(ValueError, "frame count"):
                fleet.materials(data, palette, high)

    def test_damage_only_changes_cannot_satisfy_intact_roles(self):
        for controls, missing in ((FRONT_BLUR, "brake lamp"), (BRAKE, "hub without blur")):
            data, palette = table(controls=controls)
            materials = fleet.materials(data, palette, False)
            # The last frame changes with every bit, even when the intact pair is identical.
            self.assertEqual(materials[16].changes, fleet.STATE_BITS)
            lamp = fleet.s2_cars.CarMaterials(data, palette, 0).lamp(16)
            self.assertEqual(lamp is not None, controls == BRAKE)
            for level in (0, 1):
                with self.subTest(missing=missing, level=level), self.assertRaisesRegex(ValueError, missing):
                    fleet.lod_roles(blocks(), materials, level)
        # A vehicle can use one blur flag for all four wheels.
        materials = fleet.materials(*table(controls=BRAKE | REAR_BLUR), False)
        self.assertEqual(len(fleet.lod_roles(blocks(), materials, 0)["hubs"]), 4)

    def test_reduced_table_may_simplify_damage_but_must_preserve_controls(self):
        folder = Path(fleet.s2_cars.car_dir(self.root, 1))
        folder.mkdir(parents=True)
        data, palette = table()
        (folder / "AUTO1.MLB").write_bytes(data)
        (folder / "AUTO1.COL").write_bytes(palette)
        (folder / "AUTO1.3DX").write_bytes(b"synthetic object")
        obj = fleet.s2_3d.Object3D(1, len(blocks()))
        obj.lods = [blocks(), blocks(), blocks()[:1]]
        reduced = folder / "AUTO1.WLB"
        with mock.patch.object(fleet.s2_3d, "parse_object", return_value=obj):
            reduced.write_bytes(table(damaged=False)[0])
            variant, _, _ = fleet.inspect_variant(self.root, 1, 1, False, False)
            self.assertEqual(len(variant["lods"]), 3)
            for controls in (BRAKE, FRONT_BLUR, BRAKE | REAR_BLUR):
                with self.subTest(controls=controls):
                    reduced.write_bytes(table(controls=controls)[0])
                    with self.assertRaisesRegex(ValueError, "WLB.*controls"):
                        fleet.inspect_variant(self.root, 1, 1, False, False)

    def test_palette_ownership_and_bounds(self):
        data, palette = table(True)
        with self.assertRaisesRegex(ValueError, "palette size"):
            fleet.materials(data, palette[:-1], True)
        struct.pack_into("<i", data, 32 + 16, 512)
        with self.assertRaisesRegex(ValueError, "palette reference"):
            fleet.materials(data, palette, True)
        with self.assertRaisesRegex(ValueError, "COL"):
            fleet.materials(data, palette, False)

    def test_roles_ignore_duplicate_names_and_block_order(self):
        parts = blocks()[::-1]
        roles = fleet.lod_roles(parts, fleet.materials(*table(), False), 0)
        self.assertEqual(roles["body"], [8])
        self.assertEqual(set(roles["tyres"]), fleet.CORNERS)
        self.assertEqual(set(roles["hubs"]), fleet.CORNERS)
        self.assertEqual(roles["brake"], [16])
        self.assertEqual(roles["glazing"], [16])

    def test_offset_pivot_and_unique_missing_middle_pivot(self):
        parts = blocks()
        materials = fleet.materials(*table(), False)
        parts[-1].position = (-12, 15, 30)
        with self.assertRaisesRegex(ValueError, "hub pivot"):
            fleet.lod_roles(parts, materials, 0)
        parts[-1].position = (0, 0, 0)
        self.assertEqual(fleet.lod_roles(parts, materials, 1)["inferred_hubs"], [8])
        with self.assertRaisesRegex(ValueError, "pivot"):
            fleet.lod_roles(parts, materials, 0)
        parts[-3].position = (0, 0, 0)
        with self.assertRaisesRegex(ValueError, "pivot"):
            fleet.lod_roles(parts, materials, 1)

    def test_missing_and_broken_roles(self):
        parts = blocks()
        materials = fleet.materials(*table(), False)
        with self.assertRaisesRegex(ValueError, "missing"):
            fleet.lod_roles(parts[:-1], materials, 0)
        parts[0].faces[0].material = 17
        with self.assertRaisesRegex(ValueError, "unknown material"):
            fleet.lod_roles(parts, materials, 0)
        parts[0].faces[0].material = 16
        parts[0].faces[0].indices[2] = 45
        with self.assertRaisesRegex(ValueError, "vertex reference"):
            fleet.lod_roles(parts, materials, 2)

    def test_fleet_includes_distinct_locked_bonus_models(self):
        def variant(root, team, model, night, high):
            return dict(archive="synthetic", night=night, high=high), (team, model), {}

        with mock.patch.object(fleet, "inspect_variant", side_effect=variant):
            entries, _ = fleet.inventory(self.root)
        self.assertEqual(len({entry["id"] for entry in entries}), 20)
        self.assertEqual(sum(e["bonus"] for e in entries), 4)
        self.assertTrue(all(len(e["variants"]) == 4 for e in entries))
        with mock.patch.object(fleet, "inspect_variant", return_value=(dict(archive="test"), 0, {})):
            with self.assertRaisesRegex(ValueError, "duplicate bonus geometry"):
                fleet.inventory(self.root)

    def test_generated_pivots_use_daytime_indexed_geometry_for_every_owner(self):
        def centres(team, model, night, high):
            height = (model + 2 * night + high) / 8
            return {key: (team if key[1] == "l" else -team, height, -2 if key[0] == "f" else 2)
                    for key in fleet.CORNERS}

        def variant(root, team, model, night, high):
            return dict(night=night, high=high), (team, model), centres(team, model, night, high)

        with mock.patch.object(fleet, "inspect_variant", side_effect=variant) as inspect:
            inventory, pivots = fleet.inventory(self.root)
        self.assertEqual(inspect.call_count, 4 * len(inventory))
        cars = [inventory[0], inventory[-1]]
        self.assertTrue(cars[1]["bonus"])
        parts = {car["id"]: car["part"] for car in cars}
        path = self.root / "example.scrm"
        scene = generated(path, cars)

        def check(changed=None, night=False, high=False):
            positions = [centres(car["team"], car["model"], False, False) for car in cars]
            if changed is not None:
                car = cars[changed]
                positions[changed] = centres(car["team"], car["model"], night, high)
            for record in scene.parts:
                if record[3] in (2, 3):
                    corner = record[0].removesuffix("_hub").split("_")[-1]
                    record[5] = positions[record[4]][corner]
                    record[6] = record[5][1]
            scrm_io.save_scrm(scene, path)
            fleet.check_set(path, list(parts), parts, pivots)

        check()
        for owner in (0, 1):
            for night, high in ((False, True), (True, False), (True, True)):
                with self.subTest(owner=owner, night=night, high=high), \
                        self.assertRaisesRegex(ValueError, "wheel pivots differ from source"):
                    check(owner, night, high)

    def test_generated_radii_belong_to_each_wheel_and_hub(self):
        cars = [fleet.identity(2, 3), fleet.identity(4, fleet.BONUS)]
        parts = {car["id"]: car["part"] for car in cars}
        pivots = {cid: {key: (1 if key[1] == "l" else -1, (i + 1) / 4, -2 if key[0] == "f" else 2)
                        for key in fleet.CORNERS}
                  for i, cid in enumerate(parts)}
        path = self.root / "example.scrm"
        scene = generated(path, cars)
        wheels = [p for p in scene.parts if p[3] in (2, 3)]
        for p in wheels:
            corner = p[0].removesuffix("_hub").split("_")[-1]
            p[5] = pivots[cars[p[4]]["id"]][corner]
            p[6] = p[5][1]

        def check():
            scrm_io.save_scrm(scene, path)
            fleet.check_set(path, list(parts), parts, pivots)

        check()
        for p in (wheels[0], wheels[-1]):
            for value in (0, 0.75, float("nan"), float("inf")):
                p[6] = value
                with self.subTest(role=p[0], radius=value), self.assertRaisesRegex(ValueError, "radius"):
                    check()
            p[6] = p[5][1]
        # A tyre and hub can agree with each other while using a different owner's radius.
        wheels[-2][6] = wheels[-1][6] = wheels[0][6]
        with self.assertRaisesRegex(ValueError, "radius"):
            check()

    def test_car_draws_reference_existing_vertices(self):
        cars = [fleet.identity(2, 3), fleet.identity(4, fleet.BONUS)]
        parts = {car["id"]: car["part"] for car in cars}
        pivots = {cid: dict.fromkeys(fleet.CORNERS, (0, 0, 0)) for cid in parts}
        path = self.root / "example.scrm"
        scene = generated(path, cars)
        # Legal repeated references take the last hub past the first read.
        extra = np.tile([0, 1, 2], 22000)
        scene.indices = np.concatenate((scene.indices, extra))
        scene.parts[-1][2] += len(extra)

        def check():
            scrm_io.save_scrm(scene, path)
            fleet.check_set(path, list(parts), parts, pivots)

        check()
        for index in (scene.parts[1][1], len(scene.indices) - 1):
            old = scene.indices[index]
            scene.indices[index] = len(scene.vertices)
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, "vertex reference"):
                check()
            scene.indices[index] = old

    def test_cli_fails_missing_inputs(self):
        output = io.StringIO()
        with contextlib.redirect_stderr(output):
            self.assertEqual(fleet.main([str(self.root)]), 1)
        self.assertIn("missing", output.getvalue())

    def test_generated_owners_preview_order_and_duplicate_labels(self):
        entries = [fleet.identity(2, 3), fleet.identity(4, fleet.BONUS)]
        ids = [e["id"] for e in entries]
        path = self.root / "sample.scrm"
        scene = generated(path, entries)
        pivots = {cid: dict.fromkeys(fleet.CORNERS, (0, 0, 0)) for cid in ids}
        group = dict(file=path.name, cars=ids)
        index = dict(format="openscreamer-content-index", version=1,
                     games=[dict(id="s2", cars=ids, tracks=["loop"])],
                     cars=[dict(game="s2", title="same", **e) for e in entries],
                     tracks=[dict(game="s2", id="loop", sets=[group])])
        manifest = self.root / "catalogue.json"

        def check():
            manifest.write_text(json.dumps(index), encoding="utf-8")
            return fleet.check_index(manifest, entries, pivots)

        self.assertEqual(check(), 1)
        group["cars"] = ids[::-1]
        with self.assertRaisesRegex(ValueError, "preview order"):
            check()
        group["cars"] = ids
        scene.parts[-1][5] = (1, 0, 0)
        scrm_io.save_scrm(scene, path)
        with self.assertRaisesRegex(ValueError, "tyre and hub pivots"):
            check()
        scene.parts[-2][5] = (1, 0, 0)
        scrm_io.save_scrm(scene, path)
        with self.assertRaisesRegex(ValueError, "wheel pivots differ from source"):
            check()
        scene.parts[-1][4] = 0
        scrm_io.save_scrm(scene, path)
        with self.assertRaisesRegex(ValueError, "wrong owner"):
            check()
        group["cars"] = ids[:1]
        generated(path, entries[:1])
        with self.assertRaisesRegex(ValueError, "missing generated cars"):
            check()
        index["cars"][1]["id"] = ids[0]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            check()

    def test_each_layout_has_one_selection_per_car_including_bonus(self):
        entries = [fleet.identity(2, 3), fleet.identity(4, fleet.BONUS)]
        ids = [e["id"] for e in entries]
        pivots = {cid: dict.fromkeys(fleet.CORNERS, (0, 0, 0)) for cid in ids}
        tracks = []
        for layout in ("east", "west"):
            groups = []
            for i, car in enumerate(entries):
                path = self.root / f"{layout}{i}.scrm"
                generated(path, [car])
                groups.append(dict(file=path.name, cars=[car["id"]]))
            tracks.append(dict(game="s2", id=layout, sets=groups))
        game = dict(id="s2", cars=ids, tracks=["west", "east"])
        index = dict(format="openscreamer-content-index", version=1, games=[game],
                     cars=[dict(game="s2", **e) for e in entries], tracks=tracks)
        manifest = self.root / "catalogue.json"

        def check():
            manifest.write_text(json.dumps(index), encoding="utf-8")
            return fleet.check_index(manifest, entries, pivots)

        self.assertEqual(check(), 4)
        west = tracks[1]["sets"]
        bonus = west.pop()
        with self.assertRaisesRegex(ValueError, "west: missing generated cars"):
            check()
        west.append(bonus)
        west.append(tracks[0]["sets"][1])
        with self.assertRaisesRegex(ValueError, "west: duplicate generated cars"):
            check()
        west.pop()
        for listed in (["east"], ["east", "east"], ["east", "other"]):
            game["tracks"] = listed
            with self.subTest(listed=listed), self.assertRaisesRegex(ValueError, "track catalogue"):
                check()
        game["tracks"] = ["east", "west"]
        for key, cid in (("cars", ids[0]), ("tracks", "east")):
            index[key].append(dict(game="other", id=cid))
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "another game"):
                check()
            index[key].pop()

    def test_extra_lamp_draw_cannot_replace_the_validated_part(self):
        car = fleet.identity(2, 3)
        path = self.root / "sample.scrm"
        scene = generated(path, [car])
        scene.parts.append(["extra", len(scene.indices), 3, 5, 0, (0, 0, 0), 0])
        scene.indices = np.concatenate((scene.indices, scene.indices[:3]))
        scrm_io.save_scrm(scene, path)
        cid = car["id"]
        with self.assertRaisesRegex(ValueError, "wrong owner for part extra"):
            fleet.check_set(path, [cid], {cid: car["part"]}, {cid: dict.fromkeys(fleet.CORNERS, (0, 0, 0))})

    def test_draw_ranges_belong_to_the_expected_model_and_role(self):
        entries = [fleet.identity(2, 3), fleet.identity(4, fleet.BONUS)]
        parts = {entry["id"]: entry["part"] for entry in entries}
        pivots = {cid: dict.fromkeys(fleet.CORNERS, (0, 0, 0)) for cid in parts}
        path = self.root / "sample.scrm"
        scene = generated(path, entries)

        def check():
            scrm_io.save_scrm(scene, path)
            fleet.check_set(path, list(parts), parts, pivots)

        body, lamp, bonus_body, bonus_hub = scene.parts[1], scene.parts[2], scene.parts[11], scene.parts[-1]
        for role, target in ((body, bonus_hub), (lamp, body), (lamp, scene.parts[0])):
            previous = role[1]
            role[1] = target[1]
            with self.subTest(role=role[0], target=target[0]), self.assertRaisesRegex(ValueError, "index range"):
                check()
            role[1] = previous
        # A swap remains disjoint and covers every index but changes the model.
        body[1], bonus_body[1] = bonus_body[1], body[1]
        with self.assertRaisesRegex(ValueError, "index range"):
            check()
        body[1], bonus_body[1] = bonus_body[1], body[1]
        body[2] += 3
        body[1] -= 3
        with self.assertRaisesRegex(ValueError, "index range"):
            check()

    def test_scenery_before_the_cars_and_reordered_part_records(self):
        car = fleet.identity(2, 3)
        path = self.root / "sample.scrm"
        cid = car["id"]

        def check(extra):
            scene = generated(path, [car])
            scene.indices = np.concatenate((scene.indices, scene.indices[:extra]))
            for record in scene.parts:
                if record[3]:
                    record[1] += extra
            scene.parts.reverse()
            scrm_io.save_scrm(scene, path)
            fleet.check_set(path, [cid], {cid: car["part"]}, {cid: dict.fromkeys(fleet.CORNERS, (0, 0, 0))})

        check(3)
        with self.assertRaisesRegex(ValueError, "index range"):
            check(1)


if __name__ == "__main__":
    unittest.main()
