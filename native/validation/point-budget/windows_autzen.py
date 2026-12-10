"""Compare the visible ground in the same LAS scan on two native builds."""
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import Request, urlopen

import numpy as np
from PIL import Image

scan, baseline, candidate, proof = (Path(arg).resolve() for arg in sys.argv[1:])
assert hashlib.sha256(scan.read_bytes()).hexdigest() == '3d351885f3aa03d5ac92358037ba0b850ea4f56f644ffcc56d57cd5d830aaf75'
proof.mkdir(exist_ok=True)


def capture(binary, name):
    root = proof / name
    root.mkdir()
    config = root / 'config'
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    env = dict(os.environ, XDG_CONFIG_HOME=str(config), XDG_CACHE_HOME=str(root / 'cache'))
    with (root / 'desktop.log').open('w') as log:
        proc = subprocess.Popen([binary, '--api-port', str(port)], env=env, stdout=log, stderr=log)
        try:
            discovery = config / 'open-pointcloud-studio-native' / 'instances' / f'instance-{proc.pid}.json'
            deadline = time.monotonic() + 120
            while not discovery.exists():
                assert proc.poll() is None and time.monotonic() < deadline, 'Desktop discovery failed'
                time.sleep(.15)
            token = json.loads(discovery.read_text())['token']

            def api(command, **kwargs):
                req = Request(f'http://127.0.0.1:{port}/exec',
                              json.dumps(dict(command=command, **kwargs)).encode(),
                              {'Content-Type': 'application/json', 'X-OPS-Token': token})
                with urlopen(req, timeout=60) as response:
                    result = json.load(response)
                assert result.get('ok'), result.get('error')
                return result

            api('set_auto_index', enabled=False)
            api('open', path=str(scan))
            while True:
                state = api('status')['result']
                if state['clouds'] and not state.get('imports') and {1, 2}.issubset(state.get('sampled_classes', [])):
                    break
                assert time.monotonic() < deadline, 'LAS preview did not finish'
                time.sleep(.2)
            api('set_color', mode='classification')
            api('set_point_size', size=2)
            api('set_class_visible', code=1, visible=False)
            images = {}
            for budget, ground, case in ((110000,True,'reference'), (26107,True,'limited'),
                                         (26107,False,'empty'), (110000,True,'repeat')):
                assert api('set_budget', points=budget)['budget'] == budget
                api('set_class_visible', code=2, visible=ground)
                time.sleep(.8)
                path = root / (case + '.png')
                api('screenshot', path=str(path), base64=False)
                with Image.open(path) as image:
                    images[case] = np.asarray(image.convert('RGB')).astype('int16')
            return images
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def changed(a,b):
    return np.max(np.abs(a-b),axis=2) > 2


report = {}
references = []
for name, path in [('main', baseline), ('candidate', candidate)]:
    images = capture(path, name)
    reference = images['reference']
    assert np.array_equal(reference, images['repeat']), 'High-budget reference was unstable'
    mask = changed(reference, images['empty'])
    assert mask.sum() > 500, 'Ground is not visible'
    report[name] = dict(reference_pixels=int(mask.sum()),
                        limited_pixels=int(changed(images['limited'], images['empty']).sum()),
                        changed_ground_pixels=int((mask & changed(reference, images['limited'])).sum()),
                        identical_images=bool(np.array_equal(reference, images['limited'])),
                        width=reference.shape[1],height=reference.shape[0])
    references.append(reference)
report['high_budget_images_match_between_builds'] = bool(np.array_equal(*references))
(proof / 'measurements.json').write_text(json.dumps(report,indent=2))
assert report['main']['changed_ground_pixels'] > 100, report
assert report['candidate']['identical_images'], report
assert report['high_budget_images_match_between_builds'], report
