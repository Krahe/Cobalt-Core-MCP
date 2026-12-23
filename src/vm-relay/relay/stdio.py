"""Small MCP server on the host. Only tool calls can cross the link."""
import sys
import threading
from . import VERSION
from .channel import Client
from .secure import decode, encode, LinkError, REQUEST_LIMIT, UNCERTAIN

VERSIONS = ('2025-11-25','2025-06-18','2025-03-26','2024-11-05')


class Session:
    def __init__(self, box, game):
        self.box, self.game = box, game
        self.client = None
        self.ready = False

    def handle(self, msg):
        ident = msg.get('id')
        def error(code,why):
            return {'jsonrpc':'2.0','id':ident,'error':{'code':code,'message':why}}
        def result(data):
            return {'jsonrpc':'2.0','id':ident,'result':data}
        method=msg.get('method')
        params=msg.get('params',{})
        if 'id' in msg and (type(ident) not in (int,str) or len(str(ident))>256):
            ident=None
            return error(-32600,'Invalid request ID.')
        if (msg.get('jsonrpc')!='2.0' or type(method) is not str or type(params) is not dict):
            return error(-32600,'Expected an MCP request.')
        if 'id' not in msg:
            if method=='notifications/initialized' and self.client:
                self.ready=True
            return None
        if method=='ping':
            return result({})
        if method=='initialize':
            if self.client is not None:
                return error(-32600,'Connection already initialized.')
            version=params.get('protocolVersion')
            if version not in VERSIONS:
                version=VERSIONS[0]
            self.client=Client(self.box,self.game)
            data=dict(protocolVersion=version,capabilities={'tools':{}},
                      serverInfo={'name': self.game+'_vm', 'version':VERSION})
            if self.client.instructions:
                data['instructions']=self.client.instructions
            return result(data)
        if not self.ready:
            return error(-32002,'Initialize the game relay first.')
        if method=='tools/list':
            return result({'tools':self.client.tools})
        if method!='tools/call':
            return error(-32601,'Only game tools are available.')
        name=params.get('name')
        args=params.get('arguments',{})
        if (type(name) is not str or name not in self.client.names or not isinstance(args,dict)
                or params.keys()-{'name','arguments','_meta'}):
            return error(-32602,'Unsupported game call. No input sent.')
        # Keep model, session headers and client metadata on the host.
        if len(encode({'name':name,'arguments':args}))>REQUEST_LIMIT-128:
            return error(-32602,'Game call too large. No input sent.')
        return result(self.client.call(name,args))

    def close(self):
        if self.client:
            self.client.close()


def run(box,game,reader=None,writer=None):
    reader = reader or sys.stdin.buffer
    writer = writer or sys.stdout.buffer
    session=Session(box,game)
    # Keep reading while a request is in flight. Never queue another action
    # behind an observation, and never reissue a cancelled request.
    lock=threading.Lock()
    cancelled=threading.Event()
    retired=threading.Event()
    active=None
    worker=None

    def send(reply):
        if reply is not None:
            writer.write(encode(reply)+b'\n')
            writer.flush()

    def error(ident, text, code=-32001):
        return dict(jsonrpc='2.0',id=ident,error=dict(code=code,message=text))

    def deliver(request):
        nonlocal active
        try:
            if cancelled.is_set():
                raise LinkError(UNCERTAIN)
            reply=session.handle(request)
        except Exception:
            retired.set()
            reply=error(request['id'],UNCERTAIN)
        with lock:
            active=None
            if cancelled.is_set():
                retired.set()
                reply=error(request['id'],UNCERTAIN)
            try:
                send(reply)
            except OSError:
                retired.set()
        if retired.is_set():
            session.close()

    try:
        while True:
            raw=reader.readline(REQUEST_LIMIT+1)
            if not raw:
                return 0
            if len(raw)>REQUEST_LIMIT or not raw.endswith(b'\n'):
                raise LinkError('Expected one complete MCP line under 64 KiB.')
            try:
                msg=decode(raw)
            except LinkError:
                with lock:
                    send(error(None,"Invalid JSON.",-32700))
                continue
            with lock:
                ident=msg.get("id")
                if msg.get('method')=='notifications/cancelled' and 'id' not in msg:
                    params=msg.get('params')
                    if isinstance(params,dict) and active is not None and params.get('requestId')==active:
                        cancelled.set()
                    continue
                if msg.get('method')=='tools/call' and type(ident) in (str,int):
                    if retired.is_set() or cancelled.is_set():
                        send(error(ident,UNCERTAIN))
                    elif active is not None:
                        send(error(ident,"Busy. No input sent for this request. Wait for the prior result.",-32002))
                    else:
                        active=ident
                        worker=threading.Thread(target=deliver,args=(msg,),daemon=True)
                        worker.start()
                    continue
                try:
                    reply=session.handle(msg)
                except (LinkError,OSError) as exc:
                    text=str(exc) if isinstance(exc,LinkError) else UNCERTAIN
                    send(error(ident,text))
                    raise LinkError(text) from None
                send(reply)
    finally:
        if worker is not None:
            worker.join(timeout=165)
        session.close()
