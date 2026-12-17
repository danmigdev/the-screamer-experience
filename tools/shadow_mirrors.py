"""Physical mirror assemblies and the identity-guarded Screamer 1995 Shadow adapter."""
import numpy as np

MATTE = 7 << 29
EXTERIOR_MIRROR = 6 << 29  # Body paint, but not a surface to duplicate as cabin lining.


def closed_housing(c3, mesh, centre, half, colour, rotation, nu=32, nv=12):
    start=len(mesh.P);first_triangle=len(mesh.T)
    c3.superellipsoid(mesh,centre,half,colour,rotation,.25,.25,nu,nv)
    # cos(pi/2) is not exactly zero; fractional powers otherwise leave tiny pole rings.
    for row,sign in ((0,-1),(nv,1)):
        pole=np.asarray(centre)+np.array((0.,sign*half[1],0.))@rotation
        for i in range(nu):
            mesh.P[start+row*nu+i]=pole.copy()
            mesh.N[start+row*nu+i]=rotation[1]*sign
    mesh.T[first_triangle:]=[face for face in mesh.T[first_triangle:]
        if np.linalg.norm(np.cross(mesh.P[face[1]]-mesh.P[face[0]],mesh.P[face[2]]-mesh.P[face[0]]))>1e-12]


def mirror_assembly(c3, centre, normal, half_size, colour, *, body_material=False,
                    housing_margin=(.025,.023), depth=.039, setback=.040, bezel=.012):
    """Closed painted housing, dark bezel and an actual reflective plane."""
    centre=np.asarray(centre,float);normal=c3.nrm(normal)
    width,height=map(float,half_size)
    if not np.isfinite(centre).all() or min(width,height)<=0:
        raise ValueError('Invalid mirror dimensions or position')
    mesh=c3.Mesh();rotation=c3.frame_from(-normal,(0,1,0))
    right,up=rotation[:2]
    closed_housing(c3,mesh,centre-normal*setback,(width+housing_margin[0],height+housing_margin[1],depth),colour,rotation)
    outer=[centre+right*x*(width+bezel)+up*y*(height+bezel)+normal*.003
           for x,y in ((-1,-1),(1,-1),(1,1),(-1,1))]
    inner=[centre+right*x*width+up*y*height+normal*.003
           for x,y in ((-1,-1),(1,-1),(1,1),(-1,1))]
    outer_back=[p-normal*.017 for p in outer]
    inner_back=[p-normal*.009 for p in inner]
    def face(points,out):
        ids=[mesh.vert(p,out,(17,18,20),pat=MATTE if body_material else 0) for p in points]
        mesh.quad(*ids,out)
    for i,outward in enumerate((-up,right,up,-right)):
        j=(i+1)%4
        face((outer[i],outer[j],inner[j],inner[i]),normal)
        face((outer[i],outer_back[i],outer_back[j],outer[j]),outward)
        face((inner[i],inner[j],inner_back[j],inner_back[i]),-outward)
        face((outer_back[i],inner_back[i],inner_back[j],outer_back[j]),-normal)
    corners=[centre+right*x*width+up*y*height for x,y in ((-1,-1),(1,-1),(1,1),(-1,1))]
    pattern=c3.PATTERN_MIRROR | (MATTE if body_material else 0)
    ids=[mesh.vert(p,normal,(205,210,215),pat=pattern,bake=False) for p in corners]
    mesh.quad(*ids,normal)
    back=[p-normal*.006 for p in corners]
    face(tuple(reversed(back)),-normal)
    for i,outward in enumerate((-up,right,up,-right)):
        j=(i+1)%4
        face((corners[i],back[i],back[j],corners[j]),outward)
    return mesh,dict(centre=centre.tolist(),normal=normal.tolist(),half_size=[width,height],
                     right=right.tolist(),up=up.tolist(),corners=[p.tolist() for p in corners])


def body_mount(c3, triangles, side, mirror_z):
    """Find an opaque outward door/sail-panel anchor; never attach to glass."""
    triangles=np.asarray(triangles)
    positions=triangles['pos'].astype(float)
    opaque=(triangles['pattern'][:,0]&0x8000)==0
    points=positions[opaque]
    for z in (mirror_z-.12,mirror_z,mirror_z+.08):
        for y in (.96,.94,.92,.90,.88,.85,.82):
            origin=np.array((side*2.1,y,z));direction=np.array((-side,0.,0.))
            distance,face=c3.ray_tris(origin[None],direction[None],points)
            if not np.isfinite(distance[0]):continue
            point=origin+direction*distance[0]
            triangle=points[face[0]]
            normal=c3.nrm(np.cross(triangle[1]-triangle[0],triangle[2]-triangle[0]))
            if 1.10<side*point[0]<1.5 and side*normal[0]>.45:
                return point,normal
    raise ValueError('No verified opaque side-mirror attachment surface')


def exterior_paint(car):
    """Area-weighted exterior paint only; dark wheel liners are not the livery."""
    eligible=(~car.glass & ~car.decal & ((car.pattern>>29)!=7) & (car.area>1e-5)
              & (car.T[:,:,1].mean(1)>.55))
    selected=np.flatnonzero(eligible)
    if not len(selected):raise ValueError('No verified exterior paint samples')
    colours=np.array([car.texel_colour(int(i)) for i in selected])
    weights=car.area[selected]
    bins=(colours//32).astype(int)
    keys=bins[:,0]*64+bins[:,1]*8+bins[:,2]
    scores=np.bincount(keys,weights=weights,minlength=512)
    chosen=keys==scores.argmax()
    pigment=np.average(colours[chosen],axis=0,weights=weights[chosen])
    if np.ptp(pigment)<40:return pigment
    hue=pigment/max(np.linalg.norm(pigment),1e-8)
    direction=colours/np.maximum(np.linalg.norm(colours,axis=1),1e-8)[:,None]
    same_hue=(direction@hue)>.985
    values=colours[same_hue];area=weights[same_hue]
    brightness=values.max(1);order=np.argsort(brightness)
    cutoff=brightness[order[np.searchsorted(np.cumsum(area[order]),.80*area.sum())]]
    lit=brightness>=cutoff
    return np.average(values[lit],axis=0,weights=area[lit])


def build_exterior_mirrors(c3, car, triangles, eye, paint=None):
    from shadow_interior import is_shadow_car
    if not is_shadow_car(car):raise ValueError('Exterior adapter is only for the S1 Shadow')
    eye=np.asarray(eye,float)
    if paint is None:paint=exterior_paint(car)
    paint=np.asarray(paint,float)
    mesh=c3.Mesh();reports=[]
    for side in (1,-1):
        centre=np.array((side*1.50,1.03,-1.40))
        target=np.array((side*2.3,.85,6.0))
        normal=c3.nrm(c3.nrm(eye-centre)+c3.nrm(target-centre))
        mount,mount_normal=body_mount(c3,triangles,side,centre[2])
        base=c3.Mesh()
        closed_housing(c3,base,mount+mount_normal*.007,(.055,.035,.012),(20,21,23),
                       c3.frame_from(-mount_normal,(0,1,0)),16,8)
        base.PAT=[MATTE]*len(base.PAT)
        mesh.add(base)
        end=centre-normal*.055
        middle=mount*.45+end*.55
        c3.tube(mesh,[mount+mount_normal*.012,middle,end],[.020,.018,.024],paint*.75,
                sides=12,flat=1.6)
        housing,report=mirror_assembly(c3,centre,normal,(.14,.05),paint,body_material=True)
        mesh.add(housing)
        report.update(side='left' if side>0 else 'right',driver_side=bool(side*eye[0]>0),
                      rear_target=target.tolist(),mount=mount.tolist(),mount_normal=mount_normal.tolist())
        reports.append(report)
    mesh.PAT=[(p&0x1FFFFFFF)|EXTERIOR_MIRROR for p in mesh.PAT]
    return mesh,dict(exterior=reports,triangles=mesh.tris(),driver_eye=eye.tolist(),paint_colour=paint.tolist())


def build_interior_mirror(c3, car, eye):
    """Thin cabin mirror aimed through the rear window at following traffic."""
    from mirror_optics import select_rear_aperture, fit_aperture, evaluate_aperture, reflect_direction
    eye=np.asarray(eye,float)
    front=car.glass & (car.Nf[:,2]<-.15) & (np.abs(car.Nf[:,0])<.45)
    if not front.any():raise ValueError('No windscreen for the interior mirror mount')
    window=car.T[front].reshape(-1,3)
    header=window[window[:,1]>=window[:,1].max()-.012]
    # The car's centreline lies halfway between the wheel pivots. Mount
    # forward of the header so the offset driver can see the whole glass.
    x=0.0
    z=float(np.median(header[:,2])-.170)
    roof=float(c3.roof_above(car,x,z))
    mount_z=z-.018
    windscreen=float(c3.roof_above(car,x,mount_z))
    if not np.isfinite([roof,windscreen]).all():raise ValueError('Invalid mirror mounting surface')
    # A compact period housing clears the forward sightline under head motion.
    # Allow for the tilt of the housing below the sloping windscreen.
    half_size=(.110,.020)
    centre=np.array((x,roof-half_size[1]-.024,z))
    aperture=select_rear_aperture(car.T,car.glass,car.Nf)
    fitted=fit_aperture(eye,centre,aperture['vertices'],max_half_size=half_size)
    if not fitted['fit']['converged']:raise ValueError('Interior aperture fit did not converge')
    # Pitch the glass about its local horizontal axis. The balanced fit
    # looks above distant traffic. Leave just the lip of the engine cover
    # along the bottom of the reflection at the driver's resting eye.
    dip=np.radians(.95)
    normal=fitted['normal']*np.cos(dip)-fitted['up']*np.sin(dip)
    optics=evaluate_aperture(eye,centre,normal,aperture['vertices'],half_size)
    mesh,report=mirror_assembly(c3,centre,optics['normal'],half_size,(25,26,28),
                               housing_margin=(.010,.006),depth=.012,setback=.015,bezel=.005)
    # Seat the upper rim of the angled stalk against the windscreen.
    mount=np.array((x,windscreen-.003,mount_z))
    # Anchor the short stalk in the back of the case, clear of the glass.
    socket=centre-optics['normal']*.015+optics['up']*.020
    c3.tube(mesh,[mount,socket],[.009,.007],(24,25,27),sides=12)
    ray=reflect_direction(c3.nrm(centre-eye),optics['normal'])
    plane_point=aperture['vertices'][0];plane_normal=aperture['normal']
    distance=float((plane_point-centre)@plane_normal/(ray@plane_normal))
    report.update(mount=mount.tolist(),rear_target=(centre+ray*distance).tolist(),
                  aperture_vertices=aperture['vertices'].tolist(),
                  aperture_area_coverage=optics['metrics']['aperture_area_coverage'],
                  full_aperture_coverage=optics['metrics']['full_coverage'],
                  required_half_size=optics['required_half_size'].tolist(),
                  coverage_scope='optical aperture only; cabin/driver occlusion is checked separately',
                  decision='user selected thin period-compatible housing; do not claim full scene coverage')
    return mesh,report


def mesh_vertices(mesh, dtype):
    """Convert generated geometry without atlas references or edits to old buffers."""
    vertices=np.zeros(len(mesh.P),dtype=dtype)
    vertices['pos']=mesh.P
    normal_name='normal' if 'normal' in dtype.names else 'n'
    vertices[normal_name]=mesh.N
    vertices['uv']=mesh.UV
    light=np.array((0.,.85,-.5));light/=np.linalg.norm(light)
    for i,(colour,pattern) in enumerate(zip(mesh.C,mesh.PAT)):
        rgb=np.asarray(colour,float)
        if pattern&255!=8:
            rgb=rgb*(.72+.28*max(0.,float(np.asarray(mesh.N[i])@light)))
        r,g,b=np.rint(rgb).clip(0,255).astype(int)
        vertices['color'][i]=int(r)|(int(g)<<8)|(int(b)<<16)|0xFF000000
        vertices['pattern'][i]=pattern
    return vertices,np.asarray(mesh.T,dtype='<u4').reshape(-1)
