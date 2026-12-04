"""Deterministic quaternion FK and two-bone planted-contact IK for authored rigs.
Y-up, metres; no learned motion, simulation or automatic ground discovery.
"""
import numpy as np

EPS = 1e-8


def unit(v):
    v = np.asarray(v, dtype=np.float64)
    n = np.linalg.norm(v)
    if not np.isfinite(n) or n < EPS:
        raise ValueError('Degenerate motion direction')
    return v / n


def mul(a, b):
    x, y, z, w = a; u, v, s, t = b
    return np.array([w*u+x*t+y*s-z*v, w*v-x*s+y*t+z*u,
                     w*s+x*v-y*u+z*t, w*t-x*u-y*v-z*s])


def inverse(q):
    return q * np.array([-1., -1., -1., 1.])


def rotate(q, v):
    u = q[:3]; a = np.cross(u, v)
    return v + 2*(q[3]*a + np.cross(u, a))


def between(a, b):
    a, b = unit(a), unit(b); d = np.clip(a @ b, -1, 1)
    if d < -1+EPS:
        axis = np.eye(3)[np.argmin(np.abs(a))]
        return np.r_[unit(np.cross(a, axis)), 0.]
    return unit(np.r_[np.cross(a, b), 1+d])


def world_pose(q, rest, parents):
    q = np.asarray(q, dtype=np.float64); rest = np.asarray(rest, dtype=np.float64)
    n = len(parents)
    if q.shape != (n,4) or rest.shape != (n,3) or not np.isfinite(q).all() or not np.isfinite(rest).all():
        raise ValueError('Invalid rig pose')
    if any(type(p) is not int or not -1 <= p < i for i,p in enumerate(parents)) or np.max(np.abs(np.linalg.norm(q,axis=1)-1)) > 1e-4:
        raise ValueError('Invalid rig hierarchy or quaternion')
    w = np.empty_like(q); p = np.empty_like(rest)
    for i, parent in enumerate(parents):
        if parent < 0: w[i], p[i] = q[i], rest[i]
        else:
            w[i] = unit(mul(w[parent],q[i]))
            p[i] = p[parent] + rotate(w[parent], rest[i]-rest[parent])
    return w, p


def two_bone(hip, target, pole, upper, lower):
    """Closest feasible endpoint, explicit reach error, stable bend-plane fallback."""
    hip, target, pole = map(lambda v: np.asarray(v,dtype=np.float64), (hip,target,pole))
    if any(v.shape!=(3,) or not np.isfinite(v).all() for v in (hip,target,pole)) or not all(np.isfinite(x) and x>EPS for x in (upper,lower)):
        raise ValueError('Invalid IK chain')
    delta=target-hip; distance=float(np.linalg.norm(delta))
    axis=delta/distance if distance>EPS else unit(pole)
    reach=float(np.clip(distance,abs(upper-lower)+EPS,upper+lower-EPS))
    along=(upper*upper+reach*reach-lower*lower)/(2*reach)
    bend=pole-axis*(pole@axis)
    if np.linalg.norm(bend)<EPS:
        alt=np.eye(3)[np.argmin(np.abs(axis))];bend=alt-axis*(alt@axis)
    knee=hip+axis*along+unit(bend)*np.sqrt(max(0.,upper*upper-along*along))
    end=hip+axis*reach
    return knee,end,float(np.linalg.norm(end-target))


def plant_feet(q, rest, parents, contacts):
    """Contacts are (thigh,knee,ankle,target,pole,world_ankle_quaternion).
    Preserve non-leg channels; do not pretend unreachable contacts are exact.
    """
    q=np.asarray(q,dtype=np.float64).copy();rest=np.asarray(rest,dtype=np.float64)
    world, positions=world_pose(q,rest,parents);errors=[];used=set()
    for h,k,a,target,pole,orientation in contacts:
        if not all(type(i) is int and 0<=i<len(parents) for i in (h,k,a)) or parents[k]!=h or parents[a]!=k or parents[h]<0 or used.intersection((h,k,a)):
            raise ValueError('Invalid or overlapping contact chain')
        used.update((h,k,a));orientation=unit(orientation)
        if orientation.shape!=(4,):raise ValueError('Invalid ankle orientation')
        up=rest[k]-rest[h];low=rest[a]-rest[k]
        knee,end,_=two_bone(positions[h],target,pole,np.linalg.norm(up),np.linalg.norm(low))
        desired=mul(between(rotate(world[h],up),knee-positions[h]),world[h])
        q[h]=unit(mul(inverse(world[parents[h]]),desired))
        world,positions=world_pose(q,rest,parents)
        desired=mul(between(rotate(world[k],low),end-positions[k]),world[k])
        q[k]=unit(mul(inverse(world[h]),desired))
        q[a]=unit(mul(inverse(desired),orientation))
        world,positions=world_pose(q,rest,parents)
        errors.append(float(np.linalg.norm(positions[a]-target)))
    return q.astype(np.float32),errors
