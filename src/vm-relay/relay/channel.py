"""Paired, role-specific request and response transport. Exactly one caller per game.
Only one outstanding call. Never resend a published request, including on timeout.
"""
from __future__ import annotations
import re
import secrets
import threading
import time

from .secure import LinkError, REQUEST_LIMIT, UNCERTAIN

GAMES = {"cobalt":"Cobalt Core", "itb":"Into the Breach"}
BASE = frozenset("status focus observe observe_text click hover key scroll advance recover_input".split())
JOURNAL = frozenset("read_journal write_journal journal_photo".split())
ITB = frozenset({"itb_observe", "itb_act"})
HELLO_LIMIT = 256 * 1024
MAX_AGE = 20
KEEPALIVE = 7
PEER_TIMEOUT = 45
_POLL = .048


def valid_inventory(game, tools):
    if type(tools) is not list or not tools or any(
        type(t) is not dict or type(t.get("name")) is not str
        or not isinstance(t.get("description"),str) or not isinstance(t.get("inputSchema"),dict)
        for t in tools):
        raise LinkError('Check the game adapter and its tool descriptions.')
    offered = {t["name"] for t in tools}
    if game=="itb" and offered != ITB:
        from .itb_kit import check_inventory
        try:
            check_inventory(tools)
        except (ValueError, TypeError, KeyError):
            raise LinkError("Unexpected ITB tools. Check the supported ITB installation.") from None
        return offered
    choices = [BASE, BASE | JOURNAL] if game == "cobalt" else [ITB] if game=="itb" else []
    if len(offered)!=len(tools) or offered not in choices:
        raise LinkError("Unexpected tools. Use a supported game installation.")
    return offered


def _nonce():
    return secrets.token_hex(16)


def _id(value):
    if type(value) is not str or not re.fullmatch("[0-9a-f]{32}", value):
        raise LinkError('Invalid link identity.')
    return value


def _read(box, name, limit, *, remove=True):
    obj=box.read(name,limit)
    if remove:
        # Taking a command off the exchange precedes dispatch.
        box.clear(name)
    return obj


def _wait(box, name, timeout, limit, *, remove=True):
    deadline = time.monotonic()+timeout if timeout is not None else None
    while True:
        try:
            return _read(box,name,limit,remove=remove)
        except (FileNotFoundError, PermissionError):
            if deadline is not None and time.monotonic()>=deadline:
                raise TimeoutError
            time.sleep(_POLL)


def _fresh(packet):
    t=packet.get("sent")
    return type(t) in (int,float) and abs(t-time.time()) <= MAX_AGE


def _failure(text):
    return dict(isError=True,content=[{"type":"text","text":text}])


def _vacate(box, game, sid):
    try:
        name=game+".ready"
        if box.read(name,1024).get("session")==sid:
            box.clear(name)
    except (OSError,LinkError):
        pass


def _receive(box, stream, prefix, idle):
    """A disconnected host must not leave the game server claimed forever."""
    if idle is not None:
        return _wait(box,prefix+'.q',idle,REQUEST_LIMIT)
    while True:
        try:
            return _wait(box,prefix+'.q',PEER_TIMEOUT,REQUEST_LIMIT)
        except TimeoutError:
            try:
                # Consume the checked heartbeat like a request. On VMware the
                # guest can retain the shared file after closing its read handle,
                # so the host cannot replace it until the guest removes it.
                # A newer pulse racing this cleanup is harmless: another arrives
                # in 7s, well before the next 45s idle check. No game calls here.
                sent=_read(box,stream+'.alive',256).get('sent')
            except FileNotFoundError:
                sent=None
            if type(sent) not in (float,int) or abs(time.time()-sent)>PEER_TIMEOUT:
                raise LinkError(UNCERTAIN) from None


def serve_once(box, game, adapter, report=print, *, join_timeout=None, idle=None):
    """One fresh invitation. Return 'probe' or 'closed'. Exceptions end the session."""
    names=valid_inventory(game,adapter.tools)
    box.require_marker()
    sid=_nonce()
    stream=None
    invite=game+'.ready'
    box.write(invite,dict(session=sid,game=game),replace=True,limit=1024)
    try:
        report(f"READY  |  {GAMES[game]}  |  {len(names)} game tools. Connect your host now.")
        join=_wait(box,sid+'.join',join_timeout,1024)
        if (set(join)!={"client","mode","sent"} or join.get("mode") not in ("probe","play")
                or not _fresh(join)):
            raise LinkError("Connection expired. Check both Windows clocks and open the game link again.")
        client=_id(join.get('client'))
        _vacate(box,game,sid)
        # Both sides contribute fresh randomness. Names are authenticated along
        # with their contents, so old sessions and opposite directions do not mix.
        stream=sid+'-'+client
        box.write(stream+'.welcome',dict(game=game,tools=adapter.tools,
                  instructions=getattr(adapter,"instructions","")),limit=HELLO_LIMIT)
        if join['mode']=='probe':
            report("Link check received. No game action was requested.")
            return 'probe'
        report("CONNECTED  |  Close the host connection to finish. Ctrl+C stops this link.")
        seq=0
        while True:
            seq+=1
            prefix=stream+'-'+str(seq)
            packet=_receive(box,stream,prefix,idle)
            if packet.keys()=={'close'} and packet['close'] is True:
                report("Host disconnected.")
                return 'closed'
            fatal=False
            if (packet.keys()!={'name','arguments','sent'} or type(packet.get('name')) is not str
                    or packet['name'] not in names or not isinstance(packet['arguments'],dict)):
                reply=_failure('Unsupported game tool or arguments. No input sent.')
            elif not _fresh(packet):
                reply=_failure('Stale request. No input sent. Check both clocks and observe again.')
            else:
                try:
                    reply=adapter.call(packet['name'],packet['arguments'])
                    if not isinstance(reply,dict) or not isinstance(reply.get("content"),list):
                        raise RuntimeError
                except ValueError as exc:
                    reply=_failure(str(exc))
                except Exception:
                    fatal=True
                    reply=_failure(UNCERTAIN)
            box.write(prefix+'.r',{'result':reply,'fatal':fatal})
            if fatal:
                raise LinkError(UNCERTAIN)
    finally:
        _vacate(box,game,sid)
        if stream is not None:
            try:
                box.clear(stream+'.alive')
            except (OSError,LinkError):
                pass


class Client:
    def __init__(self, box, game, *, probe=False, timeout=7):
        if game not in GAMES:
            raise LinkError("Unknown game.")
        self.seq=0
        self.box=box
        self.open=False
        self._stop=threading.Event()
        self._pulse=None
        self.game=game
        box.require_marker()
        try:
            ad=_wait(box,game+'.ready',timeout,1024,remove=False)
            sid=_id(ad.get("session"))
            if ad.get('game')!=game:
                raise LinkError("Wrong game link.")
            client=_nonce()
            self.stream=sid+'-'+client
            box.write(sid+'.join',dict(client=client,mode='probe' if probe else 'play',
                                         sent=time.time()),limit=1024)
            welcome=_wait(box,self.stream+'.welcome',timeout,HELLO_LIMIT)
            if welcome.get("game")!=game or type(welcome.get('instructions')) is not str:
                raise LinkError("Invalid game announcement.")
            self.names=valid_inventory(game,welcome.get("tools"))
            self.tools=welcome["tools"]
            self.instructions=welcome['instructions']
            self.open=not probe
            if self.open:
                self._pulse=threading.Thread(target=self._heartbeat,daemon=True)
                self._pulse.start()
        except (TimeoutError,FileExistsError) as exc:
            raise LinkError(f"No available {GAMES[game]} link. Start Connect VM first. "
                            "If another client is connected, close it before reconnecting.") from exc

    def _heartbeat(self):
        while not self._stop.wait(KEEPALIVE):
            # A Windows share can hold the previous heartbeat open during
            # replacement. Only this idempotent liveness notice may be retried.
            deadline = time.monotonic() + 12.0
            delay = .1
            while not self._stop.is_set():
                try:
                    self.box.write(self.stream+'.alive',dict(sent=time.time()),replace=True,limit=256)
                    break
                except LinkError:
                    self.open=False
                    return
                except OSError as exc:
                    transient = (isinstance(exc, PermissionError)
                                 or getattr(exc, 'winerror', None) in (5, 32, 33))
                    remaining = deadline - time.monotonic()
                    if not transient or remaining <= 0:
                        self.open=False
                        return
                    if self._stop.wait(min(delay, remaining)):
                        return
                    if time.monotonic() >= deadline:
                        self.open=False
                        return
                    delay = min(1.0, delay * 2)

    def call(self,name,args,timeout=160):
        if not self.open:
            raise LinkError(UNCERTAIN)
        if type(name) is not str or name not in self.names or type(args) is not dict:
            return _failure("Unknown tool or arguments. No input sent.")
        self.seq+=1
        namebase=self.stream+'-'+str(self.seq)
        try:
            self.box.write(namebase+'.q',dict(name=name,arguments=args,sent=time.time()),
                           limit=REQUEST_LIMIT)
            packet=_wait(self.box,namebase+'.r',timeout,32*1024*1024)
            if packet.get('fatal') is not False or type(packet.get('result')) is not dict:
                raise LinkError(UNCERTAIN)
            return packet['result']
        except (OSError,LinkError,ValueError,OverflowError,RecursionError):
            self.open=False
            self._stop.set()
            raise LinkError(UNCERTAIN) from None

    def close(self):
        self._stop.set()
        if self._pulse is not None:
            self._pulse.join(timeout=1)
        if self.open:
            self.open=False
            try:
                self.box.write(self.stream+'-'+str(self.seq+1)+'.q',{'close':True},limit=1024)
            except (OSError,LinkError):
                pass
