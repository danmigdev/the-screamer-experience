"""Exercise the actual relay on ephemeral loopback sockets with invented packets."""
import asyncio
import io
import struct
import unittest
from unittest.mock import Mock, patch

from check_s1_multiplayer import check_trace
import race_lobby as relay


def snapshot(cars=3, phase=1):
    return b'ORTX\x01\x05\x00\x00' + bytes([phase, cars]) + bytes(40 + cars * 42 - 10)


def frame(dest, payload):
    return relay.FRAME.pack(dest, len(payload)) + payload


class TraceTests(unittest.TestCase):
    def trace(self, *rows):
        data = 'phase,clock,local,kind0,x0,y0,z0,kind1,x1,y1,z1,kind2,x2,y2,z2\n'
        for clock, kinds in rows:
            data += f'2,{clock},1,{kinds[0]},0,1,2,{kinds[1]},2,3,4,{kinds[2]},3,4,5\n'
        path = Mock()
        path.open.return_value = io.StringIO(data)
        return check_trace(path, 3)

    def test_requires_full_grid_after_twelve_seconds(self):
        self.assertEqual(self.trace((11, 'RLR'), (13, 'RLA')), (None, 0))
        self.assertEqual(self.trace((12, 'RLR')), (1, 0))
        self.assertEqual(self.trace((12, 'RLR'), (13, 'LRR')), (None, 0))
        self.assertEqual(self.trace((12, 'RLR'), ('nan', 'RLR')), (None, 0))

    def test_offline_continuation_requires_sustained_ai_takeover(self):
        self.assertEqual(self.trace((12, 'RLR'), (14, 'ALA'), (18, 'ALA')), (1, 4))
        self.assertEqual(self.trace((12, 'RLR'), (14, 'ALA'), (18, 'RLA')), (1, 0))


class LobbyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.server = await asyncio.start_server(relay.peer, '127.0.0.1', 0)
        self.port = self.server.sockets[0].getsockname()[1]
        self.clients = []

    async def asyncTearDown(self):
        self.server.close()
        for _, writer in self.clients:
            writer.close()
        await asyncio.wait_for(self.server.wait_closed(), 3)
        for _ in range(100):
            if relay.active == 0:
                break
            await asyncio.sleep(.01)
        self.assertEqual(relay.active, 0)
        self.assertFalse(relay.ROOMS)

    async def connect(self, slot, room=b'', track=12, laps=3, cars=3):
        reader, writer = await asyncio.open_connection('127.0.0.1', self.port)
        self.clients.append((reader, writer))
        writer.write(relay.HELLO.pack(b'TSE\x01', track, cars, laps, 1, len(room), room))
        result = await asyncio.wait_for(reader.read(1), 2)
        self.assertEqual(result, b'' if slot is None else bytes([slot]))
        return reader, writer

    async def test_grouping(self):
        await self.connect(0)
        await self.connect(0, track=13)
        await self.connect(0, laps=4)
        await self.connect(0, cars=2)
        await self.connect(1)
        await self.connect(2)
        await self.connect(0)
        await self.connect(0, b'blue')
        await self.connect(1, b'BLUE')
        await self.connect(2, b'blue')
        await self.connect(None, b'blue')

    async def test_forwarding_and_host_departure(self):
        host, sender = await self.connect(0, b'round')
        client, peer = await self.connect(1, b'round')
        hello = b'ORTX\x01\x01' + bytes(10)
        packet = relay.FRAME.pack(0, len(hello)) + hello
        # A message can arrive in pieces on the stream.
        peer.write(packet[:1])
        await peer.drain()
        peer.write(packet[1:])
        self.assertEqual(await asyncio.wait_for(host.readexactly(len(packet)), 2),
                         relay.FRAME.pack(1, len(hello)) + hello)
        sender.write(frame(1, snapshot()))
        self.assertEqual(await asyncio.wait_for(client.readexactly(len(snapshot()) + 3), 2),
                         frame(0, snapshot()))
        await self.connect(None, b'round')
        sender.close()
        self.assertEqual(await asyncio.wait_for(client.read(1), 2), b'')

    async def test_invalid_inputs_and_peer_isolation(self):
        await self.connect(None, b'bad/room')
        await self.connect(None, laps=0)
        await self.connect(0)
        first, sender = await self.connect(1)
        await self.connect(2)
        sender.write(relay.FRAME.pack(2, 16) + b'ORTX\x01\x01' + bytes(10))
        self.assertEqual(await asyncio.wait_for(first.read(1), 2), b'')
        replacement, sender = await self.connect(1)
        sender.write(relay.FRAME.pack(0, 2048))
        self.assertEqual(await asyncio.wait_for(replacement.read(1), 2), b'')

    async def test_partial_frame_timeout_frees_seat_without_closing_idle_host(self):
        host, _ = await self.connect(0, b'room')
        for fragment in (b'\x00', relay.FRAME.pack(0, 16) + b'OR'):
            client, writer = await self.connect(1, b'room')
            with patch.object(relay, 'FRAME_TIMEOUT', .1):
                writer.write(fragment)
                self.assertEqual(await asyncio.wait_for(client.read(1), 2), b'')
        _, replacement = await self.connect(1, b'room')
        hello = b'ORTX\x01\x01' + bytes(10)
        replacement.write(frame(0, hello))
        self.assertEqual(await asyncio.wait_for(host.readexactly(19), 2), frame(1, hello))

    async def test_started_room_reopens_after_host_exit(self):
        _, host = await self.connect(0, b'final', cars=10)
        clients = [await self.connect(i, b'final', cars=10) for i in range(1, 7)]
        await self.connect(None, b'final', cars=10)
        host.write(frame(1, snapshot(10, 2)))
        await asyncio.wait_for(clients[0][0].readexactly(len(snapshot(10)) + 3), 2)
        clients[-1][1].close()
        await clients[-1][1].wait_closed()
        await self.connect(None, b'final', cars=10)
        host.close()
        for reader, _ in clients[:-1]:
            self.assertEqual(await asyncio.wait_for(reader.read(1), 2), b'')
        await self.connect(0, b'final', cars=10)
        await self.connect(1, b'final', cars=10)

    async def test_slow_or_reset_receiver_does_not_evict_host(self):
        _, host = await self.connect(0)
        slow, _ = await self.connect(1)
        other, _ = await self.connect(2)
        lobby = next(iter(relay.ROOMS.values()))[0]
        # Model a blocked TCP send queue independent of machine socket sizes.
        with patch.object(lobby.members[1].transport, 'get_write_buffer_size',
                          return_value=relay.MAX_PENDING - 1):
            host.write(frame(1, snapshot(phase=0)) + frame(2, snapshot(phase=0)))
            received = await asyncio.wait_for(other.readexactly(len(snapshot()) + 3), 2)
            self.assertEqual(received, frame(0, snapshot(phase=0)))
        self.assertEqual(await asyncio.wait_for(slow.read(1), 2), b'')
        reset, _ = await self.connect(1)
        with patch.object(lobby.members[1], 'write', side_effect=ConnectionResetError):
            host.write(frame(1, snapshot()) + frame(2, snapshot()))
            received = await asyncio.wait_for(other.readexactly(len(snapshot()) + 3), 2)
            self.assertEqual(received, frame(0, snapshot()))
        self.assertEqual(await asyncio.wait_for(reset.read(1), 2), b'')

    async def test_bad_state_and_rate_limit_only_drop_sender(self):
        host, _ = await self.connect(0)
        state = b'ORTX\x01\x04\x00\x00\x01' + bytes(49)
        for offset in (16, 20, 24, 28, 54):
            bad = bytearray(state)
            struct.pack_into('<f', bad, offset, float('nan'))
            client, writer = await self.connect(1)
            writer.write(frame(0, bad))
            self.assertEqual(await asyncio.wait_for(client.read(1), 2), b'')
        client, writer = await self.connect(1)
        with patch.object(relay, 'MAX_RATE', 2):
            writer.write(frame(0, state) * 3)
            self.assertEqual(await asyncio.wait_for(client.read(1), 2), b'')
        _, writer = await self.connect(1)
        hello = b'ORTX\x01\x01' + bytes(10)
        writer.write(frame(0, hello))
        expected = frame(1, state) * 2 + frame(1, hello)
        self.assertEqual(await asyncio.wait_for(host.readexactly(len(expected)), 2), expected)

    def test_snapshot_matches_grid_and_has_finite_clock_and_positions(self):
        self.assertFalse(relay.valid_payload(b'ORTX\x01', 3, True))
        self.assertTrue(relay.valid_payload(snapshot(16, 2), 16, True))
        self.assertFalse(relay.valid_payload(snapshot(3, 3), 3, True))
        self.assertFalse(relay.valid_payload(snapshot(3), 3, False))
        wrong_count = bytearray(snapshot())
        wrong_count[9] = 4
        self.assertFalse(relay.valid_payload(wrong_count, 3, True))
        for offset in (12, 40, 40 + 42 + 12, len(snapshot()) - 4):
            bad = bytearray(snapshot())
            struct.pack_into('<f', bad, offset, float('inf'))
            self.assertFalse(relay.valid_payload(bad, 3, True))

    async def test_connection_limit_recovers(self):
        with patch.object(relay, 'MAX_CONNECTIONS', 1):
            _, writer = await self.connect(0)
            rejected, extra = await asyncio.open_connection('127.0.0.1', self.port)
            self.clients.append((rejected, extra))
            self.assertEqual(await asyncio.wait_for(rejected.read(1), 2), b'')
            writer.close()
            await writer.wait_closed()
            for _ in range(100):
                if relay.active == 0:
                    break
                await asyncio.sleep(.01)
            await self.connect(0)


if __name__ == '__main__':
    unittest.main()
