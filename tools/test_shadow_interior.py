"""Asset-free regressions for the Shadow-only physical cockpit."""
import math
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0,str(Path(__file__).resolve().parent))
import numpy as np
import cockpit3d as c3
from shadow_interior import (ShadowInterior, instrument_layout, is_shadow_car,
                             matched_fasteners, outlet_opening, warning_strip)
from test_cockpit_hood import picture, square
from test_repair_shadow import PIVOTS, RALLY_PIVOTS, extraction


# Invented gauges, as tools/dash3d.py measures them on a cockpit picture (name, X, Y, face radius, zero and full-scale
# angles, full scale).
GAUGES = [('speed', 224., 301., 44., -120., 120., 300.), ('rpm', 416., 301., 44., -115., 115., 9000.)]


def instruments():
    def extras(draw):
        draw.ellipse([531,343,619,377],fill=(25,28,30),outline=(190,190,185),width=3)
        draw.ellipse([555,352,595,368],fill=(140,145,143))
        y = square(275)
        draw.ellipse([303,y-17,337,y+17],fill=(37,31,28))
        draw.rounded_rectangle((282,square(337),358,square(353)),radius=5,fill=(0,0,0))
        for x in (296,318,340):
            draw.rectangle((x,square(343),x+6,square(347)),fill=(42,29,25))
        for x in range(215,426,42):
            y = square(375)
            draw.ellipse([x-12,y-12,x+12,y+12],fill=(130,32,14))
            draw.rectangle((x-2,y-5,x+2,y+5),fill=(49,8,7))
        for x in (190,450):
            y = square(262)
            draw.ellipse([x-3,y-3,x+3,y+3],fill=(167,167,168))
            draw.line((x-2,y+2,x+2,y-2),fill=(38,38,43))
    gauges = [dict(name=name,centre=(x,y),radius=r) for name,x,y,r,*_ in GAUGES]
    rgb,mask = picture((143,226,497,49),gauges=gauges,extras=[extras])
    return SimpleNamespace(rgb=rgb,mask=mask,opaque=mask,measured_gauges=gauges)


def wheels_at(pivots, x=1.1):
    """Exported wheels (metres) at the pivots' heights and axle positions, X metres from the centre line."""
    return [{'offset':(x if px>0 else -x,py/256,pz/256)} for px,py,pz in pivots.values()]


def cockpit():
    ck=object.__new__(c3.Cockpit)
    # The reconstructed wheels steer about their tread centres, outboard of the invented model's pivots.
    wheels=wheels_at(PIVOTS)
    rear=np.array([[[-.7,.95,1.], [.7,.95,1.], [.7,1.30,1.]],
                   [[-.7,.95,1.], [.7,1.30,1.], [-.7,1.30,1.]]])
    front=np.array([[[-.8,.93,-1.7],[.7,1.29,-.42],[.8,.93,-1.7]],
                    [[-.8,.93,-1.7],[-.7,1.29,-.42],[.7,1.29,-.42]]])
    panes=np.concatenate((rear,front))
    normals=np.cross(panes[:,1]-panes[:,0],panes[:,2]-panes[:,0])
    ck.car=SimpleNamespace(model=0,name='auto00',wheels=wheels,T=panes,source_pivots=dict(PIVOTS),
                           glass=np.ones(4,bool),Nf=c3.nrm(normals),area=np.linalg.norm(normals,axis=1)*.5)
    ck.spec=dict(c3.CARS[0],gauges=GAUGES)
    ck.art=instruments()
    ck.E=np.array((.55,1.17,.15));ck.atlas=c3.Atlas();ck.floor_y=.24;ck.roof_y=1.33
    ck.trim=np.array((38.,39.,41.));ck.wall=np.array((130.,101.,73.));ck.head=np.array((105.,101.,95.))
    ck.info={};ck.pitch=math.radians(8)
    return ck


class OutletTests(unittest.TestCase):
    gauges = [dict(centre=(70.,85.), radius=42.)]

    def opening(self, *centres, shape='oval', slope=0.):
        y,x = np.indices((170,380))
        rgb = np.full((*x.shape,3),65,np.uint8)
        mask = np.ones_like(x,bool)
        for cx,cy in centres:
            dx,dy = (x-cx)/43., (y-cy-(x-cx)*slope)/13.
            dist = np.maximum(dx*dx,dy*dy) if shape=='box' else dx*dx+dy*dy
            rgb[dist<1.2] = 170
            rgb[dist<=1.] = 11
            if shape!='plain':
                rgb[dist<.17] = 120
        return rgb,mask

    def test_outlet_follows_the_sheet_and_compensates_for_pixel_aspect(self):
        from dash3d import ASPECT_Y
        for x,y,slope in [(220,87,0.),(316,76,.09)]:
            pic = self.opening((x,y),slope=slope)
            centre,w,h,tilt = outlet_opening(*pic,self.gauges)
            np.testing.assert_allclose(centre,(x,y),atol=.51)
            yy,xx = np.where(pic[0][:,:,0]==11)
            self.assertEqual(w,np.ptp(xx)+1)
            self.assertAlmostEqual(h,(np.ptp(yy)+1)*ASPECT_Y)
            self.assertAlmostEqual(tilt,slope*ASPECT_Y,delta=.01)

    def test_rejects_missing_ambiguous_clipped_and_unrelated_controls(self):
        masked = self.opening((220,87))
        masked[1][87,220] = False
        cases = [self.opening(), self.opening((200,87),(320,87)),
                 self.opening((357,87)), masked, self.opening((220,87),shape='box'),
                 self.opening((220,87),shape='plain')]
        for i,pic in enumerate(cases):
            with self.subTest(case=i), self.assertRaisesRegex(ValueError,'outlet'):
                outlet_opening(*pic,self.gauges)


class InteriorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ck=cockpit()
        cls.layout=instrument_layout(cls.ck.art)
        # Reuse the measurements of this identical invented sheet across the geometry tests.
        original=mock.patch('shadow_interior.instrument_layout',return_value=cls.layout)
        original.start()
        cls.addClassCleanup(original.stop)
        cls.kit=ShadowInterior(cls.ck).build()

    def test_generator_rejects_an_empty_cockpit_instead_of_writing_it(self):
        car=SimpleNamespace(name='auto00',glass_info=lambda:(None,None,np.zeros(0,bool)))
        with mock.patch.object(sys,'argv',['cockpit3d.py','extract','MAP1','track.scrm','cockpit.bin','--cars','0']), \
             mock.patch.object(c3,'load_palette',return_value=np.zeros((256,3),np.uint8)), \
             mock.patch.object(c3,'read_scrm',return_value={'parts':[{'name':'auto00','owner':0,'kind':1}]}), \
             mock.patch.object(c3,'Car',return_value=car), mock.patch.object(c3,'write_bin') as write:
            self.assertEqual(c3.main(),1)
            write.assert_not_called()

    def test_identity_does_not_match_other_models_or_reused_names(self):
        self.assertTrue(is_shadow_car(self.ck.car))
        # Before the reconstruction the wheels sit exactly at the model's pivots.
        car=cockpit().car;car.wheels=[{'offset':tuple(v/256 for v in p)} for p in PIVOTS.values()]
        self.assertTrue(is_shadow_car(car))
        other=cockpit().car;other.model=1
        self.assertFalse(is_shadow_car(other))
        other=cockpit().car;other.name='auto01'
        self.assertFalse(is_shadow_car(other))
        other=cockpit().car;other.wheels[0]['offset']=(-1.1,.4,-1.7)
        self.assertFalse(is_shadow_car(other))
        with self.assertRaises(ValueError):ShadowInterior(SimpleNamespace(car=other))
        # Another game's auto00: its wheels are not at the pivots of the Screamer 1 member.
        other=cockpit().car;other.wheels=wheels_at(RALLY_PIVOTS)
        self.assertFalse(is_shadow_car(other))
        other=cockpit().car;other.source_pivots=dict(RALLY_PIVOTS)
        self.assertFalse(is_shadow_car(other))
        # Without the user's model nothing identifies the car.
        for missing in (None,{},dict(list(PIVOTS.items())[:3])):
            other=cockpit().car;other.source_pivots=missing
            self.assertFalse(is_shadow_car(other))
        other=cockpit().car;del other.source_pivots
        self.assertFalse(is_shadow_car(other))
        # Wheels inboard of the pivots, or both front wheels on one side, are not the reconstructed Shadow's.
        other=cockpit().car;other.wheels=wheels_at(PIVOTS,x=.5)
        self.assertFalse(is_shadow_car(other))
        other=cockpit().car;other.wheels=[{'offset':(1.1 if w['offset'][2]<0 else -1.1,*w['offset'][1:])}
                                          for w in other.wheels]
        self.assertFalse(is_shadow_car(other))

    def test_cockpit_reads_the_cars_own_model_from_the_extraction(self):
        with tempfile.TemporaryDirectory() as directory:
            extract=str(extraction(directory))
            self.assertEqual(c3.model_pivots(extract,'MAP7','auto00'),PIVOTS)
            self.assertEqual(c3.model_pivots(extract,'MAP7','AUTO00'),PIVOTS)
            for name in ('auto01','track','auto00_fl','../auto00','auto0'):
                self.assertIsNone(c3.model_pivots(extract,'MAP7',name))
            self.assertIsNone(c3.model_pivots(extract,'MAP8','auto00'))
            scrm={'parts':[{'name':'auto00','kind':1,'owner':0,'start':0,'count':0,'offset':(0.,0.,0.)}],
                  'v':np.zeros(0,c3.VERTEX),'idx':np.zeros(0,np.int64),'atlas':np.zeros((1,256,4),np.uint8)}
            self.assertEqual(c3.Car(scrm,0,c3.model_pivots(extract,'MAP7','auto00')).source_pivots,PIVOTS)
            self.assertIsNone(c3.Car(scrm,0).source_pivots)

    def test_other_car_keeps_the_existing_dashboard_builder(self):
        ck=cockpit();ck.car.model=1;ck.car.name='auto01'
        ck.spec=dict(c3.CARS[1],gauges=GAUGES);ck.parts=[];ck.paint=np.array((150.,20.,20.));ck.accent=np.array((100.,100.,100.));ck.leather=None
        ck.solve_pitch=lambda:None
        ck.build_shell=lambda:c3.Mesh()
        ck.build_interior=lambda:c3.Mesh()
        ck.build_wheel_and_driver=lambda:None
        ck.build_needles=lambda:None
        ck.build_wipers=lambda:None
        ck.bake=lambda mesh:None
        legacy=SimpleNamespace(mesh=c3.Mesh(),info={'legacy':True},glow=c3.Mesh(),cover=c3.Mesh(),lamps=[],dials={},spec={})
        layout=object()
        ck.art=mock.Mock();ck.art.layout.return_value=layout;ck.art.shape={}  # the layout on the car's picture (Art.layout)
        with mock.patch.object(c3.dash3d,'DashKit') as builder, mock.patch('shadow_interior.ShadowInterior') as custom, \
             mock.patch('measured_details.layout') as measure:
            builder.return_value.build.return_value=legacy
            ck.build()
            ck.art.layout.assert_called_once_with(c3.dash3d.DASH[1],GAUGES)
            measure.assert_called_once_with(ck.art,layout)
            builder.assert_called_once_with(ck,measure.return_value)
            custom.assert_not_called()
        self.assertTrue(ck.info['dash3d']['legacy'])

    def test_real_geometry_is_finite_with_valid_indices_and_normals(self):
        for mesh in (self.kit.mesh,self.kit.glow,self.kit.cover,*(lamp[-1] for lamp in self.kit.lamps)):
            points=np.array(mesh.P);normals=np.array(mesh.N);faces=np.array(mesh.T)
            self.assertTrue(np.isfinite(points).all())
            self.assertTrue(np.isfinite(normals).all())
            np.testing.assert_allclose(np.linalg.norm(normals,axis=1),1.,atol=1e-6)
            self.assertGreaterEqual(faces.min(),0);self.assertLess(faces.max(),len(points))
            triangles=points[faces]
            areas=np.linalg.norm(np.cross(triangles[:,1]-triangles[:,0],triangles[:,2]-triangles[:,0]),axis=1)
            self.assertTrue(np.all(areas>1e-12))
        self.assertGreater(self.kit.mesh.tris(),3000)
        self.assertLess(self.kit.mesh.tris(),100000)

    def test_upholstery_frames_the_actual_windows_without_crossing_the_drivers_view(self):
        ck = cockpit()
        kit = ShadowInterior(ck)
        mesh = c3.Mesh()
        # A partial export without side windows must not invent door-frame anchors.
        self.assertEqual(kit.window_frames(mesh), {})
        self.assertEqual(mesh.tris(), 0)
        ck.leather = np.array((178., 134., 98.))
        for side in (-1, 1):
            # Two asymmetric door openings, including a sloping front corner.
            foot = (side * 1.07, .96, -1.19)
            bottom = (side * 1.21, .87, -.93)
            roof = (side * .78, 1.37, .53 + side * .04)
            pane = np.array([[foot, bottom, roof]])
            if side > 0:
                pane = pane[:, ::-1]
            ck.car.T = np.concatenate((ck.car.T, pane))
            ck.car.glass = np.append(ck.car.glass, True)
            ck.car.Nf = np.vstack((ck.car.Nf, c3.nrm((side, .6, 0.))))
        anchors = kit.window_frames(mesh)
        self.assertEqual(set(anchors), {-1, 1})
        for side, (foot, header, rear, belt) in anchors.items():
            np.testing.assert_array_equal(header, (side*.7, 1.29, -.42))
            np.testing.assert_allclose(rear, (side*.78, 1.37, .53 + side*.04))
            self.assertLess(belt[1], foot[1])
            self.assertLess(foot[2], header[2])
        trim = kit.interior()
        self.assertEqual(kit.info['window_frames'], 2)
        pts = np.asarray(trim.P)
        self.assertTrue(np.isfinite(pts).all())
        np.testing.assert_allclose(np.linalg.norm(trim.N, axis=1), 1., atol=1e-6)
        tri = pts[trim.T]
        self.assertTrue(np.all(np.linalg.norm(np.cross(tri[:,1]-tri[:,0], tri[:,2]-tri[:,0]), axis=1) > 1e-12))
        # Match the dashboard's forward corridor. Even the oblique line to
        # the side pane must clear the trim when no pillar backs it.
        road = np.array([(x, y, -1.) for x in (-.2, 0., .2) for y in (-.16, -.08, 0.)])
        hit, _ = c3.ray_tris(np.tile(kit.E, (len(road), 1)), road, tri)
        self.assertTrue(np.isinf(hit).all())
        side_ray = np.array((.38, -.16, -1.))
        frame_hit, _ = c3.ray_tris(kit.E[None], side_ray[None], np.asarray(mesh.P)[mesh.T])
        self.assertTrue(np.isinf(frame_hit[0]))

    def test_padding_preserves_the_pillars_outline_from_the_eye(self):
        ck = cockpit()
        # A sloping opaque web between the two openings.
        face = np.array([[.76, 1.24, -.56], [.94, 1., -1.02], [1.01, 1.02, -.99]])
        normal = c3.nrm(np.cross(face[1]-face[0], face[2]-face[0]))
        if normal @ (ck.E - face.mean(0)) > 0:
            face, normal = face[::-1], -normal
        ck.car.T = np.concatenate((ck.car.T, face[None]))
        ck.car.Nf = np.vstack((ck.car.Nf, normal))
        ck.car.area = np.append(ck.car.area, .01)
        ck.car.glass = np.append(ck.car.glass, False)
        shell = ShadowInterior(ck).shell()
        self.assertEqual(ck.info['shell_source_faces'], 1)
        # Compare the projected boundary with the inserted padding vertices.
        p = np.array(shell.P)[:6] - ck.E
        uv = p[:, :2] / -p[:, 2:]
        basis = np.vstack((uv[:3].T, np.ones(3)))
        weights = np.linalg.solve(basis, np.vstack((uv[3:].T, np.ones(3))))
        self.assertTrue((weights > 0.).all())

    def test_rear_deck_is_not_lined_as_part_of_the_cockpit(self):
        ck = cockpit()
        def add_panel(z):
            face = np.array([[[-.1,.84,z],[.1,.84,z],[0.,.94,z]]])
            ck.car.T = np.concatenate((ck.car.T, face))
            ck.car.Nf = np.vstack((ck.car.Nf, (0.,0.,1.)))
            ck.car.area = np.append(ck.car.area, .01)
            ck.car.glass = np.append(ck.car.glass, False)
        add_panel(1.09)
        kit = ShadowInterior(ck)
        kit.shell()
        self.assertEqual(ck.info['shell_source_faces'], 0)
        add_panel(.91)
        kit.shell()
        self.assertEqual(ck.info['shell_source_faces'], 1)

    def test_instruments_are_recessed_and_visible_from_driver(self):
        triangles=np.array(self.kit.mesh.P)[np.array(self.kit.mesh.T)]
        for name,dial in self.kit.dials.items():
            direction=dial['centre']-self.ck.E
            distance=np.linalg.norm(direction)
            hit,_=c3.ray_tris(self.ck.E[None],(direction/distance)[None],triangles)
            self.assertGreaterEqual(hit[0],distance-.030,(name,hit[0],distance))
            self.assertLessEqual(hit[0],distance+.002,(name,hit[0],distance))
        self.assertEqual(set(self.kit.dials),{'speed','rpm','clock'})

    def test_driver_finish_follows_the_livery_without_moving_the_helmet_or_sleeves(self):
        def parts(colour):
            ck = cockpit()
            ck.paint = np.array((46.,52.,64.))
            ck.accent = np.asarray(colour)
            ck.kit = ShadowInterior(ck)
            ck.parts = []
            ck.build_wheel_and_driver()
            driver = {kind: mesh for _,kind,mesh,_ in ck.parts if kind != c3.KIND_WHEEL}
            crown = np.max(np.array(driver[c3.KIND_DRIVER].P)[:,1])
            self.assertAlmostEqual(ck.info['driver_headroom'], ck.roof_y - crown)
            return driver

        warm = parts((187.,48.,29.))
        cool = parts((42.,79.,197.))
        self.assertEqual(set(warm), set(cool))
        for kind, a in warm.items():
            b = cool[kind]
            for field in ('P', 'N', 'T', 'UV', 'PAT', 'TB', 'TS'):
                np.testing.assert_array_equal(getattr(a,field), getattr(b,field))
            self.assertTrue(np.isfinite(a.P).all() and np.isfinite(a.C).all())
            np.testing.assert_allclose(np.linalg.norm(a.N,axis=1), 1., atol=1e-6)
            tri = np.asarray(a.P)[a.T]
            normals = np.cross(tri[:,1]-tri[:,0], tri[:,2]-tri[:,0])
            self.assertTrue((np.linalg.norm(normals,axis=1) > 1e-12).all())
        self.assertFalse(np.array_equal(warm[c3.KIND_DRIVER].C, cool[c3.KIND_DRIVER].C))

    def test_vent_rim_and_louvres_clear_the_pod_and_door_from_the_driving_position(self):
        kit = self.kit
        mount = kit.info['dash_mounts'][0]
        centre, normal = np.asarray(mount['centre']), np.asarray(mount['normal'])
        radius = mount['outer_radius']
        self.assertLess(centre[0] + radius, kit.dash_half_width)
        self.assertGreater(centre[0] - radius, kit.cluster_centre[0] + kit.pod_half_width)
        a,b = kit.sections['binnacle']
        pod = np.asarray(kit.mesh.P)[np.asarray(kit.mesh.T)[a:b]]
        door = c3.Mesh()
        anchors = np.array([[1.09,.92,-1.23], [.81,1.34,-.48], [.78,1.36,.63], [1.24,.82,-1.03]])
        kit.door_trim(door, 1, anchors, np.array((154.,103.,62.)))
        trim = np.asarray(door.P)[door.T]
        up = c3.nrm(np.cross(kit.right, normal))
        angles = np.linspace(0, 2*math.pi, 48, endpoint=False)
        ring = np.cos(angles)[:,None]*kit.right + np.sin(angles)[:,None]*up
        for r in (radius-.004, radius-.016):
            targets = centre + normal*.004 + r*ring
            for triangles in (pod, trim):
                t,_ = c3.ray_tris(np.tile(kit.E,(len(targets),1)), targets-kit.E, triangles)
                self.assertTrue((t > 1.).all())

    def test_fixed_column_bearing_is_closed_and_reaches_the_lower_pod(self):
        kit=ShadowInterior(cockpit())
        kit.column_housing()
        mesh=kit.mesh
        faces=np.asarray(mesh.T)
        edges=np.sort(np.stack([faces,np.roll(faces,1,axis=1)],axis=-1),axis=-1)
        _,multiplicity=np.unique(edges.reshape(-1,2),axis=0,return_counts=True)
        self.assertTrue((multiplicity==2).all())
        np.testing.assert_allclose(np.linalg.norm(mesh.N,axis=1),1.,atol=1.e-6)
        profile=np.asarray(mesh.P)-self.kit.cluster_centre
        self.assertLess(float((profile@self.kit.normal).min()),0.)
        self.assertGreater(float((profile@self.kit.normal).max()),.04)
        # The rotating shaft enters the fixed collar without clipping its bore.
        offset=np.asarray(mesh.P)-self.kit.wheel_centre
        radius=np.linalg.norm(np.cross(offset,self.kit.axis),axis=1)
        self.assertGreater(radius.min(),.13*self.kit.wheel_radius)

    def test_hands_reach_the_wheel_through_full_steering_and_body_lean(self):
        ck=cockpit();ck.spec=dict(c3.CARS[0],gauges=GAUGES);ck.parts=[]
        ck.paint=np.array((180.,25.,25.));ck.accent=np.array((180.,100.,40.))
        ck.kit=ShadowInterior(ck).build()
        ck.build_wheel_and_driver()
        arm_length=ck.arms['L1']+ck.arms['L2']
        self.assertLessEqual(ck.info['wheel_reach']['max_distance'],arm_length-.006)
        for lean in np.linspace(-.08,.08,9):
            shoulders=(np.array([ck.arms['shoulder_l'],ck.arms['shoulder_r']])-ck.arms['H']) @ c3.rot_axis((0,0,1),lean)+ck.arms['H']
            for steer in np.linspace(-2.4,2.4,65):
                wrists=np.array([ck.arms['wrist_l'],ck.arms['wrist_r']]) @ c3.rot_axis(ck.wheel['axis'],steer)+ck.wheel['C']
                self.assertLessEqual(float(np.linalg.norm(wrists-shoulders,axis=1).max()),arm_length-.005)
        self.assertTrue({c3.KIND_WHEEL,c3.KIND_DRIVER,c3.KIND_UPPER_L,c3.KIND_UPPER_R,
                         c3.KIND_FORE_L,c3.KIND_FORE_R}.issubset({kind for _,kind,_,_ in ck.parts}))
        # The real reference has the wheel in front of the cluster. Natural dial
        # overlap is intentional; lowering the wheel to expose every tick is not.
        # The steering axis meets the lower pod. The hub, wheel and cluster
        # stay centred in front of the same eye.
        self.assertAlmostEqual(ck.wheel['C'][0],ck.E[0])
        self.assertAlmostEqual(ck.kit.cluster_centre[0],ck.E[0])
        self.assertGreater(ck.arms['shoulder_l'][0]-ck.arms['shoulder_r'][0],.40)
        self.assertGreater(ck.arms['shoulder_l'][1]-ck.arms['H'][1],.51)
        self.assertGreater(ck.wheel['C'][2],ck.kit.cluster_centre[2])
        self.assertGreaterEqual(ck.E[2]-ck.wheel['C'][2],.49)
        self.assertGreaterEqual(ck.info['driver_headroom'],.02)
        # The shaft goes into a fixed bearing, with a short exposed bellows.
        axis=ck.wheel['axis']
        hub_back=ck.wheel['C']-axis*(.04+.12*ck.kit.wheel_radius)
        nose=np.array(ck.kit.info['column_housing']['nose'])
        gap=(hub_back-nose)@axis
        self.assertGreaterEqual(gap,.030)
        self.assertLessEqual(gap,.050)
        np.testing.assert_allclose(hub_back-nose,axis*gap,atol=1.e-8)
        np.testing.assert_allclose(nose-ck.info['steering_column_end'],axis*.016,atol=1.e-8)
        wheel=next(mesh for _,kind,mesh,_ in ck.parts if kind==c3.KIND_WHEEL)
        # The sculpted wheel and both gloves remain one rigid steering part.
        np.testing.assert_allclose(np.linalg.norm(wheel.N, axis=1), 1., atol=1e-6)
        self.assertTrue(np.isfinite(wheel.P).all())
        faces = np.array(wheel.P)[wheel.T]
        area = np.cross(faces[:,1]-faces[:,0], faces[:,2]-faces[:,0])
        self.assertTrue(np.all(np.linalg.norm(area, axis=1) > 1e-12))
        self.assertGreater(wheel.tris(), 3000)
        points=np.array(wheel.P)-ck.E
        in_front=points[:,2]<-.1
        top=np.max(points[in_front,1]/-points[in_front,2])
        dial=ck.kit.dials['speed']['centre']-ck.E
        self.assertGreater(top,dial[1]/-dial[2])
        np.testing.assert_allclose(ck.wheel['C'],ck.kit.wheel_centre,atol=1e-6)
        triangles=np.array(wheel.P)[np.array(wheel.T)]
        # For a full revolution, every point traces a circle perpendicular
        # to the column. Bound its nearest distance to the instrument face.
        offsets=np.asarray(wheel.P)-ck.wheel['C']
        radii=np.linalg.norm(np.cross(offsets,axis),axis=1)
        projection=(ck.wheel['C']-ck.kit.cluster_centre)@ck.kit.normal
        axial=(offsets@axis)*(axis@ck.kit.normal)
        sweep=radii*np.linalg.norm(np.cross(axis,ck.kit.normal))
        self.assertGreater(float(np.min(projection+axial-sweep)),.030)
        # The inboard outlet sits above the driver's neutral grip. Check
        # the whole lip against both the actual wheel and the instrument pod.
        mount = ck.kit.info['dash_mounts'][-1]
        centre,normal,axes = (np.asarray(mount[key]) for key in ('centre','normal','axes'))
        np.testing.assert_allclose(axes @ normal,0.,atol=1.e-9)
        angles = np.linspace(0,2*math.pi,32,endpoint=False)
        lip = centre + normal*.004 + .84*np.column_stack((np.cos(angles),np.sin(angles))) @ axes
        first,end = ck.kit.sections['binnacle']
        pod = np.asarray(ck.kit.mesh.P)[ck.kit.mesh.T[first:end]]
        for obstacle in (triangles,pod):
            hit,_ = c3.ray_tris(ck.E[None],lip-ck.E,obstacle)
            self.assertTrue((hit>=1.).all())
        centres=np.array([mesh.P[0] for *_,mesh in ck.kit.lamps])
        hits,_=c3.ray_tris(np.tile(ck.E,(len(centres),1)),centres-ck.E,triangles)
        self.assertTrue((hits>=1.).all())
        speed=ck.kit.dials['speed']
        for angle in np.deg2rad((-30,0,30)):
            target=speed['centre']+speed['radius']*.60*(speed['up']*np.cos(angle)+speed['right']*np.sin(angle))
            delta=target-ck.E;distance=np.linalg.norm(delta)
            hit,_=c3.ray_tris(ck.E[None],(delta/distance)[None],triangles)
            self.assertGreaterEqual(hit[0],distance-.001)

    def test_dashboard_is_recessed_with_supported_components_and_joined_console(self):
        np.testing.assert_allclose(self.kit.dash_origin,self.kit.layout+(0.,0.,-.22))
        mount=self.kit.dash_origin+(0.,-.27,-.87)
        view=self.kit.cluster_centre-self.ck.E
        np.testing.assert_allclose(view,(mount-self.ck.E)*self.kit.cluster_scale)
        self.assertLess(self.kit.cluster_scale,1.)
        self.assertGreater(self.kit.cluster_scale,.7)
        top,_,_=self.kit.console_surface(0.,-.57)
        rear,_,_=self.kit.console_surface(0.,.35)
        self.assertAlmostEqual(top[2],self.kit.layout[2]-.57-.22)
        self.assertAlmostEqual(rear[2],self.kit.layout[2]+.35)
        self.assertEqual(len(self.kit.info['dash_mounts']),3)
        for mount in self.kit.info['dash_mounts']:
            delta=np.array(mount['centre'])-mount['surface']
            np.testing.assert_allclose(delta,np.array(mount['normal'])*.014,atol=1e-8)
            self.assertGreater(mount['surface'][1],.6)
            self.assertLess(mount['surface'][1],1.)

    def test_driver_seat_adjustment_does_not_move_the_dashboard(self):
        previous=cockpit();previous.E=np.array((.55,1.10,.38))
        old=ShadowInterior(previous).build()
        np.testing.assert_array_equal(old.cluster_centre,self.kit.cluster_centre)
        np.testing.assert_array_equal(np.array(old.mesh.P),np.array(self.kit.mesh.P))
        self.assertGreater(self.kit.E[1],old.E[1])
        self.assertLess(self.kit.E[2],old.E[2])

    def test_dashboard_does_not_block_the_forward_road(self):
        triangles=np.array(self.kit.mesh.P)[np.array(self.kit.mesh.T)]
        directions=c3.nrm(np.array([[-.2,0,-1],[0,0,-1],[.2,0,-1],[0,-.10,-1]]))
        hits,_=c3.ray_tris(np.repeat(self.ck.E[None],len(directions),axis=0),directions,triangles)
        self.assertTrue(np.isinf(hits).all(),hits)

    def test_dials_use_the_picture_without_added_title_or_replacement_marks(self):
        for i,(_,x,y,r,*_) in enumerate(GAUGES):
            image,_=c3.dash3d.clean_dial(self.ck.art.rgb,self.ck.art.mask,x,y,r)
            for index in (2*i,2*i+1):
                np.testing.assert_array_equal(self.ck.atlas.images[index],image)
            self.assertTrue(image[:,:,3].any())
            self.assertFalse(image[:,:,3].all())
        ck=cockpit()
        ck.car.title='VORTEX'
        named=ShadowInterior(ck).build()
        self.assertEqual(len(named.ck.atlas.images),len(self.ck.atlas.images))
        for a,b in zip(named.ck.atlas.images,self.ck.atlas.images):
            np.testing.assert_array_equal(a,b)

    def test_gear_lenses_keep_their_art_and_have_independent_switched_layers(self):
        self.assertEqual(len(self.kit.lamps),6)
        for i,(_,func,arg,emission,mesh) in enumerate(self.kit.lamps):
            self.assertEqual((func,arg),(c3.dash3d.LAMP_GEAR,i))
            self.assertGreater(emission,0.)
            self.assertTrue(all(p==c3.PATTERN_ATLAS | (2<<8) for p in mesh.PAT))
            lens=self.layout['lamps'][i]
            x,y=lens['c']
            r=lens['r']
            h=r/c3.dash3d.ASPECT_Y
            base=c3.dash3d.crop_texture(self.ck.art.rgb,self.ck.art.mask,(x-r,y-h,x+r,y+h),64,64)
            lit=-1-mesh.TB[0]
            np.testing.assert_array_equal(self.ck.atlas.images[lit-1],base)
            self.assertGreater(self.ck.atlas.images[lit][:,:,0].max(),base[:,:,0].max())
            if i:
                self.assertGreater(mesh.P[0]@self.kit.right,self.kit.lamps[i-1][-1].P[0]@self.kit.right)

    def test_missing_warning_strip_and_partial_gears_cannot_use_fallback_positions(self):
        art=instruments()
        with self.assertRaisesRegex(ValueError,'warning strip'):
            warning_strip(np.zeros_like(art.mask,float),art.mask,art.measured_gauges,self.layout['lamps'])
        with mock.patch('measured_details.measure_details',return_value=dict(
                lamps=self.layout['lamps'][:2]+self.layout['lamps'][3:],dials=[dict(name='clock')])):
            with self.assertRaisesRegex(ValueError,'Missing gear'):
                instrument_layout(art)
        with mock.patch('measured_details.measure_details',return_value=dict(
                lamps=self.layout['lamps'][:-1],dials=[dict(name='clock')])):
            with self.assertRaisesRegex(ValueError,'Incomplete gear'):
                instrument_layout(art)

    def test_native_gear_parts_and_measured_pointer_sweeps(self):
        ck=cockpit()
        ck.parts=[]
        ck.paint=np.array((150.,20.,20.))
        ck.accent=np.array((100.,100.,100.))
        ck.leather=None
        ck.build_interior=c3.Mesh
        ck.build_wipers=lambda:None
        ck.bake=lambda mesh:None
        with mock.patch.object(ShadowInterior,'shell',return_value=c3.Mesh()), \
                mock.patch.object(c3,'roof_above',return_value=1.33), \
                mock.patch.object(c3,'floor_below',return_value=.18):
            ck.build()
        lamps=[params[6:8] for _,kind,_,params in ck.parts if kind==c3.KIND_LAMP]
        self.assertEqual(lamps,[[c3.dash3d.LAMP_GEAR,i] for i in range(6)])
        needles=[params for _,kind,_,params in ck.parts if kind in (c3.KIND_NEEDLE_SPEED,c3.KIND_NEEDLE_RPM)]
        self.assertEqual(len(needles),len(GAUGES))
        for (name,_,_,_,start,end,maximum),params in zip(GAUGES,needles):
            np.testing.assert_array_equal(params[:3],ck.kit.dials[name]['centre'])
            self.assertAlmostEqual(params[6],math.radians(end-start))
            self.assertEqual(params[7],maximum)

    def test_a_fastener_needs_the_matching_slot(self):
        light=np.zeros((80,140))
        light[36:42,21:27]=100.
        light[38,21:27]=10.
        bolts=[(24.,39.)]
        self.assertEqual(matched_fasteners(light,bolts,70),bolts)
        light[:,95:135]=light[:,5:45]
        found=matched_fasteners(light,bolts,70)
        self.assertEqual(len(found),2)
        np.testing.assert_allclose(found[1],(114.,39.),atol=1.)


    def test_car_title_is_read_from_the_users_cardat(self):
        def cardat(text,raw=None):
            directory=tempfile.TemporaryDirectory();self.addCleanup(directory.cleanup)
            (Path(directory.name)/'LOCAL').mkdir()
            (Path(directory.name)/'LOCAL'/'CARDAT.TXT').write_bytes(raw if raw is not None else text.encode('ascii'))
            return directory.name
        def car(name,manual=0,speed=280,grip=3,accel=2,bonus=0):
            return '%s\r\n%d\r\n%d\r\n%d\r\n%d\r\n%d\r\n'%(name,manual,speed,grip,accel,bonus)
        roster=('* invented roster\r\n\r\n'+car('  VORTEX \t')+car('VORTEX',1)+'*\tcomment\r\n'+car('ZEPHYR')
                +car('ZEPHYR',1)+car('NOVA 9')+car('NOVA 9',1))
        extract=cardat(roster)
        # Each model is listed as an automatic then a manual: model nn's first entry is entry 2 * nn.
        self.assertEqual(c3.model_title(extract,'auto00'),'VORTEX')
        self.assertEqual(c3.model_title(extract,'AUTO01'),'ZEPHYR')
        self.assertEqual(c3.model_title(extract,'auto02'),'NOVA 9')
        self.assertIsNone(c3.model_title(extract,'auto03'))
        for name in ('track','auto00_fl','auto0','../auto00'):
            self.assertIsNone(c3.model_title(extract,name))
        self.assertIsNone(c3.model_title(cardat('',b''),'auto00'))
        self.assertIsNone(c3.model_title(str(Path(extract)/'missing'),'auto00'))
        # A malformed group ends the list (the engine's reader); a numeric name is not a name.
        self.assertIsNone(c3.model_title(cardat(car('VORTEX',speed=0)+car('VORTEX',1)),'auto00'))
        self.assertEqual(c3.model_title(cardat(car('VORTEX')+car('VORTEX',grip=7)+car('ZEPHYR')),'auto00'),'VORTEX')
        self.assertIsNone(c3.model_title(cardat(car('VORTEX')+car('VORTEX',grip=7)+car('ZEPHYR')),'auto01'))
        self.assertIsNone(c3.model_title(cardat(car('4711')+car('4711',1)),'auto00'))
        # A name the dial's font cannot draw as ASCII gives no name.
        self.assertIsNone(c3.model_title(cardat('',car('V\xd6RTEX').encode('latin-1')+car('X',1).encode()),'auto00'))
        scrm={'parts':[{'name':'auto00','kind':1,'owner':0,'start':0,'count':0,'offset':(0.,0.,0.)}],
              'v':np.zeros(0,c3.VERTEX),'idx':np.zeros(0,np.int64),'atlas':np.zeros((1,256,4),np.uint8)}
        self.assertEqual(c3.Car(scrm,0,None,c3.model_title(extract,'auto00')).title,'VORTEX')
        self.assertIsNone(c3.Car(scrm,0).title)

    def test_night_backlight_covers_controls_and_dial_marks_not_whole_panels(self):
        self.assertEqual(len(self.kit.info['backlit_controls']),13)
        self.assertIn('radio',self.kit.info['backlit_controls'])
        self.assertIn('climate_TEMP',self.kit.info['backlit_controls'])
        labels=[(-1-i,image) for i,image in enumerate(self.ck.atlas.images) if image.shape==(32,128,4)]
        self.assertEqual(len(labels),13)
        for base,image in labels:
            self.assertIn(base,self.kit.mesh.TB)
            self.assertIn(base,self.kit.glow.TB)
            count=np.count_nonzero(image[:,:,3])
            self.assertGreater(count,30)
            self.assertLess(count,image.shape[0]*image.shape[1]/2)
        self.assertTrue(all((p&255)==c3.PATTERN_ALPHA for p in self.kit.glow.PAT))
        self.assertGreater(self.kit.spec['glow'],0)
        self.assertLess(self.kit.spec['glow'],1)

    def test_backlit_console_labels_are_not_buried_in_the_console(self):
        eye=np.array((.02,1.16,.65))
        triangles=np.array(self.kit.mesh.P)[np.array(self.kit.mesh.T)]
        for name,surface in self.kit.info['control_surfaces'].items():
            target=np.array(surface['centre'])
            delta=target-eye;distance=np.linalg.norm(delta)
            hit,_=c3.ray_tris(eye[None],(delta/distance)[None],triangles)
            self.assertGreaterEqual(hit[0],distance-.003,(name,hit[0],distance))
            self.assertLessEqual(hit[0],distance+.003,(name,hit[0],distance))

    def test_mirror_reflects_toward_rear_glazing_from_actual_eye(self):
        kit=ShadowInterior(cockpit()).build();mesh=c3.Mesh()
        with mock.patch.object(c3,'roof_above',return_value=1.33):kit.mirror(mesh)
        record=kit.info['mirror'];point=np.array(record['centre']);normal=np.array(record['normal'])
        incoming=c3.nrm(point-kit.E)
        reflected=incoming-2*np.dot(incoming,normal)*normal
        wanted=c3.nrm(np.array(record['rear_target'])-point)
        np.testing.assert_allclose(reflected,wanted,atol=1e-7)
        self.assertLess(record['centre'][1],record['mount'][1])
        self.assertAlmostEqual(np.linalg.norm(normal),1.)
        self.assertEqual(sum(p==c3.PATTERN_MIRROR for p in mesh.PAT),4)
        self.assertGreater(mesh.tris(),100)
        pitch=math.radians(8)
        forward=np.array((0.,-math.sin(pitch),-math.cos(pitch)))
        up=np.array((0.,math.cos(pitch),-math.sin(pitch)))
        right=np.array((-1.,0.,0.))
        corners=np.array([p for p,pat in zip(mesh.P,mesh.PAT) if pat==c3.PATTERN_MIRROR])-kit.E
        depth=corners@forward
        self.assertTrue(np.all(depth>0))
        x=(corners@right)/depth/math.tan(math.radians(58)/2)
        y=(corners@up)/depth/math.tan(math.radians(58)/2)
        self.assertTrue(np.all(np.abs(y)<.95))
        self.assertTrue(np.all(np.abs(x)<16/9))
        self.assertGreaterEqual(np.count_nonzero(np.abs(x)<4/3),2)


if __name__=='__main__':unittest.main()
