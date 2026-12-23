"""Public session behavior. All adapters and paths here are fixtures."""
import io
import json
from pathlib import Path
import threading
import tempfile
import unittest
from unittest.mock import patch,Mock
from concurrent.futures import ThreadPoolExecutor

from relay import stdio, channel, secure


def rpc(number,method,**params):
    msg={'jsonrpc':'2.0','method':method,'params':params}
    if number is not None:
        msg['id']=number
    return msg


def line(msg):
    return secure.encode(msg)+b'\n'


class Boundary(unittest.TestCase):
    def setUp(self):
        self.client=Mock(names={'status','click'},tools=[{'name':'status'},{'name':'click'}],instructions='play')
        self.client.call.return_value={'content':[{'type':'text','text':'fixture'}]}
        self.enterContext(patch.object(stdio,'Client',return_value=self.client))
        self.s=stdio.Session(None,'cobalt')
        self.init=rpc(0,'initialize',protocolVersion='2025-06-18')
        self.ready=rpc(None,'notifications/initialized')

    def connect(self):
        first=self.s.handle(self.init)['result']
        self.assertEqual(first['protocolVersion'],'2025-06-18')
        self.assertEqual(first['capabilities'],{'tools':{}})
        self.assertIsNone(self.s.handle(self.ready))
        self.assertEqual(self.s.handle(rpc(1,'tools/list'))['result']['tools'], self.client.tools)

    def test_policy(self):
        self.assertIn('error',self.s.handle(rpc(1,'tools/list')))
        self.connect()
        for r in [self.init,rpc(1,'resources/read',uri='file://unrelated'),
                  rpc(1,'sampling/createMessage'),rpc(1,'prompts/list'),rpc(1,'tools/call',name='shell'),
                  rpc(1,'tools/call',name='status',command='anything'),
                  rpc(True,'tools/call',name='status'),rpc(1,'tools/call',name='click',arguments='1')]:
            self.assertIn('error',self.s.handle(r))
        self.s.handle(rpc(None,'tools/call',name='status'))
        self.client.call.assert_not_called()
        self.s.handle(rpc(3,'tools/call',name='status',_meta={'private':'metadata'}))
        self.client.call.assert_called_once_with('status',{})

    def test_malformed_and_duplicate_fields(self):
        raw=b'{"id":2,"id":1}\n'+line(self.init)+line(self.ready)+line(rpc(7,'tools/call',name='status'))
        out=io.BytesIO()
        self.assertEqual(stdio.run(None,'cobalt',io.BytesIO(raw),out),0)
        a,b,c=map(json.loads,out.getvalue().splitlines())
        self.assertEqual(a['error']['code'],-32700)
        self.assertEqual(b['id'],0)
        self.assertEqual(c['id'],7)
        self.client.close.assert_called_once()

    def test_overlapping_and_cancelled_input_never_queued(self):
        def call(*_):
            release.wait(4)
            return {'content':[]}
        release=threading.Event()
        self.client.call.side_effect=call
        rows=iter([self.init,self.ready,rpc(1,'tools/call',name='status'),
                   rpc(2,'tools/call',name='click'),rpc(None,'notifications/cancelled',requestId=1),
                   rpc(3,'tools/call',name='click')])
        def reader(_):
            try:return line(next(rows))
            except StopIteration:
                release.set()
                return b''
        out=io.BytesIO()
        stdio.run(None,'cobalt',Mock(readline=reader),out)
        results={r['id']:r for r in map(json.loads,out.getvalue().splitlines())}
        for number in (1,2,3):
            self.assertIn('error',results[number])
        self.assertIn('Busy',results[2]['error']['message'])
        self.assertFalse(any(c.args[0]=='click' for c in self.client.call.call_args_list))

    def test_oversized_lines_never_reach_game(self):
        with self.assertRaises(secure.LinkError):
            stdio.run(None,'cobalt',io.BytesIO(b'x'*66000),io.BytesIO())
        self.client.call.assert_not_called()


class Liveness(unittest.TestCase):
    def test_idle_disconnected_host(self):
        with tempfile.TemporaryDirectory() as d,patch.object(channel,'PEER_TIMEOUT',.05):
            box=secure.Box(Path(d),bytes(range(16)))
            with self.assertRaises(secure.LinkError):
                channel._receive(box,'session','session-1',None)

    def test_idle_live_peer(self):
        with tempfile.TemporaryDirectory() as d,patch.object(channel,'PEER_TIMEOUT',.26),patch.object(channel,'KEEPALIVE',.05):
            import time
            box=secure.Box(Path(d),bytes(range(16)))
            box.write(secure.MARKER,{'format':1,'kit':'Game Relay'})
            adapter=Mock(tools=[dict(name=n,inputSchema={},description='testing') for n in channel.ITB],instructions='')
            with ThreadPoolExecutor(max_workers=1) as pool:
                task=pool.submit(channel.serve_once,box,'itb',adapter,lambda _:None,join_timeout=2)
                client=channel.Client(box,'itb',timeout=2)
                try:
                    time.sleep(.6)
                    self.assertFalse(task.done())
                finally:
                    client.close()
                self.assertEqual(task.result(timeout=2),'closed')
            self.assertEqual([p.name for p in Path(d).iterdir()],[secure.MARKER])
            adapter.call.assert_not_called()

if __name__=='__main__':
    unittest.main()
