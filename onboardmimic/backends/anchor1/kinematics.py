"""Transition-only FK from the same hash-verified Anchor body tree."""
from pathlib import Path
import xml.etree.ElementTree as ET
import numpy as np
from scipy.spatial.transform import Rotation
from .resources import config, MODEL

POINTS = ('pelvis','left_wrist_yaw_link','right_wrist_yaw_link','left_ankle_roll_link','right_ankle_roll_link')


def rotation(wxyz):
    return Rotation.from_quat(np.asarray(wxyz)[..., [1,2,3,0]])


def wxyz(value):
    return value.as_quat()[..., [3,0,1,2]]


class Kinematics:
    def __init__(self):
        root=ET.parse(Path(config()['root'])/'policy'/MODEL/'g1_29dof_validated_v1.xml').getroot()
        self.nodes=[]
        def visit(body,parent):
            joint=body.find('joint');index=len(self.nodes)
            self.nodes.append((body.attrib['name'],parent,
                np.fromstring(body.get('pos','0 0 0'),sep=' '),rotation(np.fromstring(body.get('quat','1 0 0 0'),sep=' ')),
                np.fromstring(joint.get('axis','0 0 0'),sep=' ')))
            for child in body.findall('body'):visit(child,index)
        visit(root.find('worldbody/body'),-1)
        if len(self.nodes)!=30:raise ValueError('Anchor FK body count mismatch')
        self.indices=[next(i for i,n in enumerate(self.nodes) if n[0]==name) for name in POINTS]
        joints = self.nodes[1:]
        self.axes = np.stack([node[4] for node in joints])
        self.rest = Rotation.from_quat([node[3].as_quat() for node in joints])
        self.parents = [node[1] for node in joints]
        self.offsets = np.stack([node[2] for node in joints])
        # Each point sums only the world-frame offsets along its path to the pelvis.
        self.paths = np.zeros((len(self.indices), len(joints)))
        for path, index in zip(self.paths, self.indices):
            while index:
                path[index-1] = 1.
                index = self.parents[index-1]

    def __call__(self,state):
        q=np.asarray(state['q'])
        if q.shape!=(29,) or not np.isfinite(q).all():raise ValueError('Invalid measured joints for FK')
        # Batch the independent joint rotations before traversing the body tree.
        local = self.rest * Rotation.from_rotvec(self.axes * q[:, None])
        # Only the quaternion products depend on the previous link. Keep their
        # signs through composition, then rotate all link offsets in one call.
        world = [rotation(state['quaternion']).as_quat().tolist()]
        for parent, (x,y,z,w) in zip(self.parents, local.as_quat().tolist()):
            a,b,c,d = world[parent]
            world.append((d*x+a*w+b*z-c*y, d*y+b*w+c*x-a*z,
                          d*z+c*w+a*y-b*x, d*w-a*x-b*y-c*z))
        world = np.asarray(world)
        links = Rotation.from_quat(world[self.parents]).apply(self.offsets)
        return self.paths @ links, wxyz(Rotation.from_quat(world[self.indices]))


def entry_reference(state, target_positions, target_orientations, fk):
    positions,orientations=fk(state)
    yaw=lambda q: np.arctan2(2*(q[0]*q[3]+q[1]*q[2]),1-2*(q[2]**2+q[3]**2))
    align=Rotation.from_euler('z',yaw(target_orientations[0,0])-yaw(state['quaternion']))
    p=align.apply(positions)+target_positions[0,0]
    q=wxyz(align*rotation(orientations))
    return np.repeat(p[None],5,axis=0),np.repeat(q[None],5,axis=0)


def blend(first, target, weight):
    p0,q0=first;p1,q1=target
    q1=np.where(np.sum(q0*q1,axis=-1,keepdims=True)<0,-q1,q1)
    q=q0*(1-weight)+q1*weight
    q/=np.linalg.norm(q,axis=-1,keepdims=True)
    return p0*(1-weight)+p1*weight,q
