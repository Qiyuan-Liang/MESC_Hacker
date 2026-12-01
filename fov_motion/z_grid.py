"""Plan uniform Z stacks on the actuator command grid before acquisition.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No driver access, physical zero change or travel-envelope expansion.
"""
import math


def next_step(step,plane_count,resolution,scale=.5):
    if not all(math.isfinite(v) and v>0 for v in (step,resolution)) or plane_count<3:
        raise ValueError('Invalid Z grid geometry')
    quantum=resolution*(2 if plane_count%2==0 else 1)
    units=step/quantum
    if abs(units-round(units))>1e-7 or units<1:
        raise ValueError(f'Z step {step:g} µm cannot include a centered {plane_count}-plane stack on the {resolution:g} µm actuator grid; use multiples of {quantum:g} µm.')
    if scale not in (.5,1.):raise ValueError('Z step may halve or stay unchanged')
    # Round down at half-grid ties, retaining a uniform representable stack.
    count=int(round(units))
    return max(1,count//2 if scale==.5 else count)*quantum


def plan_steps(step,plane_count,iterations,resolution=.1):
    next_step(step,plane_count,resolution,1.)
    steps=[float(step)]
    for _ in range(1,iterations):steps.append(next_step(steps[-1],plane_count,resolution))
    return steps
