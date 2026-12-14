#!/usr/bin/env python3
"""Retire regenerable pre-policy caches; never touch authored notes/social data.

quarantine --root DATA: move only exact old YouTube cache filenames, deadline 24h.
cleanup --root DATA: delete only files explicitly listed by that manifest after expiry.
Run cleanup hourly. Not a general-purpose recursive removal tool.
"""
import argparse
import json
import os
from pathlib import Path
import time

NAMES = [name + suffix for name in ('radar.db','serve.db','overseas.db') for suffix in ('','-wal','-shm','.lock')]


def run(root, action, now=None):
    root=Path(root).resolve(); now=int(time.time() if now is None else now)
    hold=root/'retired-policy-cache';manifest=hold/'manifest.json'
    if action=='quarantine':
        hold.mkdir(mode=0o700,parents=True,exist_ok=True)
        state=json.loads(manifest.read_text()) if manifest.exists() else {'expires_at':now+86400,'files':[]}
        for name in NAMES:
            src=root/name
            if src.is_file():
                if (hold/name).exists():raise RuntimeError('retired filename collision')
                os.replace(src,hold/name);state['files'].append(name)
        manifest.write_text(json.dumps(state));os.chmod(manifest,0o600)
        return {'quarantined':len(state['files']),'expires_at':state['expires_at']}
    if not manifest.exists():return {'removed':0}
    state=json.loads(manifest.read_text())
    if now<state['expires_at']:return {'removed':0,'expires_at':state['expires_at']}
    removed=0
    for name in state['files']:
        if name not in NAMES:raise RuntimeError('unexpected manifest entry')
        f=hold/name
        if f.is_file():f.unlink();removed+=1
    manifest.unlink();hold.rmdir()
    return {'removed':removed}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['quarantine','cleanup']);p.add_argument('--root',required=True)
    a=p.parse_args();print(json.dumps(run(a.root,a.action)))
