"""Authored deterministic Sentinel shots, native stage-v1 transport; not a mesh model."""
import math
import struct
import studio_stage_scene as stage
SHOTS=('approach','recognition','release')

def validate(s):
    if (not isinstance(s,dict) or set(s)!={'schema','template','fps','frames','shot'}
            or type(s['schema']) is not int or s['schema']!=4 or s['template']!='sentinel'
            or s['shot'] not in SHOTS or type(s['fps']) is not int or s['fps']!=30
            or type(s['frames']) is not int or not 30<=s['frames']<=180):
        raise ValueError('Invalid Sentinel shot: use a named 1–6 second 30fps shot')
    return s

def _object(name,x,y,z,size,color,rotation=0):
    return dict(name=name,shape='box',x=x,y=y,z=z,size=size,rotation=rotation,spin=0,color=color,metal=.7,rough=.4)

def values(s,frame):
    validate(s)
    if type(frame) is not int or not 0<=frame<s['frames']:raise ValueError('Frame outside Sentinel shot')
    p=frame/(s['frames']-1);e=p*p*(3-2*p)
    yaw,distance,target,pitch,head,orb_y,orb_x,light={
        'approach':(-24+16*e,6.8-2.4*e,1.50+.16*e,3+1*e,-12+10*e,.77+.20*e,.59,2.1+1.8*e),
        'recognition':(-8+17*e,3.15-.55*e,1.99+.06*e,2.,-2+7*e,.97+.23*e,.59,3.9+1.2*e),
        'release':(9+23*e,4.2+2.2*e,1.68+.12*e,4+9*e,5+8*e,1.20+1.22*e,.59+.22*e,5.1-1.8*e),
    }[s['shot']]
    t=4*(SHOTS.index(s['shot'])+p)
    scene=dict(schema=3,template='stage',fps=30,frames=s['frames'],stage=dict(version=1,duration=s['frames']/30,
        camera=dict(yaw=yaw,pitch=pitch,distance=distance,fov=39,orbit=0,tx=0,ty=target,tz=0),
        light=dict(azimuth=30,elevation=42,power=light,ambient=.35),
        objects=[_object('Sentinel',0,2.02+.018*math.sin(t*2),0,1,'#20252e',head),
                 _object('Signal',orb_x,orb_y,.80,.15+.018*math.sin(t*4),'#38ff50',((60*t+180)%360)-180),
                 _object('Left',-1.8,2.2,-1.8,.23,'#292b32'),_object('Right',1.8,2.2,-1.8,.23,'#292b32'),
                 _object('Far left',-2.6,2.2,-3.4,.30,'#242932'),_object('Far right',2.6,2.2,-3.4,.30,'#242932')]))
    return stage.time_values(scene,frame/30)

def payload(s):
    validate(s)
    return b''.join(struct.pack('=109f',*values(s,i)) for i in range(s['frames']))
