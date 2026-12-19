"""Drop service/config inheritance before loading owned test fixtures."""
import os

def clean():
    keep={k:v for k,v in os.environ.items() if k.startswith('PQM_V330_')}
    for key in list(os.environ):
        if key.startswith(('PQM_','RENDER','GOOGLE_')) or key=='NODE_OPTIONS':os.environ.pop(key,None)
    os.environ.update(keep)
    os.environ.update(PQM_ENV='local',PQM_TEST_NETWORK_ISOLATION='1',PYTHONDONTWRITEBYTECODE='1',PYTHONUTF8='1')
