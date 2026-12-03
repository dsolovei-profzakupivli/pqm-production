"""Versioned explicit operation contract, not inferred from completion markers."""

def phases(group, cycles=5):
    if group not in {'A','B','C_conflicts','C_actual'}:raise ValueError('unknown scenario')
    names=['before_operations','initial_preview']
    for i in range(1,cycles+1):
        names.append(f'cycle_{i}_preview')
        if group in {'B','C_conflicts'}:names.append(f'cycle_{i}_conflicts')
        names.append(f'cycle_{i}_idle')
    if group=='C_conflicts':names.append('all_conflicts_apply_correctly_blocked')
    else:
        names.append('apply_completed')
        if group!='A':
            for i in range(1,cycles+1):names += [f'actual_{i}_xlsx',f'actual_{i}_idle']
    names += ['control_preview_after_apply','concurrent_rejections','held_preview','error_released','recovery_preview','final']
    return names


def workload(group,smoke=False):
    n=50 if smoke else 15227
    return {'suppliers':n,'registry':60 if smoke else 15603,
            'conflicts':(4 if smoke else 332) if group=='B' else n if group=='C_conflicts' else 0,
            'business':(12 if smoke else 1192) if group=='B' else n,
            'actual':(12 if smoke else 1192) if group=='B' else 0 if group=='C_conflicts' else n}
