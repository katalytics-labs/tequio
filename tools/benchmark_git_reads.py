#!/usr/bin/env python3
"""Disposable synthetic measurements; never runs hooks, pushes or contacts remotes."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import resource
import signal
import selectors
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'tools'), str(ROOT/'tests')]
from git_objects import BatchObjects
from git_scan_reference import scan, POLICY


def git(root, *args):
    return subprocess.check_output(['git','-C',str(root),*args],stderr=subprocess.DEVNULL,
        env=os.environ|{'GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':os.devnull})


def fixture(root, files, commits):
    git(root,'init','-q','-b','main')
    for key,value in [('user.name','Synthetic fixture'),('user.email','fixture@example.invalid'),
                      ('commit.gpgsign','false'),('gc.auto','0'),('core.hooksPath',str(root/'no-hooks'))]:
        git(root,'config',key,value)
    data={name:b'fixture\n' for name in ['.gitignore','README.md','CONTRIBUTING.md','LICENSE','bundle.json']}
    data.update({f'src/file{i:05d}.txt':(f'synthetic bytes {i:05d} '+'.'*108+'\n').encode()
                 for i in range(files-6)})
    for path,content in data.items():
        p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(content)
    for index in range(commits):
        if index:
            for n in range(2):
                name=f'src/file{n:05d}.txt';data[name]=f'synthetic revision {index} item {n}\n'.encode();(root/name).write_bytes(data[name])
        policy={'allow':{p:hashlib.sha256(b).hexdigest() for p,b in data.items()},'private':[],
                'exceptions':{},'encoding':'utf8','binary':False,'rule':'one'}
        p=root/POLICY;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(policy))
        git(root,'add','-A');git(root,'commit','-q','--allow-empty','-m','Synthetic change')
    return git(root,'rev-parse','HEAD').decode().strip()


def worker(args):
    root=Path(args.root).resolve()
    head=git(root,'rev-parse','HEAD').decode().strip()
    progress_count=[0]
    last_progress=[0]
    def progress(data):
        now=time.monotonic()
        if data.get('complete') or now-last_progress[0]>=.25:
            last_progress[0]=now
            progress_count[0]+=1
            print(json.dumps(data),file=sys.stderr,flush=True)
    started=time.monotonic()
    if args.worker.startswith('history'):
        stats=scan(root,[('0'*len(head),head)],optimized=args.worker=='history-reuse',
                   remote_check=lambda:True,progress=progress,
                   reader_options={'max_objects':500000,'timeout':300})
    else:
        path=Path(args.baseline_inventory) if args.worker=='inventory-baseline' else ROOT/'tools/public_inventory.py'
        spec=importlib.util.spec_from_file_location('measured_inventory',path)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        original=subprocess.Popen;counts={'git_processes':0,'bytes_read':0,'blobs_read':0};unique=set()
        def popen(*a,**kw):
            counts['git_processes']+=1
            return original(*a,**kw)
        original_git=module.git
        def read_git(root,*command):
            result=original_git(root,*command)
            if command[:2]==('cat-file','blob'):
                counts['bytes_read']+=len(result);counts['blobs_read']+=1;unique.add(command[2])
                if counts['blobs_read']%500==0:progress({'files_checked':counts['blobs_read'],'elapsed_seconds':round(time.monotonic()-started,3)})
            return result
        original_chunks=BatchObjects.chunks
        def chunks(reader,oid,kind='blob'):
            counts['blobs_read']+=1;unique.add(oid)
            for chunk in original_chunks(reader,oid,kind):
                counts['bytes_read']+=len(chunk)
                yield chunk
        module.git=read_git
        with patch('subprocess.Popen',new=popen),patch.object(BatchObjects,'chunks',chunks):
            result=module.inventory(root,head,**({'progress':progress} if args.worker=='inventory-batch' else {}))
        # Output identity is compared without emitting file names, commit IDs or contents.
        stats={**counts,'unique_blobs':len(unique),'inventory_digest':hashlib.sha256(json.dumps(result['files'],sort_keys=True).encode()).hexdigest()}
    rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    stats.update(mode=args.worker,wall_seconds=time.monotonic()-started,
                 peak_rss_bytes=int(rss if sys.platform=='darwin' else rss*1024),
                 progress_updates=progress_count[0])
    print(json.dumps(stats))


def run_worker(command, *, timeout=360, max_output=16384):
    child=subprocess.Popen(command,stdout=subprocess.PIPE,start_new_session=True)
    selector=selectors.DefaultSelector()
    output=bytearray();deadline=time.monotonic()+timeout
    try:
        os.set_blocking(child.stdout.fileno(),False)
        selector.register(child.stdout,selectors.EVENT_READ)
        while selector.get_map() or child.poll() is None:
            remaining=deadline-time.monotonic()
            if remaining<=0:
                raise ValueError('Measurement incomplete: worker time limit.')
            for key,_ in selector.select(min(.2,remaining)):
                chunk=os.read(key.fd,min(65536,max_output+1-len(output)))
                if not chunk:
                    selector.unregister(key.fileobj)
                elif len(output)+len(chunk)>max_output:
                    raise ValueError('Measurement incomplete: worker output limit.')
                else:
                    output.extend(chunk)
        if child.returncode:
            raise ValueError('Measurement incomplete: worker failed.')
        return bytes(output)
    except BaseException:
        try:os.killpg(child.pid,signal.SIGINT)
        except ProcessLookupError:pass
        try:child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid,signal.SIGKILL);child.wait(timeout=5)
        raise
    finally:
        selector.close();child.stdout.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline-inventory')
    parser.add_argument('--files',type=int,default=6000)
    parser.add_argument('--commits',type=int,default=43)
    parser.add_argument('--worker',choices=['inventory-baseline','inventory-batch','history-baseline','history-reuse'])
    parser.add_argument('--root')
    args=parser.parse_args()
    if args.worker:
        worker(args);return
    if not args.baseline_inventory or not 10<=args.files<=10000 or not 1<=args.commits<=100:
        parser.error('Supply a maintained baseline inventory and bounded fixture sizes.')
    with tempfile.TemporaryDirectory(prefix='synthetic-scan-') as folder:
        root=Path(folder);fixture(root,args.files,args.commits);results=[]
        for mode in ['inventory-baseline','inventory-batch','history-baseline','history-reuse']:
            command=[sys.executable,__file__,'--worker',mode,'--root',str(root),'--baseline-inventory',args.baseline_inventory]
            output=run_worker(command)
            measured=json.loads(output)
            results.append(measured)
            print('measurement: '+json.dumps(measured),file=sys.stderr,flush=True)
        assert results[0]['inventory_digest']==results[1]['inventory_digest']
        print(json.dumps({'files':args.files,'commits':args.commits,'results':results,
            'limits':'Synthetic single-invocation measurements; source inventory is one commit, history example uses batch reads in both modes. Not an existing hook timing.'},indent=2))


if __name__=='__main__':
    main()
