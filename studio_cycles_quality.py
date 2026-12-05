"""Capability-aware Cycles sampling; embedded in the fixed Blender script."""
QUALITY_SCRIPT = """def configure_quality(scene):
    cycles=scene.cycles
    cycles.samples=min(96,max(16,cycles.samples))
    cycles.use_adaptive_sampling=True
    cycles.adaptive_threshold=.035
    cycles.adaptive_min_samples=8
    cycles.use_denoising=True
    try:
        cycles.denoiser='OPENIMAGEDENOISE'
    except (TypeError, ValueError, AttributeError):
        # Some distribution builds omit OIDN entirely (empty runtime enum).
        # Explicitly report the missing capability, rather than crash or
        # silently claim denoising. Preserve the bounded production sampler.
        cycles.use_denoising=False
        mode='unavailable'
    else:
        mode='oidn-cpu'
        if hasattr(cycles,'denoising_use_gpu'):cycles.denoising_use_gpu=False
        if hasattr(cycles,'denoising_input_passes'):cycles.denoising_input_passes='RGB_ALBEDO_NORMAL'
    for layer in scene.view_layers:
        if hasattr(layer,'cycles') and hasattr(layer.cycles,'use_denoising'):
            layer.cycles.use_denoising=cycles.use_denoising
    return {'denoiser':mode,'samples':cycles.samples,'adaptive_threshold':cycles.adaptive_threshold}
"""
