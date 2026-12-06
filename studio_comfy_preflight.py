"""Read-only capability inspection for an operator-installed ComfyUI graph.
Metadata is not proof of loaded weights, available VRAM or successful inference.
"""
from urllib.parse import quote
import time


def inspect_graph(graph, get, *, deadline_seconds=12):
    classes={}
    for node in graph.values():
        name=node['class_type']
        if not isinstance(name,str) or not 1<=len(name)<=128 or name in ('.','..') or any(ord(c)<32 or c in '/\\' for c in name):
            raise ValueError('Invalid workflow node class')
        classes.setdefault(name,[]).append(node['inputs'])
    if len(classes)>64:raise ValueError('Too many distinct node classes for runtime inspection')
    deadline=time.monotonic()+deadline_seconds;issues=[];checked=0
    for name,instances in sorted(classes.items()):
        remaining=deadline-time.monotonic()
        if remaining<=0:return {'status':'unverified','classes_checked':checked,'issues':['Runtime inspection exceeded time budget']}
        try:metadata=get('/object_info/'+quote(name,safe=''),min(3.,remaining))
        except (OSError,ValueError,RuntimeError) as exc:
            return {'status':'unverified','classes_checked':checked,'issues':['Local node metadata unavailable; check ComfyUI and its API']}
        if not isinstance(metadata,dict):return {'status':'unverified','classes_checked':checked,'issues':['Invalid runtime metadata']}
        checked+=1;info=metadata.get(name)
        if not isinstance(info,dict):
            issues.append('Missing node class: '+name);continue
        fields=info.get('input',{})
        if not isinstance(fields,dict):continue
        specs={}
        for kind in ('required','optional'):
            if isinstance(fields.get(kind),dict):specs.update(fields[kind])
        for inputs in instances:
            for key,value in inputs.items():
                # Only check fixed string dropdown selections. Runtime-generated
                # references, links and dynamic/custom input types remain unverified.
                if not isinstance(value,str) or value.startswith('$SKELL_'):continue
                spec=specs.get(key)
                if not isinstance(spec,list) or not spec:continue
                choices=spec[0] if isinstance(spec[0],list) else spec[1].get('options') if spec[0]=='COMBO' and len(spec)>1 and isinstance(spec[1],dict) else None
                if isinstance(choices,list) and all(isinstance(v,str) for v in choices) and value not in choices:
                    issue='Unavailable fixed choice: '+name+' / '+str(key)[:80]
                    if issue not in issues:issues.append(issue)
    return {'status':'incompatible' if issues else 'compatible','classes_checked':checked,'issues':issues[:64]}
