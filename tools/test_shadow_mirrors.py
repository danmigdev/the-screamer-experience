"""Asset-free mirror geometry, paint selection and SCRM preservation checks."""
from pathlib import Path
from collections import Counter
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
sys.path.insert(0,str(Path(__file__).resolve().parent))
import numpy as np
import cockpit3d as c3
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
        # Plate/bezel interfaces can share an edge; each surface must still close
        # with equally many opposite traversals at the exact exported precision.
        for (a,b),count in directed.items():
            self.assertEqual(count,directed[(b,a)])

    def test_paint_sampling_excludes_dark_inner_liners(self):
        car=SimpleNamespace(glass=np.zeros(3,bool),decal=np.zeros(3,bool),
            pattern=np.array([5,7<<29,5],np.uint32),area=np.array([2.,100.,.1]),
            T=np.ones((3,3,3)),texel_colour=lambda i:np.array([(230,18,18),(20,20,20),(240,240,240)][i]))
        np.testing.assert_array_equal(mirrors.exterior_paint(car),(230,18,18))

    def test_both_mirrors_have_real_reflectors_and_attached_mounts(self):
        ck=cockpit();mesh,report=mirrors.build_exterior_mirrors(c3,ck.car,door_faces(),ck.E,paint=(230,18,18))
        self.assertEqual(len(report['exterior']),2)
        self.assertEqual(sum(r['driver_side'] for r in report['exterior']),1)
        self.assertEqual(sum((p&255)==8 for p in mesh.PAT),8)
        self.assertTrue(all(p>>29==6 for p in mesh.PAT))
        for item in report['exterior']:
            centre=np.array(item['centre']);normal=np.array(item['normal']);mount=np.array(item['mount'])
            self.assertAlmostEqual(abs(mount[0]),1.2,places=6)
            self.assertGreater(abs(centre[0]),abs(mount[0]))
            incoming=c3.nrm(centre-ck.E)
            ray=incoming-2*(incoming@normal)*normal
            np.testing.assert_allclose(ray,c3.nrm(np.array(item['rear_target'])-centre),atol=1e-7)
        v,idx=mirrors.mesh_vertices(mesh,repair.VERTEX_DTYPE)
        self.assertTrue(np.isfinite(v['pos']).all())
        np.testing.assert_allclose(np.linalg.norm(v['normal'],axis=1),1.,atol=1e-6)
        self.assertLess(idx.max(),len(v))
        p=v['pos'][idx].reshape(-1,3,3)
        self.assertTrue(np.all(np.linalg.norm(np.cross(p[:,1]-p[:,0],p[:,2]-p[:,0]),axis=1)>1e-10))
        painted=(v['pattern']&255)==0
        self.assertGreater(int((v['color'][painted]&255).max()),160)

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
        self.assertEqual(report['half_size'],[.14,.028])
        self.assertLess(report['aperture_area_coverage'],1.)
        self.assertFalse(report['full_aperture_coverage'])
        self.assertIn('optical aperture only',report['coverage_scope'])
        self.assertEqual(sum((p&255)==8 for p in mesh.PAT),4)

    def test_binary_upgrade_preserves_buffers_payload_and_unrelated_parts(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);source=root/'source.scrm';target=root/'candidate.scrm';cp=root/'cockpit.bin'
            fixture(source)
            data=bytearray(source.read_bytes());struct.pack_into('<f',data,120,-5.);source.write_bytes(data)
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
            self.assertEqual(parts[0][8],-6.)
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
