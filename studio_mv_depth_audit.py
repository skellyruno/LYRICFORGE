"""Report model-scale changes separately from observed composition changes.
No filtering, warning suppression, or claim of physical depth accuracy.
"""
import math


def audit_participant_depth(levels, visibility, contact):
    if not 1 <= len(levels) <= 900 or len(visibility) != len(levels) or len(contact) != len(levels):
        raise ValueError('Invalid participant depth audit clock')
    for values in (levels, visibility, contact):
        if any(not math.isfinite(x) or not -1e-6 <= x <= 1+1e-6 for x in values):
            raise ValueError('Invalid participant depth audit measurement')
    warnings=[];max_depth=max_visible=max_contact=0.
    for i in range(1,len(levels)):
        d=abs(float(levels[i])-float(levels[i-1]));v=abs(float(visibility[i])-float(visibility[i-1]));c=abs(float(contact[i])-float(contact[i-1]))
        max_depth=max(max_depth,d);max_visible=max(max_visible,v);max_contact=max(max_contact,c)
        if d>.10:
            warnings.append(dict(frame=i,depth_step=d,visible_fraction_step=v,contact_support_step=c))
    return dict(frames=len(levels),max_depth_step=max_depth,depth_warning_frames=len(warnings),warnings=warnings,
                max_visibility_step=max_visible,max_contact_support_step=max_contact,
                scope='Relative inverse-depth warning and measured aggregate composition changes; not ground-truth occlusion or physical motion certification.')
