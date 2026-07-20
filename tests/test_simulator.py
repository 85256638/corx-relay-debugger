from __future__ import annotations

import socket
import unittest

from corx_relay_tool.domain import (
    ModbusExceptionResponse,
    ModbusReadCoilsResponse,
    ModbusWriteMultipleResponse,
    ModbusWriteSingleResponse,
)
from corx_relay_tool.protocol import LegacyCodec, ModbusCodec
from corx_relay_tool.simulator import RelaySimulator


def _receive_exact(connection: socket.socket, size: int) -> bytes:
    received = bytearray()
    while len(received) < size:
        chunk = connection.recv(size - len(received))
        if not chunk:
            raise AssertionError("simulator closed the connection early")
        received.extend(chunk)
    return bytes(received)


def _receive_modbus(connection: socket.socket) -> bytes:
    header = _receive_exact(connection, 6)
    declared_length = int.from_bytes(header[4:6], "big")
    return header + _receive_exact(connection, declared_length)


class RelaySimulatorIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.simulator = RelaySimulator(
            host="127.0.0.1",
            legacy_port=0,
            legacy_udp_port=0,
            modbus_port=0,
        )
        self.simulator.start()

    def tearDown(self) -> None:
        self.simulator.stop()

    def connect_legacy(self) -> socket.socket:
        connection = socket.create_connection(self.simulator.legacy_endpoint, timeout=2)
        connection.settimeout(2)
        return connection

    def connect_modbus(self) -> socket.socket:
        connection = socket.create_connection(self.simulator.modbus_endpoint, timeout=2)
        connection.settimeout(2)
        return connection

    def create_legacy_udp_socket(self) -> socket.socket:
        connection = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        connection.settimeout(2)
        return connection

    def test_ephemeral_local_ports_are_bound_safely(self) -> None:
        self.assertEqual(self.simulator.legacy_endpoint[0], "127.0.0.1")
        self.assertEqual(self.simulator.legacy_udp_endpoint[0], "127.0.0.1")
        self.assertEqual(self.simulator.modbus_endpoint[0], "127.0.0.1")
        self.assertGreater(self.simulator.legacy_port, 0)
        self.assertGreater(self.simulator.legacy_udp_port, 0)
        self.assertGreater(self.simulator.modbus_port, 0)
        self.assertNotEqual(self.simulator.legacy_port, self.simulator.modbus_port)

    def test_legacy_handles_fragmentation_multiple_frames_and_persistent_state(
        self,
    ) -> None:
        channel_one_on = LegacyCodec.build_set(1, True)
        channel_three_on = LegacyCodec.build_set(3, True)
        query = LegacyCodec.build_query()

        with self.connect_legacy() as connection:
            connection.sendall(channel_one_on[:4])
            connection.sendall(channel_one_on[4:] + channel_three_on + query[:2])
            connection.sendall(query[2:])

            responses = _receive_exact(connection, 15)

        self.assertEqual(responses[:6], b"OK!OK!")
        status = LegacyCodec.parse_response(responses[6:])
        self.assertEqual(status.state.channels, (True, False, True, False))
        self.assertEqual(self.simulator.state.mask, 0x05)

    def test_modbus_fragmentation_pipeline_and_eight_wire_coils(self) -> None:
        write_single = ModbusCodec.build_write_single(10, 1, 1, True)
        wire_states = (True, False, True, False, True, True, False, True)
        write_multiple = ModbusCodec.build_write_multiple(11, 1, 0, wire_states)
        query = ModbusCodec.build_read_coils(12, 1, 0, 8)

        with self.connect_modbus() as connection:
            connection.sendall(write_single[:5])
            connection.sendall(write_single[5:] + write_multiple + query[:1])
            connection.sendall(query[1:])

            single_response = ModbusCodec.parse_response(_receive_modbus(connection))
            multiple_response = ModbusCodec.parse_response(_receive_modbus(connection))
            query_response = ModbusCodec.parse_response(
                _receive_modbus(connection), quantity=8
            )

        self.assertIsInstance(single_response, ModbusWriteSingleResponse)
        self.assertIsInstance(multiple_response, ModbusWriteMultipleResponse)
        self.assertIsInstance(query_response, ModbusReadCoilsResponse)
        self.assertEqual(query_response.coils, wire_states)
        self.assertEqual(self.simulator.coils, wire_states)
        self.assertEqual(
            self.simulator.state.channels,
            wire_states[:4],
            "only the first four of eight wire bits are visible relays",
        )

    def test_legacy_and_modbus_share_the_same_visible_relay_state(self) -> None:
        command = ModbusCodec.build_write_single(20, 1, 3, True)
        with self.connect_modbus() as connection:
            connection.sendall(command)
            ModbusCodec.parse_response(_receive_modbus(connection))

        with self.connect_legacy() as connection:
            connection.sendall(LegacyCodec.build_query())
            status = LegacyCodec.parse_response(_receive_exact(connection, 9))

        self.assertEqual(status.state.channels, (False, False, False, True))

    def test_legacy_udp_a1_and_query_share_the_relay_bank(self) -> None:
        endpoint = self.simulator.legacy_udp_endpoint
        with self.create_legacy_udp_socket() as connection:
            connection.sendto(LegacyCodec.build_set(2, True), endpoint)
            acknowledgement, sender = connection.recvfrom(64)
            self.assertEqual(acknowledgement, b"OK!")
            self.assertEqual(sender, endpoint)

            connection.sendto(LegacyCodec.build_query(), endpoint)
            status_frame, sender = connection.recvfrom(64)
            self.assertEqual(sender, endpoint)

        status = LegacyCodec.parse_response(status_frame)
        self.assertEqual(status.state.channels, (False, True, False, False))
        self.assertEqual(self.simulator.state.mask, 0x02)

        with self.connect_modbus() as connection:
            connection.sendall(ModbusCodec.build_read_coils(25, 1, 0, 8))
            modbus_status = ModbusCodec.parse_response(
                _receive_modbus(connection), quantity=8
            )
        self.assertEqual(modbus_status.coils[:4], status.state.channels)

    def test_modbus_invalid_wire_address_returns_exception_two(self) -> None:
        command = ModbusCodec.build_write_single(30, 1, 8, True)
        with self.connect_modbus() as connection:
            connection.sendall(command)
            response = ModbusCodec.parse_response(_receive_modbus(connection))

        self.assertIsInstance(response, ModbusExceptionResponse)
        self.assertEqual(response.function_code, 0x05)
        self.assertEqual(response.exception_code, 0x02)

    def test_context_manager_may_be_restarted_with_fresh_ephemeral_ports(self) -> None:
        self.simulator.stop()
        with self.simulator:
            first_ports = (
                self.simulator.legacy_port,
                self.simulator.legacy_udp_port,
                self.simulator.modbus_port,
            )
        with self.simulator:
            second_ports = (
                self.simulator.legacy_port,
                self.simulator.legacy_udp_port,
                self.simulator.modbus_port,
            )
            self.assertTrue(self.simulator.running)
        self.assertFalse(self.simulator.running)
        self.assertTrue(all(port > 0 for port in first_ports + second_ports))


if __name__ == "__main__":
    unittest.main()
