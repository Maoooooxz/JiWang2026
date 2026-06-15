#!/usr/bin/env python3
"""UDP reliable-transfer server for the computer networking lab."""

from __future__ import annotations

import argparse
import logging
import random
import socket
import struct
import time
from pathlib import Path


TYPE_HELLO = 1
TYPE_HELLO_ACK = 2
TYPE_DATA = 3
TYPE_ACK = 4
TYPE_FIN = 5
TYPE_FIN_ACK = 6

STUDENT_XOR_MASK = 0x5A3C
PACKET_STRUCT = struct.Struct("!BHHHH")


def setup_logger(log_path: Path) -> logging.Logger:
    logger = logging.getLogger("udp-server")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter(
        "%(asctime)s.%(msecs)03d %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    return logger


def pack_packet(packet_type: int, student_field: int, seq: int = 0, ack: int = 0, payload: bytes = b"") -> bytes:
    if len(payload) > 65535:
        raise ValueError("payload too large")
    return PACKET_STRUCT.pack(packet_type, student_field, seq, ack, len(payload)) + payload


def unpack_packet(raw: bytes) -> tuple[int, int, int, int, bytes]:
    if len(raw) < PACKET_STRUCT.size:
        raise ValueError("packet shorter than UDP lab header")
    packet_type, student_field, seq, ack, length = PACKET_STRUCT.unpack(raw[: PACKET_STRUCT.size])
    payload = raw[PACKET_STRUCT.size :]
    if len(payload) != length:
        raise ValueError(f"payload length mismatch: header={length}, actual={len(payload)}")
    return packet_type, student_field, seq, ack, payload


def valid_student_field(student_field: int) -> bool:
    suffix = student_field ^ STUDENT_XOR_MASK
    return 0 <= suffix <= 9999


def run_server(host: str, port: int, loss_rate: float, seed: int | None, log_path: Path) -> None:
    logger = setup_logger(log_path)
    rng = random.Random(seed)
    clients: dict[tuple[str, int], dict[str, object]] = {}

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as server:
        server.bind((host, port))
        logger.info("server listening host=%s port=%d loss_rate=%.3f seed=%s", host, port, loss_rate, seed)
        print(f"UDP reliable-transfer server listening on {host}:{port}, loss_rate={loss_rate:.2f}")

        while True:
            raw, address = server.recvfrom(65535)
            try:
                packet_type, student_field, seq, ack, payload = unpack_packet(raw)
            except ValueError as exc:
                logger.warning("drop invalid packet client=%s error=%s", address, exc)
                continue

            if packet_type == TYPE_HELLO:
                if not valid_student_field(student_field):
                    logger.warning("reject hello client=%s student_field=0x%04x", address, student_field)
                    continue
                clients[address] = {
                    "student_field": student_field,
                    "expected_seq": 0,
                    "received": bytearray(),
                    "last_seen": time.time(),
                    "packet_count": 0,
                }
                server.sendto(pack_packet(TYPE_HELLO_ACK, student_field, ack=0), address)
                logger.info("recv HELLO client=%s student_field=0x%04x; send HELLO_ACK", address, student_field)
                continue

            state = clients.get(address)
            if state is None:
                logger.warning("drop packet from unconnected client=%s type=%d", address, packet_type)
                continue
            if student_field != state["student_field"]:
                logger.warning("drop packet client=%s reason=student_field_changed", address)
                continue
            state["last_seen"] = time.time()

            if packet_type == TYPE_DATA:
                if rng.random() < loss_rate:
                    logger.info("simulate loss client=%s seq=%d length=%d", address, seq, len(payload))
                    continue

                expected_seq = int(state["expected_seq"])
                if seq == expected_seq:
                    received = state["received"]
                    assert isinstance(received, bytearray)
                    received.extend(payload)
                    state["expected_seq"] = expected_seq + 1
                    state["packet_count"] = int(state["packet_count"]) + 1
                    logger.info("recv DATA client=%s seq=%d length=%d accepted", address, seq, len(payload))
                else:
                    logger.info("recv DATA client=%s seq=%d expected=%d duplicate_or_out_of_order", address, seq, expected_seq)

                server.sendto(pack_packet(TYPE_ACK, student_field, ack=int(state["expected_seq"])), address)
                logger.info("send ACK client=%s ack=%d", address, int(state["expected_seq"]))

            elif packet_type == TYPE_FIN:
                received = state["received"]
                assert isinstance(received, bytearray)
                server.sendto(pack_packet(TYPE_FIN_ACK, student_field, ack=int(state["expected_seq"])), address)
                logger.info(
                    "recv FIN client=%s packets=%d bytes=%d; send FIN_ACK ack=%d",
                    address,
                    int(state["packet_count"]),
                    len(received),
                    int(state["expected_seq"]),
                )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="UDP reliable-transfer server")
    parser.add_argument("--host", default="0.0.0.0", help="IP address to bind")
    parser.add_argument("--port", type=int, default=9002, help="UDP port to bind")
    parser.add_argument("--loss-rate", type=float, default=0.2, help="server-side simulated loss rate for client DATA")
    parser.add_argument("--seed", type=int, default=None, help="random seed for loss simulation")
    parser.add_argument("--log", default="run_log.txt", help="path of the runtime log file")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not 0 <= args.loss_rate < 1:
        raise SystemExit("--loss-rate must be in [0, 1)")
    run_server(args.host, args.port, args.loss_rate, args.seed, Path(args.log))


if __name__ == "__main__":
    main()
