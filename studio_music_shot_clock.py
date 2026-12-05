"""Keep music-directed shot boundaries within the supported generation clock."""


def boundary(start,end,desired,anchors,lyrics):
    # A short whole section is allowed when there is no possible alternative.
    # Otherwise keep a valid 24–180 frame shot and avoid a tiny final fragment.
    if end-start<=24:return end
    upper=min(end,start+180)
    if 0<end-upper<24:upper=end-24
    target=min(upper,start+max(24,desired))
    if end-target<24 and end-start<=180:return end
    possible=[f for f in anchors if start+24<=f<=min(upper,end-24) and abs(f-target)<=12
              and not any(l['start']<f<l['end'] for l in lyrics)]
    if possible:return min(possible,key=lambda f:(abs(f-target),f))
    line=next((l for l in lyrics if l['start']<target<l['end']),None)
    if line and start+24<=line['end']<=upper and (line['end']==end or end-line['end']>=24):
        return line['end']
    return target
