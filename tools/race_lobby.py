"""Self-hosted Screamer race lobby and relay, Python 3.12 standard library.

Run on the host with python tools/race_lobby.py --bind 127.0.0.1 --port 27601.
Players use the real engine's Online Match screen. No accounts or assets are sent.
For private networks, use an access-controlled interface or a VPN. This service
does not authenticate players or encrypt traffic. A room name is a grouping key.
"""
import argparse
import asyncio
import contextlib
import math
import re
import struct
import time

HELLO = struct.Struct('<4sIBBBB24s')
FRAME = struct.Struct('<BH')
CAPACITY = 7
MAX_CONNECTIONS = 128
MAX_PENDING = 65536
MAX_RATE = 900
FRAME_TIMEOUT = 5
IDLE_TIMEOUT = 180
CLOSE_TIMEOUT = 2
# Net.h packs each CarRecord into 42 bytes. Only time, position and progress
# are floating-point values. None may be non-finite.
CAR_FLOATS = struct.Struct('<4f22xf')
ROOMS = {}
active = 0


class Lobby:
    def __init__(self, key, capacity):
        self.key = key
        self.limit = min(CAPACITY, capacity)
        self.members = {}
        self.started = False

    def add(self, writer):
        slot = next(i for i in range(self.limit) if i not in self.members)
        self.members[slot] = writer
        return slot

    def leave(self, slot):
        self.members.pop(slot, None)
        if slot == 0:
            ROOMS[self.key].remove(self)
            if not ROOMS[self.key]:
                del ROOMS[self.key]
            for peer in self.members.values():
                peer.close()


def compatible(key, capacity):
    groups = ROOMS.setdefault(key, [])
    for lobby in groups:
        if not lobby.started and len(lobby.members) < lobby.limit:
            return lobby
    if groups and key[-1]:
        raise ValueError('named room already racing or full')
    lobby = Lobby(key, capacity)
    groups.append(lobby)
    return lobby


def valid_payload(data, cars, host):
    if len(data) < 8 or data[:5] != b'ORTX\x01':
        return False
    kind = data[5]
    sizes = {2: 20, 3: 13, 5: 40 + cars * CAR_FLOATS.size, 6: 9} if host else {1: 16, 4: 58, 6: 9}
    if len(data) != sizes.get(kind):
        return False
    if kind == 5:
        # Match the engine's phase, grid and clock checks before locking a room.
        if data[8] > 2 or data[9] != cars or not math.isfinite(struct.unpack_from('<f', data, 12)[0]):
            return False
        start = 40
    elif kind == 4:
        # The host assigns driving slots independently of relay arrival order.
        if not 1 <= data[8] < min(cars, CAPACITY):
            return False
        start = 16
    else:
        return True
    return all(math.isfinite(value) for pos in range(start, len(data), CAR_FLOATS.size)
               for value in CAR_FLOATS.unpack_from(data, pos))


def forward(target, packet):
    # One host streams to all drivers. Waiting on a single client's drain can
    # stall the entire room or disconnect the host when that client resets.
    # Cap each destination independently, including this pending frame.
    if target is None or target.is_closing():
        return
    if target.transport.get_write_buffer_size() + len(packet) > MAX_PENDING:
        target.transport.abort()
        return
    try:
        target.write(packet)
    except OSError:
        target.transport.abort()


async def peer(reader, writer):
    global active
    lobby = None
    active += 1
    try:
        if active > MAX_CONNECTIONS:
            return
        hello = await asyncio.wait_for(reader.readexactly(HELLO.size), FRAME_TIMEOUT)
        magic, track, cars, laps, protocol, length, buf = HELLO.unpack(hello)
        if (magic != b'TSE\x01' or protocol != 1 or not 2 <= cars <= 16 or not 1 <= laps <= 20 or
                length > len(buf) or not re.fullmatch(rb'[A-Za-z0-9-]*', buf[:length])):
            return
        lobby = compatible((track, cars, laps, protocol, buf[:length].lower()), cars)
        slot = lobby.add(writer)
        writer.write(bytes([slot]))
        await asyncio.wait_for(writer.drain(), FRAME_TIMEOUT)
        started = time.monotonic()
        count = 0
        while True:
            # An idle host may be waiting for opponents. Once a frame begins,
            # its remaining header and body share a short completion deadline.
            first = await asyncio.wait_for(reader.readexactly(1), IDLE_TIMEOUT)
            async with asyncio.timeout(FRAME_TIMEOUT):
                header = first + await reader.readexactly(FRAME.size - 1)
                dest, size = FRAME.unpack(header)
                if not 8 <= size <= 1024 or dest >= lobby.limit or (slot == 0) == (dest == 0):
                    return
                data = await reader.readexactly(size)
            if not valid_payload(data, cars, slot == 0):
                return
            kind = data[5]
            now = time.monotonic()
            if now - started > 1:
                started, count = now, 0
            count += 1
            if count > MAX_RATE:
                return
            if kind == 5 and data[8] != 0:
                lobby.started = True
            forward(lobby.members.get(dest), FRAME.pack(slot, size) + data)
    except (asyncio.IncompleteReadError, OSError, TimeoutError, ValueError):
        pass
    finally:
        if lobby is not None:
            lobby.leave(slot)
        active -= 1
        writer.close()
        try:
            await asyncio.wait_for(writer.wait_closed(), CLOSE_TIMEOUT)
        except (OSError, TimeoutError):
            writer.transport.abort()


async def run(bind, port):
    async with await asyncio.start_server(peer, bind, port, limit=16384) as server:
        print('Lobby listening on', server.sockets[0].getsockname(), flush=True)
        await server.serve_forever()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bind', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=27601)
    args = parser.parse_args()
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run(args.bind, args.port))
