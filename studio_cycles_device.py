"""Explicit Cycles backend selection. CPU is the compatibility default."""
BACKENDS={'CPU','CUDA','OPTIX','HIP','ONEAPI','METAL'}


def device_policy(fmt,value):
    value=value.strip().upper()
    if value not in BACKENDS:raise ValueError('Unsupported SKELL_BLENDER_DEVICE')
    return 'CPU' if fmt=='preview' else value


# The same function is used by the actual fixed Blender script and the
# independent host-side selection tests. No client-supplied code is executed.
DEVICE_SCRIPT='''def configure_gpu(prefs,backend):
    prefs.compute_device_type=backend
    prefs.get_devices()
    found=[]
    for device in prefs.devices:
        device.use=(device.type==backend)
        if device.use:found.append(device.name)
    if not found:raise RuntimeError('No matching Cycles GPU for '+backend)
    return found
'''
