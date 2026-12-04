"""Append both physical Shadow exterior mirrors to a separate local SCRM candidate."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
import numpy as np
import cockpit3d as c3
import repair_shadow as repair
from shadow_mirrors import build_exterior_mirrors, mesh_vertices

MIRROR_REVISION=-6.0


def digest(path):
    with Path(path).open('rb') as source:return hashlib.file_digest(source,'sha256').hexdigest()


def cockpit_eye(path):
    data=Path(path).read_bytes()
    if len(data)<284 or data[:4]!=b'SCKP':raise ValueError('Missing valid cockpit model metadata')
    version,models,parts,vertices,indices,rows=struct.unpack_from('<6I',data,4)
    expected=28+models*256+parts*96+vertices*48+indices*4+rows*1024
    if version not in (1,2) or not 1<=models<=64 or not 1<=parts<=4096 or vertices<3 or indices<3 or len(data)!=expected:
        raise ValueError('Unsupported or incomplete cockpit metadata')
    eye=np.array(struct.unpack_from('<3f',data,28),float)
    if not np.isfinite(eye).all() or not (.2<eye[0]<.9 and .8<eye[1]<1.4 and -.2<eye[2]<1.):
        raise ValueError('Cockpit eye does not fit the selected Shadow')
    return eye


def add_mirrors(source,destination,cockpit,pivots):
    """PIVOTS identify the Shadow: the wheel pivots of its model in the user's files (repair_shadow.source_pivots)."""
    source,destination=Path(source),Path(destination)
    if source.resolve()==destination.resolve():raise ValueError('Use a separate candidate output')
    data=source.read_bytes();before=hashlib.sha256(data).hexdigest()
    if len(data)<60:raise ValueError('Truncated SCRM')
    magic,version,nv,ni,count,aw,ah,_=repair.HEADER.unpack_from(data)
    if magic!=b'SCRM' or version not in (4,5):raise ValueError('Expected SCRM v4/v5')
    parts=[list(repair.PART.unpack_from(data,60+i*64)) for i in range(count)]
    target=next((i for i,p in enumerate(parts) if p[0].split(b'\0')[0]==b'auto00' and p[3]==1),None)
    if target is None or not repair.is_shadow(parts,parts[target],pivots):raise ValueError('Not the Screamer 1995 Shadow')
    body=parts[target]
    vo=60+count*64;io=vo+nv*48;payload=io+ni*4
    if payload+aw*ah*4>len(data):raise ValueError('Truncated SCRM buffers/atlas')
    vertices=np.frombuffer(data,repair.VERTEX_DTYPE,nv,vo)
    indices=np.frombuffer(data,'<u4',ni,io)
    body_indices=indices[body[1]:body[1]+body[2]]
    faces=vertices[body_indices].reshape(-1,3)
    mirrors=(faces['pattern'][:,0]&255)==8
    if body[8]==MIRROR_REVISION:
        sides=np.sign(faces['pos'][mirrors,:,0].mean(1))
        if not (np.any(sides>0) and np.any(sides<0)):raise ValueError('Mirror revision lacks both mirrors')
        return {'status':'already-present','source':str(source),'source_sha256':before}
    if body[8]!=-5.:raise ValueError('Start from the accepted revision-5 body/glazing candidate')
    if mirrors.any():raise ValueError('Existing mirror surfaces need inspection before adding duplicates')
    if destination.exists():raise FileExistsError('Refusing to overwrite an existing candidate')
    sidecars=[source.with_name(source.stem+s) for s in ('_hd.bin','_hd.png')]
    if any(p.exists() for p in sidecars) and not all(p.exists() for p in sidecars):raise ValueError('Incomplete HD pair')
    for suffix in ('_hd.bin','_hd.png'):
        if destination.with_name(destination.stem+suffix).exists():raise FileExistsError('Candidate sidecar already exists')
    eye=cockpit_eye(cockpit)
    car=c3.Car(c3.read_scrm(source),0,pivots)
    mesh,report=build_exterior_mirrors(c3,car,faces,eye)
    added_v,added_i=mesh_vertices(mesh,repair.VERTEX_DTYPE)
    if not np.isfinite(added_v['pos']).all() or not np.isfinite(added_v['normal']).all():raise ValueError('Nonfinite mirror geometry')
    if np.any(np.linalg.norm(added_v['normal'],axis=1)<.999):raise ValueError('Invalid mirror normals')
    if np.any((added_v['pattern']>>29)!=6):raise ValueError('Mirror accessory classification is incomplete')
    combined=np.r_[body_indices,added_i+nv].astype('<u4')
    header=bytearray(data[:vo])
    struct.pack_into('<2I',header,8,nv+len(added_v),ni+len(combined))
    struct.pack_into('<2I',header,60+target*64+32,ni,len(combined))
    struct.pack_into('<f',header,60+target*64+60,MIRROR_REVISION)
    destination.parent.mkdir(parents=True,exist_ok=True)
    staged=[]
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent,prefix=destination.name+'.',suffix='.tmp',delete=False) as out:
            temporary=Path(out.name);staged.append((temporary,destination))
            out.write(header);out.write(data[vo:io]);added_v.tofile(out)
            out.write(data[io:payload]);combined.tofile(out);out.write(data[payload:])
        written=temporary.read_bytes();new_io=vo+(nv+len(added_v))*48;new_payload=new_io+(ni+len(combined))*4
        assert written[vo:vo+nv*48]==data[vo:io]
        assert written[new_io:new_io+ni*4]==data[io:payload]
        assert written[new_payload:]==data[payload:]
        allowed=set(range(8,16))|set(range(60+target*64+32,60+target*64+40))|set(range(60+target*64+60,60+target*64+64))
        assert all(a==b for i,(a,b) in enumerate(zip(header,data[:vo])) if i not in allowed)
        for original in sidecars:
            if not original.exists():continue
            suffix='_hd.bin' if original.suffix=='.bin' else '_hd.png'
            output=destination.with_name(destination.stem+suffix)
            with tempfile.NamedTemporaryFile(dir=destination.parent,prefix=output.name+'.',suffix='.tmp',delete=False) as temp:
                temp_path=Path(temp.name)
            staged.append((temp_path,output));shutil.copy2(original,temp_path)
            if digest(original)!=digest(temp_path):raise OSError('HD copy verification failed')
        if digest(source)!=before:raise RuntimeError('Source asset changed; nothing installed')
        repair.install_files(staged)
    finally:
        for temporary,_ in staged:temporary.unlink(missing_ok=True)
    old_bounds=[faces['pos'].min((0,1)).tolist(),faces['pos'].max((0,1)).tolist()]
    new_bounds=[np.minimum(old_bounds[0],added_v['pos'].min(0)).tolist(),np.maximum(old_bounds[1],added_v['pos'].max(0)).tolist()]
    report.update(status='created',source=str(source),output=str(destination),source_sha256=before,
                  output_sha256=digest(destination),repair_revision=MIRROR_REVISION,
                  old_buffers_other_parts_and_trailing_payload_unchanged=True,body_bounds_before=old_bounds,
                  body_bounds_after=new_bounds,added_vertices=len(added_v),added_triangles=len(added_i)//3,
                  styling='body-coloured rounded angular pods and flattened pedestals, referenced to early-1990s mid-engined supercar mirrors',
                  design_status='prototype exterior shape; S1-064 redesign and owner visual acceptance are pending',
                  runtime_requirement='exterior accessory tag 6 must be excluded from rigid-chassis bounds and inferred mass; mirror material 8 must not receive paint clearcoat',
                  collision_scope='visual accessories excluded from the rigid chassis; no separate mirror breakaway physics is implemented')
    destination.with_suffix('.mirrors.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path);parser.add_argument('--out',required=True,type=Path)
    parser.add_argument('--cockpit',required=True,type=Path)
    parser.add_argument('--extract',required=True,type=Path,help="the extraction of the user's archives the track was made from")
    parser.add_argument('--track',required=True,help='the track (MAPn): its graphics archive holds the Shadow')
    args=parser.parse_args()
    pivots=repair.source_pivots(args.extract,args.track)
    print(json.dumps(add_mirrors(args.source,args.out,args.cockpit,pivots),indent=2))

if __name__=='__main__':main()
