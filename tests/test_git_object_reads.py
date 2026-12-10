"""Synthetic histories and hostile object streams; never an installed push hook."""
import hashlib
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
from git_objects import BatchObjects, ObjectReadError
from git_scan_reference import scan, facts, MARKERS, POLICY, Refusal


class ObjectReads(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.git('init','-q','-b','main')
        self.git('config','user.name','Synthetic fixture')
        self.git('config','user.email','fixture@example.invalid')
        self.git('config','commit.gpgsign','false')
        self.git('config','core.hooksPath',str(self.root/'no-hooks'))
        self.data = {'src/item':b'ordinary bytes\n'}
        self.extra = {}
        self.base = self.commit()

    def tearDown(self):
        self.temp.cleanup()

    def git(self, *args):
        return subprocess.check_output(['git','-C',str(self.root),*args],
            stderr=subprocess.DEVNULL,env=os.environ|{'GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':os.devnull})

    def commit(self, message='Synthetic change'):
        for old in self.root.rglob('*'):
            if '.git' not in old.relative_to(self.root).parts and old.is_file():
                old.unlink()
        policy={'allow':{p:hashlib.sha256(b).hexdigest() for p,b in self.data.items()},
                'private':[], 'exceptions':{},'encoding':'utf8','binary':False,'rule':'one'}
        policy.update(self.extra)
        for path,content in self.data.items():
            f=self.root/path;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(content)
        f=self.root/POLICY;f.parent.mkdir(parents=True,exist_ok=True);f.write_text(json.dumps(policy))
        self.git('add','-A');self.git('commit','-q','--allow-empty','-m',message)
        return self.git('rev-parse','HEAD').decode().strip()

    def result(self, head, **kwargs):
        out=[]
        for optimized in (False,True):
            try:
                scan(self.root,[('0'*40,head)],optimized=optimized,remote_check=lambda:True,**kwargs)
                out.append(True)
            except (Refusal,ObjectReadError):
                out.append(False)
        self.assertEqual(out[0],out[1]);return out[0]

    def test_context_inventory_encoding_binary_rules_and_exceptions(self):
        self.assertTrue(self.result(self.base))
        cases=[({'restricted/item':b'ordinary bytes\n'}, {},False),
               ({'src/item':b'\xff'}, {},False),
               ({'src/item':b'\0binary'}, {},False),
               ({'src/item':b'\0binary\xff'}, {'encoding':'bytes','binary':True},True),
               ({'src/item':b'\0'+MARKERS[0]+b'fake\xff'}, {'encoding':'bytes','binary':True},False),
               ({'src/item':MARKERS[0]+b'not-a-secret'}, {},False),
               ({'src/item':MARKERS[1]+b'not-a-secret'}, {'rule':'two'},False),
               ({'src/item':b'ordinary'}, {'allow':{}},False),
               ({'src/a\nb':b'ordinary'}, {},True)]
        for data,extra,expected in cases:
            with self.subTest(case=len(data),expected=expected):
                self.git('reset','--hard',self.base);self.data=data;self.extra=extra
                self.assertEqual(self.result(self.commit()),expected)
        self.git('reset','--hard',self.base)
        self.data={'src/private':MARKERS[0]+b'fake'}
        self.extra={'private':['src/private'],'exceptions':{'src/private':[[0,len(MARKERS[0])]]}}
        allowed=self.commit();self.assertTrue(self.result(allowed));self.assertFalse(self.result(allowed,public=True))
        self.extra['exceptions']={'src/private':[[1,len(MARKERS[0])]]};self.assertFalse(self.result(self.commit()))

    def test_same_content_different_path_and_policy_in_one_history(self):
        self.data={'src/one':b'plain','src/two':b'plain'};a=self.commit()
        events=[];calls=[]
        r=scan(self.root,[(self.base,a),(self.base,a)],remote_check=lambda:calls.append(1) or True,progress=events.append)
        self.assertEqual(len(calls),2);self.assertEqual(r['commits_total'],1)
        self.assertEqual(r['blobs_scanned'],1);self.assertEqual(r['cache_reuses'],1);self.assertTrue(events)
        self.data['restricted/same']=b'plain'
        (self.root/'.git/untrusted-cache.json').write_text('{"passed":true}')
        self.assertFalse(self.result(self.commit()))
        self.git('reset','--hard',self.base)
        self.data={'src/private':MARKERS[1]+b'fake'};self.extra={'rule':'one'}
        self.commit();self.extra={'rule':'two'};self.assertFalse(self.result(self.commit()))

    def test_removed_content_metadata_merge_ancestry_and_updates(self):
        self.data['restricted/item']=b'plain';bad=self.commit()
        self.data.pop('restricted/item');tip=self.commit();self.assertFalse(self.result(tip))
        self.git('reset','--hard',self.base);self.data={'src/item':b'clean'};self.extra={}
        metadata=self.commit('Synthetic '+MARKERS[0].decode()+'fake');self.commit();self.assertFalse(self.result(self.git('rev-parse','HEAD').decode().strip()))
        self.git('reset','--hard',self.base);self.git('checkout','-q','-b','side',bad)
        self.git('checkout','-q','main');self.git('merge','-q','--no-ff','-s','ours','side','-m','Synthetic merge')
        self.assertFalse(self.result(self.git('rev-parse','HEAD').decode().strip()))
        for updates in [[(self.base,'0'*40)],[(tip,self.base)]]:
            with self.assertRaises(Refusal):scan(self.root,updates,remote_check=lambda:True)
        with self.assertRaises(Refusal):scan(self.root,[('0'*40,self.base)],remote_check=lambda:False)
        self.assertTrue(self.result(self.base))
        self.git('tag','-a','synthetic-tag',self.base,'-m','Synthetic metadata')
        self.assertFalse(self.result(self.git('rev-parse','synthetic-tag').decode().strip()))
        with self.assertRaises(Refusal):
            scan(self.root,[('0'*40,'HEAD')],remote_check=lambda:True)

    def test_file_modes_and_limits_refuse(self):
        blob=self.git('rev-parse','HEAD:src/item').decode().strip()
        for mode,oid,name in [('120000',blob,'src/link'),('160000',self.base,'src/submodule')]:
            self.git('reset','--hard',self.base)
            self.git('update-index','--add','--cacheinfo',mode+','+oid+','+name)
            self.git('commit','-q','-m','Synthetic mode')
            self.assertFalse(self.result(self.git('rev-parse','HEAD').decode().strip()))
        self.git('reset','--hard',self.base)
        self.git('update-index','--chmod=+x','src/item')
        self.git('commit','-q','-m','Synthetic executable mode')
        self.assertTrue(self.result(self.git('rev-parse','HEAD').decode().strip()))
        for options in [{'max_files':0},{'max_commits':0},{'max_cache_bytes':1}, {'reader_options':{'max_bytes':1}}]:
            with self.assertRaises((Refusal,ObjectReadError)):
                scan(self.root,[('0'*40,self.base)],remote_check=lambda:True,**options)

    def test_chunk_boundary_and_object_format(self):
        data=b'x'*65530+MARKERS[0]+b'fake'
        self.assertEqual(facts([data]),facts([data[:65536],data[65536:]]))
        self.assertTrue(facts([b'\xc3',b'\xa9'])[1])
        self.assertFalse(facts([b'\xc3'])[1])
        for fmt in ('sha1','sha256'):
            folder=self.root/fmt;folder.mkdir()
            r=subprocess.run(['git','init','-q','--object-format='+fmt,str(folder)],capture_output=True)
            if r.returncode:
                if fmt=='sha256':continue
                self.fail('Git initialization failed')
            oid=subprocess.check_output(['git','-C',str(folder),'hash-object','-w','--stdin'],input=data).decode().strip()
            with BatchObjects(folder) as reader:self.assertEqual(reader.read(oid),data)

    def test_truncation_header_limits_timeout_and_cancellation_reap(self):
        oid='a'*40;real=subprocess.Popen
        scripts=["import sys;sys.stdin.readline();sys.stdout.buffer.write(b'bad\\n');sys.stdout.flush()",
                 "import sys;sys.stdin.readline();sys.stdout.buffer.write(b'"+oid+" blob 10\\nshort');sys.stdout.flush()",
                 "import sys;sys.stdin.readline();sys.stdout.buffer.write(b'"+oid+" blob 0\\n!');sys.stdout.flush()",
                 "import time;time.sleep(20)"]
        for script in scripts:
            handles=[]
            def launch(*a,**kw):
                p=real([sys.executable,'-c',script],**{k:v for k,v in kw.items() if k!='env'});handles.append(p);return p
            with patch('git_objects.subprocess.Popen',side_effect=launch):
                with self.assertRaises(ObjectReadError):
                    with BatchObjects(self.root,timeout=.4) as reader:reader.read(oid)
            self.assertIsNotNone(handles[0].poll())
        with self.assertRaises(KeyboardInterrupt):
            with BatchObjects(self.root) as reader:
                pid=reader.proc.pid
                raise KeyboardInterrupt
        self.assertIsNotNone(reader.proc.poll())
        with self.assertRaises(ProcessLookupError):os.killpg(pid,0)
        handles=[];events=[]
        def stall(*a,**kw):
            p=real([sys.executable,'-c','import time;time.sleep(20)'],**{k:v for k,v in kw.items() if k!='env'})
            handles.append(p);return p
        with patch('git_objects.subprocess.Popen',side_effect=stall):
            with self.assertRaises(ObjectReadError):
                with BatchObjects(self.root,timeout=.6,progress=events.append) as reader:
                    reader.read(oid)
        self.assertGreaterEqual(len(events),2)
        self.assertLess(len(json.dumps(events)),4096)
        self.assertNotIn(oid,json.dumps(events))
        self.assertIsNotNone(handles[0].poll())
        with BatchObjects(self.root) as reader:
            with self.assertRaises(ObjectReadError):reader.read('b'*40)

    def test_terminal_status_bounded_ancestry_progress_and_worker_capture(self):
        from public_inventory import inventory
        from benchmark_git_reads import run_worker
        oid='a'*40;real=subprocess.Popen
        for suffix,code in [(b'',7),(b'garbage',0)]:
            handles=[]
            payload=oid.encode()+b' blob 1\nx\n'+suffix
            script='import sys;sys.stdin.readline();sys.stdout.buffer.write('+repr(payload)+');sys.stdout.flush();sys.exit('+str(code)+')'
            def launch(*a,**kw):
                child=real([sys.executable,'-c',script],**{k:v for k,v in kw.items() if k!='env'});handles.append(child);return child
            with patch('git_objects.subprocess.Popen',new=launch):
                with self.assertRaises(ObjectReadError):
                    with BatchObjects(self.root) as reader:reader.read(oid)
            self.assertIsNotNone(handles[0].poll())
        for status,message in [(1,'Non-fast-forward'),(2,'incomplete')]:
            with patch('git_scan_reference.bounded_git_result',return_value=(status,b'')):
                with self.assertRaisesRegex(Refusal,message):
                    scan(self.root,[(self.base,self.base)],remote_check=lambda:True)
        with patch('git_scan_reference.bounded_git_result',side_effect=ValueError('limit')):
            with self.assertRaisesRegex(Refusal,'incomplete'):
                scan(self.root,[(self.base,self.base)],remote_check=lambda:True)
        events=[]
        with self.assertRaises(ValueError):inventory(self.root,self.base,progress=events.append)
        self.assertFalse(any(event.get('complete') for event in events))
        handles=[]
        def worker(*a,**kw):
            child=real(*a,**kw);handles.append(child);return child
        with patch('benchmark_git_reads.subprocess.Popen',new=worker):
            with self.assertRaisesRegex(ValueError,'output limit'):
                run_worker([sys.executable,'-c','import os,time;os.write(1,b"x"*1000000);time.sleep(20)'],max_output=128,timeout=2)
        self.assertIsNotNone(handles[0].poll())
