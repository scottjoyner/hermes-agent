import pathlib,sys,tempfile,sqlite3,unittest,os
from unittest.mock import patch
from agent.transports.strata_witness import prepare_dispatch,HEADER
class DispatchTests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup)
  self.home=pathlib.Path(self.t.name)
  self.kw=dict(model='qwen4-35b-a3b-compact',messages=[{'content':'private'}],extra_headers={'Authorization':'Bearer test'})
  self.args=dict(home=self.home,session='s',turn='t',request_id='t:api:1',provider='strata-r9700',endpoint='http://127.0.0.1:19185/v1',model=self.kw['model'],api_mode='chat_completions')
 def call(self,**k):return prepare_dispatch(self.kw,**(self.args|k))
 def test_durable_before_header(self):
  result,ok=self.call();self.assertTrue(ok);self.assertEqual(result['extra_headers'][HEADER],'t:api:1')
  with sqlite3.connect(self.home/'strata-request-witness/requests.sqlite3') as db:self.assertEqual(db.execute('select count(*) from harness_request_witness').fetchone()[0],1)
  self.assertNotIn(HEADER,self.kw['extra_headers']);self.assertEqual(result['extra_headers']['Authorization'],'Bearer test')
 def test_failure_strips_stale_header(self):
  self.kw['extra_headers'][HEADER]='old'
  with patch('agent.transports.strata_witness.private_store',side_effect=OSError('disk full')):
   result,ok=self.call()
  self.assertFalse(ok);self.assertNotIn(HEADER,result['extra_headers']);self.assertEqual(result['messages'],self.kw['messages'])
 def test_untrusted_route(self):
  self.kw['extra_headers'][HEADER]='old';r,ok=self.call(provider='external');self.assertFalse(ok);self.assertNotIn(HEADER,r['extra_headers'])
 def test_wrong_port(self):
  r,ok=self.call(endpoint='http://127.0.0.1:1234/v1');self.assertFalse(ok);self.assertNotIn(HEADER,r['extra_headers'])
 def test_middleware_model_change(self):
  self.kw['model']='other';r,ok=self.call();self.assertFalse(ok);self.assertFalse((self.home/'strata-request-witness').exists())
 def test_symlink_refused(self):
  other=self.home/'other';other.mkdir();(self.home/'strata-request-witness').symlink_to(other,target_is_directory=True)
  r,ok=self.call();self.assertFalse(ok);self.assertEqual(list(other.iterdir()),[])
 def test_world_readable_dir_refused(self):
  d=self.home/'strata-request-witness';d.mkdir(mode=0o755);d.chmod(0o755);r,ok=self.call();self.assertFalse(ok)
 def test_replay_and_conflict(self):
  self.assertTrue(self.call()[1]);self.assertTrue(self.call()[1]);self.assertFalse(self.call(session='other')[1])
 def test_file_permissions(self):
  self.assertTrue(self.call()[1]);self.assertEqual((self.home/'strata-request-witness/requests.sqlite3').stat().st_mode&0o777,0o600)
 def test_concurrent_conflicting_sessions(self):
  from concurrent.futures import ThreadPoolExecutor
  import threading
  barrier=threading.Barrier(2)
  def dispatch(session):
   barrier.wait()
   return self.call(session=session)[1]
  with ThreadPoolExecutor(max_workers=2) as pool:
   a=pool.submit(dispatch,'one');b=pool.submit(dispatch,'two')
   self.assertEqual(sorted([a.result(),b.result()]),[False,True])
 def test_xwing_tunnel(self):
  self.kw['model']='strata/qwen4-35b-a3b-compact'
  r,ok=self.call(provider='strata-xwing-tunnel',endpoint='http://127.0.0.1:19184/v1',model=self.kw['model'])
  self.assertTrue(ok);self.assertEqual(r['extra_headers'][HEADER],'t:api:1')
if __name__=='__main__':unittest.main(verbosity=2)
