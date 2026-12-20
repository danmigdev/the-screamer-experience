"""Asset-free mirror geometry, paint selection and SCRM preservation checks."""
from pathlib import Path
from collections import Counter
from itertools import product
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
sys.path.insert(0,str(Path(__file__).resolve().parent))
import numpy as np
import cockpit3d as c3
import mirror_optics as optics
import repair_shadow as repair
import shadow_mirrors as mirrors
import add_shadow_mirrors as upgrade
from test_repair_shadow import NO_WINDOWS,PIVOTS,RALLY_PIVOTS,fixture,read_mesh
from test_shadow_interior import cockpit


def door_faces():
    out=[]
    for side in (-1,1):
        corners=np.array([(side*1.2,.7,-1.6),(side*1.2,1.,-1.6),
                          (side*1.2,1.,-.9),(side*1.2,.7,-.9)])
        for ids in ((0,1,2),(0,2,3)):
            face=np.zeros(3,repair.VERTEX_DTYPE);face['pos']=corners[list(ids)]
            normal=np.cross(face['pos'][1]-face['pos'][0],face['pos'][2]-face['pos'][0])
            if normal[0]*side<0:face=face[::-1].copy()
            face['normal']=(side,0,0);face['color']=0xFF1212E6
            out.append(face)
    return np.array(out)


def write_eye(path):
    record=np.zeros(64,'<f4');record[:3]=(.55,1.17,.15)
    part=struct.pack('<32s4I12f',b'cockpit',0,1,0,3,*([0.]*12))
    vertices=np.zeros(3,c3.VERTEX);vertices['normal' if 'normal' in vertices.dtype.names else 'n']=(0,1,0)
    path.write_bytes(struct.pack('<4s6I',b'SCKP',2,1,1,3,3,1)+record.tobytes()+part+
                     vertices.tobytes()+np.arange(3,dtype='<u4').tobytes()+bytes(1024))


class MirrorTests(unittest.TestCase):
    def test_rounded_housing_has_closed_poles(self):
        mesh=c3.Mesh()
        mirrors.closed_housing(c3,mesh,np.zeros(3),(.165,.073,.039),(230,18,18),np.eye(3))
        edges=Counter()
        for face in mesh.T:
            points=[tuple(np.round(mesh.P[i],9)) for i in face]
            for i,j in ((0,1),(1,2),(2,0)):
                edges[tuple(sorted((points[i],points[j])))]+=1
        self.assertTrue(all(count==2 for count in edges.values()))

    def test_exterior_float32_surfaces_have_no_boundary_or_reversed_edges(self):
        ck=cockpit()
        mesh,_=mirrors.build_exterior_mirrors(c3,ck.car,door_faces(),ck.E,paint=(230,18,18))
        vertices,indices=mirrors.mesh_vertices(mesh,repair.VERTEX_DTYPE)
        faces=vertices['pos'][indices].reshape(-1,3,3)
        directed=Counter()
        for face in faces:
            points=[tuple(p) for p in face]
            for i,j in ((0,1),(1,2),(2,0)):
                self.assertNotEqual(points[i],points[j])
                directed[(points[i],points[j])]+=1
        # The plate and bezel share one welded rim at the exported precision.
        for (a,b),count in directed.items():
            self.assertEqual(count,1)
            self.assertEqual(count,directed[(b,a)])
        cross=np.cross(faces[:,1]-faces[:,0],faces[:,2]-faces[:,0])
        normals=vertices['normal'][indices].reshape(-1,3,3)
        self.assertTrue(np.all((normals*cross[:,None,:]).sum(axis=2)>0))

    def test_paint_sampling_excludes_dark_inner_liners(self):
        car=SimpleNamespace(glass=np.zeros(3,bool),decal=np.zeros(3,bool),
            pattern=np.array([5,7<<29,5],np.uint32),area=np.array([2.,100.,.1]),
            T=np.ones((3,3,3)),texel_colour=lambda i:np.array([(230,18,18),(20,20,20),(240,240,240)][i]))
        np.testing.assert_array_equal(mirrors.exterior_paint(car),(230,18,18))

    def test_mount_needs_an_opaque_seat_under_the_whole_gasket(self):
        # A thin raised ridge projects in front of an otherwise flat panel.
        wall = door_faces()
        ridge = wall.copy()
        ridge['pos'][:, :, 0] *= 1.1
        ridge['pos'][:, :, 1] = np.where(ridge['pos'][:, :, 1] > .8, .97, .95)
        for side in (-1, 1):
            with self.assertRaises(ValueError):
                mirrors.body_mount(c3, ridge, side, -1.32)
            point, normal = mirrors.body_mount(c3, np.concatenate((wall, ridge)), side, -1.32)
            self.assertAlmostEqual(side*point[0], 1.2, places=6)
            self.assertGreater(side*normal[0], .99)

    def test_both_mirrors_have_real_reflectors_and_attached_mounts(self):
        ck=cockpit();mesh,report=mirrors.build_exterior_mirrors(c3,ck.car,door_faces(),ck.E,paint=(230,18,18))
        self.assertEqual(len(report['exterior']),2)
        self.assertEqual(sum(r['driver_side'] for r in report['exterior']),1)
        self.assertTrue(all(p>>29==6 for p in mesh.PAT))
        plate=np.asarray(mesh.P)[(np.asarray(mesh.PAT)&255)==c3.PATTERN_MIRROR]
        for item in report['exterior']:
            centre=np.array(item['centre']);normal=np.array(item['normal']);mount=np.array(item['mount'])
            self.assertAlmostEqual(abs(mount[0]),1.2,places=6)
            self.assertGreater(abs(centre[0]),abs(mount[0]))
            incoming=c3.nrm(centre-ck.E)
            ray=incoming-2*(incoming@normal)*normal
            np.testing.assert_allclose(ray,c3.nrm(np.array(item['rear_target'])-centre),atol=1e-7)
            # The rounded plate is a planar fan with one vertex at the
            # calibrated centre and a welded ring along the rubber lip.
            side=plate[plate[:,0]*centre[0]>0]
            rim=np.array(item['corners'])
            self.assertGreater(len(rim),4)
            np.testing.assert_allclose((side-centre)@normal,0.,atol=1e-7)
            np.testing.assert_allclose(np.unique(side,axis=0),np.unique(np.vstack((rim,centre)),axis=0),atol=1e-7)
        v,idx=mirrors.mesh_vertices(mesh,repair.VERTEX_DTYPE)
        self.assertTrue(np.isfinite(v['pos']).all())
        np.testing.assert_allclose(np.linalg.norm(v['normal'],axis=1),1.,atol=1e-6)
        self.assertLess(idx.max(),len(v))
        p=v['pos'][idx].reshape(-1,3,3)
        self.assertTrue(np.all(np.linalg.norm(np.cross(p[:,1]-p[:,0],p[:,2]-p[:,0]),axis=1)>1e-10))
        painted=(v['pattern']&255)==0
        self.assertGreater(int((v['color'][painted]&255).max()),160)

    def test_left_glass_frames_the_opaque_flank_without_turning_the_housing(self):
        ck=cockpit()
        # A vertical rear shoulder and a pane beyond it. Only the shoulder sets the aim.
        corners=np.array([(.5,.8,2.4),(1.4,.8,2.4),(1.4,1.4,2.4),(.5,1.4,2.4)])
        flank=np.zeros((2,3),repair.VERTEX_DTYPE)
        flank['pos']=corners[[[0,1,2],[0,2,3]]]
        pane=flank.copy()
        pane['pos'][:,:,2]+=1.
        pane['pattern']=0x8000
        paint=(208,30,27)
        def build(body):
            mesh,report=mirrors.build_exterior_mirrors(c3,ck.car,body,ck.E,paint=paint)
            v,idx=mirrors.mesh_vertices(mesh,repair.VERTEX_DTYPE)
            return v,idx,report['exterior']
        baseline,original,old=build(np.vstack((door_faces(),pane)))
        v,idx,new=build(np.vstack((door_faces(),flank,pane)))
        self.assertEqual(new[1],old[1])
        np.testing.assert_array_equal(idx,original)
        kept=(v['pos'][:,0]<0)|((v['color']&255)>90)&((v['pattern']&255)!=c3.PATTERN_MIRROR)
        np.testing.assert_array_equal(v[kept],baseline[kept])
        left=new[0]
        centre,normal,right,target=[np.array(left[k]) for k in ('centre','normal','right','rear_target')]
        self.assertAlmostEqual(target[2],corners[0,2],places=6)
        self.assertLess(target[1],centre[1])
        self.assertGreater(target[1],centre[1]-(ck.E[1]-centre[1]))
        # The upper glass must still see above road level while the centre
        # and bottom look down the track. Use the actual reflected rays.
        top = np.array(left['up'])*left['half_size'][1]
        vertical = optics.reflect_direction(centre-ck.E+np.array([-top,top]),normal)
        self.assertLess(vertical[0,1],0.)
        self.assertGreater(vertical[1,1],0.)
        self.assertGreater(target[0],corners[:,0].max())
        np.testing.assert_allclose(c3.nrm(optics.reflect_direction(centre-ck.E,normal)),c3.nrm(target-centre))
        points=centre+np.array([-.9,0.,.6,.9])[:,None]*left['half_size'][0]*right
        rays=optics.reflect_direction(points-ck.E,normal)
        t,_=c3.ray_tris(points+.01*normal,rays,flank['pos'])
        np.testing.assert_array_equal(np.isfinite(t),[False,False,False,True])
        face=v['pos'][idx].reshape(-1,3,3)
        cross=np.cross(face[:,1]-face[:,0],face[:,2]-face[:,0])
        self.assertTrue(np.all((v['normal'][idx].reshape(-1,3,3)*cross[:,None,:]).sum(2)>0))

    def test_swept_noses_and_painted_stalks_meet_the_gaskets(self):
        def intersects(source,target):
            origins=source.reshape(-1,3)
            directions=np.roll(source,-1,axis=1).reshape(-1,3)-origins
            lower,upper=origins.min(0),origins.max(0)
            target=target[np.all((target.min(1)<=upper)&(target.max(1)>=lower),axis=1)]
            distances,_=c3.ray_tris(origins,directions,target)
            return np.any(distances<1.)

        ck=cockpit()
        paint=np.array((202.,52.,39.))
        mesh,report=mirrors.build_exterior_mirrors(c3,ck.car,door_faces(),ck.E,paint=paint)
        positions,colours=np.array(mesh.P),np.array(mesh.C)
        faces=np.array(mesh.T)
        for item in report['exterior']:
            centre=np.array(item['centre'])
            mount,axis=np.array(item['mount']),np.array(item['mount_normal'])
            same_side=positions[:,0]*centre[0]>0
            width,height=item['half_size']
            def surface(colour,near_mount=False):
                selected=same_side & np.all(colours==colour,axis=1)
                if near_mount:
                    selected &= np.linalg.norm(positions-mount,axis=1)<width
                return positions[faces[selected[faces].all(axis=1)]]
            shell=surface(paint)
            stalk=surface(paint*.94)
            gasket=surface((18,21,24),near_mount=True)
            self.assertTrue(intersects(gasket,door_faces()['pos']))
            self.assertTrue(intersects(stalk,gasket))
            self.assertTrue(intersects(stalk,shell))
            shell=shell.reshape(-1,3)
            nose=shell[np.argmin((shell-centre)@item['normal'])]
            self.assertLess((nose-centre)@item['normal'],-width)
            self.assertLess(abs(nose[0]),abs(centre[0]))
            self.assertGreater(((stalk-mount)@axis).min(),0.)
            self.assertGreater(np.ptp(shell@item['up']),2*height)

    def test_painted_pods_and_stalks_follow_the_side_panel_texture(self):
        ck=cockpit()
        car=ck.car
        car.T=door_faces()['pos'].astype(float)
        car.glass=np.zeros(4,bool)
        car.decal=np.zeros(4,bool)
        car.Nf=np.array([(-1,0,0),(-1,0,0),(1,0,0),(1,0,0)])
        car.pattern=np.array([5,5,5,5|(7<<29)],np.uint32)
        car.area=np.array([.1,.4,.2,.9])
        car.tri_v=np.arange(12).reshape(4,3)
        car.v=np.zeros(12,c3.VERTEX)
        car.v['tb']=np.repeat([16,32,48,64],3)
        car.v['ts']=7|(3<<16)
        car.v['uv']=(66.,127.)
        car.texel_colour=lambda i:np.array((180.,44.,28.))
        mesh,_=mirrors.build_exterior_mirrors(c3,car,door_faces(),ck.E)
        v,idx=mirrors.mesh_vertices(mesh,repair.VERTEX_DTYPE)
        paint=(v['pattern']&255)==c3.PATTERN_ATLAS
        self.assertTrue(np.all(v['pattern']>>29==6))
        self.assertTrue(np.all(v['tex_base'][paint]==32))
        self.assertTrue(np.all(v['tex_size'][paint]==(7|(3<<16))))
        self.assertTrue(np.all(v['uv'][paint]==(80.,96.)))
        self.assertTrue(np.all(v['tex_base'][~paint]==0))
        # Every painted triangle belongs to a single remappable material.
        self.assertTrue(np.all(np.ptp(paint[idx].astype(int).reshape(-1,3),axis=1)==0))
        for sign in (-1,1):
            x=sign*v['pos'][:,0]
            self.assertTrue(np.any(paint & (x>1.5)))
            self.assertTrue(np.any(paint & (x>1.2) & (x<1.25)))

    def test_wrong_car_or_glass_attachment_is_rejected(self):
        ck=cockpit();ck.car.model=2
        with self.assertRaises(ValueError):mirrors.build_exterior_mirrors(c3,ck.car,door_faces(),ck.E,paint=(230,18,18))
        ck=cockpit();ck.car.source_pivots=None
        with self.assertRaises(ValueError):mirrors.build_exterior_mirrors(c3,ck.car,door_faces(),ck.E,paint=(230,18,18))
        faces=door_faces();faces['pattern']=0x8005
        with self.assertRaises(ValueError):mirrors.body_mount(c3,faces,1,-1.3)

    def test_thin_interior_fit_reports_coverage_honestly(self):
        ck=cockpit()
        with mock.patch.object(c3,'roof_above',return_value=1.33):
            mesh,report=mirrors.build_interior_mirror(c3,ck.car,ck.E)
        self.assertEqual(report['half_size'],[.110,.020])
        self.assertLess(report['aperture_area_coverage'],1.)
        self.assertFalse(report['full_aperture_coverage'])
        self.assertIn('optical aperture only',report['coverage_scope'])
        self.assertEqual(sum((p&255)==8 for p in mesh.PAT),4)

    def test_interior_mirror_stays_on_the_centreline_when_the_seat_moves(self):
        ck=cockpit()
        def slope(car,x,z):
            return 1.33+.25*(z+.42)
        with mock.patch.object(c3,'roof_above',side_effect=slope):
            for lateral in (-.48,.55):
                eye=ck.E.copy()
                eye[0]=lateral
                mesh,report=mirrors.build_interior_mirror(c3,ck.car,eye)
                x,y,z=report['mount']
                self.assertAlmostEqual(x,0.)
                # Include the cap in the clearance check. The ring alone can
                # sit below the glass while the end of the stalk protrudes.
                self.assertAlmostEqual(y,slope(ck.car,x,z)-(.35*.009+.0003))
                clearance = min(slope(ck.car, px, pz) - py for px, py, pz in mesh.P)
                self.assertGreater(clearance, 0.)
                self.assertLess(clearance, .001)
                glass=np.asarray(mesh.P)[np.asarray(mesh.PAT)==c3.PATTERN_MIRROR]
                self.assertAlmostEqual(glass[:,0].mean(),0.)
                self.assertGreater(report['normal'][0]*lateral,0.)

    def test_interior_mirror_shows_distant_traffic_above_a_sliver_of_deck(self):
        ck=cockpit()
        # A shallow, high rear window with a level engine cover at its sill.
        rear=ck.car.T[:2]
        rear[:,:,1]=np.where(rear[:,:,1]>1.1,1.38,1.19)
        with mock.patch.object(c3,'roof_above',return_value=1.29):
            _,report=mirrors.build_interior_mirror(c3,ck.car,ck.E)
        centre=np.asarray(report['centre'])
        normal=np.asarray(report['normal'])
        targets=np.array([[0.,1.19,1.],[0.,1.10,50.]])
        points=optics.project_to_mirror(ck.E,centre,normal,targets)
        width,height=report['half_size']
        self.assertTrue(np.all(np.abs((points-centre)@report['right'])<width))
        sill,traffic=.5+((points-centre)@report['up'])/(2*height)
        self.assertTrue(0.<sill<.10)
        self.assertTrue(.25<traffic<.75)
        measured=optics.evaluate_aperture(ck.E,centre,normal,report['aperture_vertices'],report['half_size'])
        self.assertAlmostEqual(report['aperture_area_coverage'],measured['metrics']['aperture_area_coverage'])

    def test_interior_housing_clears_the_road_through_head_travel(self):
        ck=cockpit()
        roof=ck.E[1]+.120
        with mock.patch.object(c3,'roof_above',return_value=roof):
            mesh,report=mirrors.build_interior_mirror(c3,ck.car,ck.E)
        vertices=np.asarray(mesh.P,dtype=np.float32)
        # Include the bezel and support. Keep the whole assembly visible at
        # rest in widescreen and the near edge of the glass in narrower views.
        pitch=ck.pitch
        forward=np.array((0.,-np.sin(pitch),-np.cos(pitch)))
        up=np.array((0.,np.cos(pitch),-np.sin(pitch)))
        half_height=np.tan(np.radians(58)/2)
        for offset in product((-.04,0.,.04),(-.02,0.,.02),(-.035,0.,.035)):
            rays=vertices-(ck.E+offset)
            depth=rays@forward
            self.assertTrue(np.all(depth>0))
            self.assertTrue(np.all(rays[:,1] > -rays[:,2]*np.tan(np.radians(1.5))))
            if offset==(0.,0.,0.):
                self.assertTrue(np.all(np.abs(rays[:,0]) < depth*half_height*16/9))
            centre=np.asarray(report['centre'])-(ck.E+offset)
            self.assertLess(abs(centre[0]),(centre@forward)*half_height*16/9)
            glass=np.asarray(report['corners'])-(ck.E+offset)
            self.assertTrue(np.any(np.abs(glass[:,0]) < (glass@forward)*half_height*4/3))
            self.assertTrue(np.all(np.abs(rays@up) < depth*half_height))
        # The tip of the stalk meets the synthetic mounting surface.
        self.assertAlmostEqual(vertices[:,1].max(),roof,delta=.0005)
        self.assertLess(vertices[:,1].max(),roof)

    def test_generated_mirrors_commit_only_the_candidate_and_refuse_a_second_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            content=root/'content'
            content.mkdir()
            source=content/'TEST.scrm'
            fixture(source,centred=True)
            repair.repair(source,pivots=PIVOTS,windows=NO_WINDOWS)
            write_eye(content/'TEST_cockpit.bin')
            before=source.read_bytes()
            ck=cockpit()
            result=mirrors.build_exterior_mirrors(c3,ck.car,door_faces(),ck.E,paint=(230,18,18))
            with mock.patch.object(repair,'source_pivots',return_value=PIVOTS), \
                    mock.patch.object(upgrade,'build_exterior_mirrors',return_value=result):
                with self.assertRaisesRegex(ValueError,'completed HD pair'):
                    upgrade.finish_generated(content,'TEST',root)
                (content/'TEST_hd.bin').write_bytes(b'synthetic table')
                (content/'TEST_hd.png').write_bytes(b'synthetic image')
                unchanged={p.name:p.read_bytes() for p in content.iterdir() if p!=source}
                with mock.patch.object(upgrade,'add_mirrors',side_effect=ValueError('bad candidate')):
                    with self.assertRaisesRegex(ValueError,'bad candidate'):
                        upgrade.finish_generated(content,'TEST',root)
                self.assertEqual(source.read_bytes(),before)
                upgrade.finish_generated(content,'TEST',root)
                self.assertEqual(read_mesh(source)[0][0][8],repair.MIRROR_REVISION)
                installed=source.read_bytes()
                with self.assertRaisesRegex(ValueError,'pre-mirror export'):
                    upgrade.finish_generated(content,'TEST',root)
                self.assertEqual(source.read_bytes(),installed)
                self.assertEqual(unchanged,{p.name:p.read_bytes() for p in content.iterdir() if p!=source})
                self.assertEqual(list(root.iterdir()),[content])

    def test_binary_upgrade_preserves_buffers_payload_and_unrelated_parts(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);source=root/'source.scrm';target=root/'candidate.scrm';cp=root/'cockpit.bin'
            # Keep the invented tyre centred so all four hub identity checks survive the repair.
            fixture(source,centred=True)
            repair.repair(source,pivots=PIVOTS,windows=NO_WINDOWS)
            write_eye(cp)
            before=source.read_bytes();old_parts,old_v,old_i,old_tail=read_mesh(source)
            ck=cockpit();mesh,report=mirrors.build_exterior_mirrors(c3,ck.car,door_faces(),ck.E,paint=(230,18,18))
            with self.assertRaisesRegex(ValueError,'Not the Screamer 1995 Shadow'):
                upgrade.add_mirrors(source,target,cp,RALLY_PIVOTS)
            self.assertFalse(target.exists())
            with mock.patch.object(upgrade,'build_exterior_mirrors',return_value=(mesh,report)):
                result=upgrade.add_mirrors(source,target,cp,PIVOTS)
            self.assertEqual(result['status'],'created')
            self.assertEqual(source.read_bytes(),before)
            parts,v,idx,tail=read_mesh(target)
            self.assertEqual(parts[0][8],repair.MIRROR_REVISION)
            self.assertEqual(parts[1:],old_parts[1:])
            np.testing.assert_array_equal(v[:len(old_v)],old_v)
            np.testing.assert_array_equal(idx[:len(old_i)],old_i)
            self.assertEqual(tail,old_tail)
            added=v[len(old_v):]
            self.assertTrue(np.all(added['pattern']>>29==6))
            self.assertFalse(repair.repair(target,pivots=PIVOTS,windows=NO_WINDOWS))
            self.assertEqual(upgrade.add_mirrors(target,root/'unused.scrm',cp,PIVOTS)['status'],'already-present')
            self.assertFalse((root/'unused.scrm').exists())

    def test_zero_geometry_cockpit_metadata_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'empty.bin'
            path.write_bytes(struct.pack('<4s6I',b'SCKP',2,1,0,0,0,0)+bytes(256))
            with self.assertRaises(ValueError):upgrade.cockpit_eye(path)


if __name__=='__main__':unittest.main()
