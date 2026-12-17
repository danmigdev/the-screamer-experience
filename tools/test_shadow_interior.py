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
from shadow_interior import ShadowInterior, dial_texture, is_shadow_car
from test_repair_shadow import PIVOTS, RALLY_PIVOTS, extraction


# Invented gauges, as tools/dash3d.py measures them on a cockpit picture (name, X, Y, face radius, zero and full-scale
# angles, full scale).
GAUGES = [('speed', 180.5, 330.5, 48.0, -120.0, 120.0, 300.0), ('rpm', 450.5, 330.5, 47.0, -115.0, 115.0, 9000.0)]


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
    ck.E=np.array((.55,1.17,.15));ck.atlas=c3.Atlas();ck.floor_y=.24;ck.roof_y=1.33
    ck.trim=np.array((38.,39.,41.));ck.wall=np.array((130.,101.,73.));ck.head=np.array((105.,101.,95.))
    ck.info={};ck.pitch=math.radians(8)
    return ck


class InteriorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ck=cockpit();cls.kit=ShadowInterior(cls.ck).build()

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
        with mock.patch.object(c3.dash3d,'DashKit') as builder, mock.patch('shadow_interior.ShadowInterior') as custom:
            builder.return_value.build.return_value=legacy
            ck.build()
            ck.art.layout.assert_called_once_with(c3.dash3d.DASH[1],GAUGES)
            builder.assert_called_once_with(ck,layout)
            custom.assert_not_called()
        self.assertTrue(ck.info['dash3d']['legacy'])

    def test_real_geometry_is_finite_with_valid_indices_and_normals(self):
        for mesh in (self.kit.mesh,self.kit.glow,self.kit.cover):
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

    def test_instruments_are_recessed_and_visible_from_driver(self):
        triangles=np.array(self.kit.mesh.P)[np.array(self.kit.mesh.T)]
        for name,dial in self.kit.dials.items():
            direction=dial['centre']-self.ck.E
            distance=np.linalg.norm(direction)
            hit,_=c3.ray_tris(self.ck.E[None],(direction/distance)[None],triangles)
            self.assertGreaterEqual(hit[0],distance-.030,(name,hit[0],distance))
            self.assertLessEqual(hit[0],distance+.002,(name,hit[0],distance))
        self.assertEqual(set(self.kit.dials),{'speed','rpm','fuel','oil','water','volts'})

    def test_hands_reach_the_wheel_through_full_steering_and_body_lean(self):
        ck=cockpit();ck.spec=dict(c3.CARS[0],gauges=GAUGES);ck.parts=[]
        ck.paint=np.array((180.,25.,25.));ck.accent=np.array((180.,100.,40.))
        ck.kit=ShadowInterior(ck).build()
        ck.build_wheel_and_driver()
        self.assertLessEqual(ck.info['wheel_reach']['max_distance'],.634)
        for lean in np.linspace(-.08,.08,9):
            shoulders=(np.array([ck.arms['shoulder_l'],ck.arms['shoulder_r']])-ck.arms['H']) @ c3.rot_axis((0,0,1),lean)+ck.arms['H']
            for steer in np.linspace(-2.4,2.4,65):
                wrists=np.array([ck.arms['wrist_l'],ck.arms['wrist_r']]) @ c3.rot_axis(ck.wheel['axis'],steer)+ck.wheel['C']
                self.assertLessEqual(float(np.linalg.norm(wrists-shoulders,axis=1).max()),.635)
        self.assertTrue({c3.KIND_WHEEL,c3.KIND_DRIVER,c3.KIND_UPPER_L,c3.KIND_UPPER_R,
                         c3.KIND_FORE_L,c3.KIND_FORE_R}.issubset({kind for _,kind,_,_ in ck.parts}))
        # The real reference has the wheel in front of the cluster. Natural dial
        # overlap is intentional; lowering the wheel to expose every tick is not.
        self.assertGreater(ck.wheel['C'][1],ck.kit.cluster_centre[1]-.02)
        self.assertGreater(ck.wheel['C'][2],ck.kit.cluster_centre[2])
        self.assertGreaterEqual(ck.E[2]-ck.wheel['C'][2],.30)
        self.assertGreaterEqual(ck.info['driver_headroom'],.02)
        self.assertLess(ck.info['steering_column_end'][2],ck.kit.cluster_centre[2])
        wheel=next(mesh for _,kind,mesh,_ in ck.parts if kind==c3.KIND_WHEEL)
        points=np.array(wheel.P)-ck.E
        in_front=points[:,2]<-.1
        top=np.max(points[in_front,1]/-points[in_front,2])
        dial=ck.kit.dials['speed']['centre']-ck.E
        self.assertGreater(top,dial[1]/-dial[2])
        np.testing.assert_allclose(ck.wheel['C'],(.55,.885,-.26),atol=1e-6)
        triangles=np.array(wheel.P)[np.array(wheel.T)]
        speed=ck.kit.dials['speed']
        for angle in np.deg2rad((-30,0,30)):
            target=speed['centre']+speed['radius']*.60*(speed['up']*np.cos(angle)+speed['right']*np.sin(angle))
            delta=target-ck.E;distance=np.linalg.norm(delta)
            hit,_=c3.ray_tris(ck.E[None],(delta/distance)[None],triangles)
            self.assertGreaterEqual(hit[0],distance-.001)

    def test_dashboard_is_recessed_with_supported_components_and_joined_console(self):
        np.testing.assert_allclose(self.kit.dash_origin,self.kit.layout+(0.,0.,-.22))
        self.assertAlmostEqual(self.kit.cluster_centre[2],self.kit.layout[2]-.87-.22)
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

    def test_procedural_dial_art_has_marks_without_a_dashboard_photo(self):
        image=dial_texture(350,'km/h',7)
        self.assertEqual(image.shape,(256,256,4))
        self.assertGreater(np.count_nonzero(image[:,:,3]),1000)
        self.assertLess(np.count_nonzero(image[:,:,3]),20000)
        self.assertGreater(np.unique(image.reshape(-1,4),axis=0).shape[0],10)
        np.testing.assert_array_equal(image,dial_texture(350,'km/h',7))

    def test_dial_carries_the_name_read_from_the_users_files_or_none(self):
        plain=dial_texture(350,'km/h',7)
        named=dial_texture(350,'km/h',7,name='VORTEX')
        np.testing.assert_array_equal(plain,dial_texture(350,'km/h',7,name=None))
        np.testing.assert_array_equal(plain,dial_texture(350,'km/h',7,name=''))
        changed=np.any(named!=plain,axis=2)
        self.assertTrue(changed.any())
        rows=np.nonzero(changed.any(axis=1))[0]
        self.assertGreater(rows.min(),178)
        self.assertLess(rows.max(),200)
        self.assertFalse(np.array_equal(named,dial_texture(350,'km/h',7,name='ZEPHYR')))
        # The cockpit's dials take the car's title (cockpit3d.model_title) when it has one.
        ck=cockpit();ck.car.title='VORTEX'
        titled=ShadowInterior(ck).build()
        self.assertEqual(len(titled.ck.atlas.images),len(self.ck.atlas.images))
        differing=[i for i,(a,b) in enumerate(zip(titled.ck.atlas.images,self.ck.atlas.images)) if not np.array_equal(a,b)]
        self.assertEqual(len(differing),2*len(titled.dials))  # every dial face, lit and unlit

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

    def test_night_backlight_covers_controls_and_aux_needles_not_whole_panels(self):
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
        self.assertEqual(sum((p&255)==0 for p in self.kit.glow.PAT),16)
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
