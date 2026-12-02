"""Resource-fixture counters without Mock call history, GC or argument copies."""


def measured(function, control, finish, lock):
    def run(*args, **kwargs):
        with lock:
            control['heavy_active'] += 1
            control['heavy_max'] = max(control['heavy_max'], control['heavy_active'])
        try:
            if control['hold']:
                if not finish.wait(300):
                    raise TimeoutError('Synthetic held operation timeout')
            if control['fail_next']:
                control['fail_next'] = False
                raise ValueError('Синтетична контрольована помилка')
            return function(*args, **kwargs)
        finally:
            with lock:
                control['heavy_active'] -= 1
    return run
